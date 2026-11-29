"""Build deterministic, content-addressed browser assets for generated libraries."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .locales import SUPPORTED_LOCALES
from .branding import Branding
from .i18n_bundles import get_bundle
from .urls import SiteURLs


WEB_MANIFEST_SOURCES = {
    'manifest.json': 'manifest.json',
    'manifest.en.json': 'manifest.json',
    'manifest.zh-CN.json': 'manifest.zh-CN.json',
    'manifest.zh-TW.json': 'manifest.zh-TW.json',
    'manifest.ko.json': 'manifest.ko.json',
    'manifest.ja.json': 'manifest.ja.json',
    **{
        f'manifest.{locale}.json': 'manifest.json'
        for locale in SUPPORTED_LOCALES
        if locale not in {'en', 'zh-CN', 'zh-TW', 'ko', 'ja'}
    },
}

WEB_MANIFEST_LOCALIZATIONS = {
    'es': ('Un lector EPUB personal y generador de sitios estáticos', 'Vista de escritorio de EPUB Browser', 'Vista móvil de EPUB Browser'),
    'de': ('Ein persönlicher EPUB-Reader und Generator für statische Websites', 'EPUB Browser auf dem Desktop', 'EPUB Browser auf Mobilgeräten'),
    'fr': ('Un lecteur EPUB personnel et générateur de site statique', 'Vue bureau d’EPUB Browser', 'Vue mobile d’EPUB Browser'),
    'ru': ('Персональная EPUB-читалка и генератор статических сайтов', 'EPUB Browser на компьютере', 'EPUB Browser на мобильном устройстве'),
    'it': ('Un lettore EPUB personale e generatore di siti statici', 'EPUB Browser su desktop', 'EPUB Browser su dispositivo mobile'),
    'pt-BR': ('Um leitor EPUB pessoal e gerador de sites estáticos', 'EPUB Browser no computador', 'EPUB Browser no celular'),
    'ar': ('قارئ EPUB شخصي ومنشئ مواقع ثابتة', 'EPUB Browser على سطح المكتب', 'EPUB Browser على الهاتف'),
    'id': ('Pembaca EPUB pribadi dan pembuat situs statis', 'Tampilan desktop EPUB Browser', 'Tampilan seluler EPUB Browser'),
    'hi': ('एक निजी EPUB रीडर और स्थिर साइट जनरेटर', 'EPUB Browser डेस्कटॉप दृश्य', 'EPUB Browser मोबाइल दृश्य'),
    'vi': ('Trình đọc EPUB cá nhân và trình tạo trang tĩnh', 'EPUB Browser trên máy tính', 'EPUB Browser trên thiết bị di động'),
    'th': ('โปรแกรมอ่าน EPUB ส่วนตัวและเครื่องมือสร้างเว็บไซต์แบบคงที่', 'EPUB Browser บนเดสก์ท็อป', 'EPUB Browser บนอุปกรณ์เคลื่อนที่'),
    'ms': ('Pembaca EPUB peribadi dan penjana laman statik', 'Paparan desktop EPUB Browser', 'Paparan mudah alih EPUB Browser'),
}

# These files implement authenticated Server-mode experiences. Keeping them out
# of a static export prevents orphaned account/AI controls and API clients from
# crossing the SSG boundary.
SERVER_ONLY_ASSET_PATHS = frozenset({
    'bookmarks-server.js',
    'account.css',
    'api-docs.css',
    'api-docs.js',
    'auth.js',
    'dictionary.css',
    'dictionary.js',
    'book-reviews.css',
    'book-reviews.js',
    'book-search.css',
    'book-search.js',
    'reading-sessions.js',
    'reading-insights.css',
    'reading-insights.js',
    'vocabulary.css',
    'vocabulary.js',
    # Legacy AI-reading renderer kept for backwards-compatible source trees.
    'ai-reading.css',
    'ai-reading.js',
    'ai-canvas.css',
    'ai-canvas.js',
    'ai-feature-loader.js',
    'ai-chat.css',
    'ai-chat.js',
    'ai-reading-hub.css',
    'ai-reading-hub.js',
    'ai-rich-text.css',
    'ai-rich-text.js',
})

# Rich-renderer packages ship supporting files below these directories. A
# path-level exclusion would leave those files in static exports even though
# no SSG surface can use them.
SERVER_ONLY_ASSET_PREFIXES = frozenset({
    'vendor/katex/',
    'vendor/markdown-it/',
    'vendor/mermaid/',
})


@dataclass(frozen=True)
class PublishedAssets:
    """The logical-to-public URL map for one generated library release."""

    assets: dict[str, str]
    branding: Branding = Branding()

    def url_for(self, logical_name: str) -> str:
        return self.assets[logical_name]


class AssetPublisher:
    """Publish app assets with immutable URLs and render stable update entry points."""

    def __init__(
        self,
        source_dir,
        output_dir,
        urls=None,
        publish_service_worker=True,
        excluded_paths=(),
        excluded_prefixes=(),
    ):
        self.source_dir = Path(source_dir)
        self.output_dir = Path(output_dir)
        self.urls = urls or SiteURLs()
        self.publish_service_worker = publish_service_worker
        self.excluded_paths = frozenset(excluded_paths)
        self.excluded_prefixes = tuple(excluded_prefixes)

    def publish(self, *, site_name="", brand_images=None, hide_version_info=False) -> PublishedAssets:
        assets = self._copy_immutable_assets()
        images = {kind: self.publish_brand_image(kind, data) for kind, data in (brand_images or {}).items()}
        published = PublishedAssets(assets, Branding(site_name, **images, hide_version_info=hide_version_info))
        self._write_i18n_manifest(published)
        self._write_lookup_manifest(published)
        self._write_web_manifests(published)
        if self.publish_service_worker:
            self._write_service_worker(published)
        return published

    def _write_i18n_manifest(self, published: PublishedAssets) -> None:
        """Write a stable index of the content-addressed i18n assets.

        The locale packs and core loader are published as immutable (hashed)
        assets; this manifest maps each locale to its hashed URL so the browser
        can fetch only the active language at runtime. It lives at a stable,
        unauthenticated URL (``/assets/i18n-manifest.json``).
        """
        locales = {}
        for code in SUPPORTED_LOCALES:
            url = published.assets.get(f'i18n/{code}.json')
            if url:
                locales[code] = url
        manifest = {
            'core': published.assets.get('i18n/i18n-core.js'),
            'locales': locales,
        }
        target = self.output_dir / 'assets' / 'i18n-manifest.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(manifest, ensure_ascii=False, separators=(',', ':')),
            encoding='utf-8',
        )

    def _copy_immutable_assets(self) -> dict[str, str]:
        source_contents = {
            path.relative_to(self.source_dir).as_posix(): path.read_bytes()
            for path in sorted(path for path in self.source_dir.rglob('*') if path.is_file())
            if not self._is_excluded(path.relative_to(self.source_dir).as_posix())
        }
        preliminary_assets = {
            logical_path: self._immutable_url(logical_path, contents)
            for logical_path, contents in source_contents.items()
        }
        published_contents = {
            logical_path: self._rewrite_css_urls(logical_path, contents, preliminary_assets)
            if logical_path.endswith('.css') else contents
            for logical_path, contents in source_contents.items()
        }
        assets = {
            logical_path: self._immutable_url(logical_path, contents)
            for logical_path, contents in published_contents.items()
        }
        for logical_path, contents in published_contents.items():
            target = self.output_dir / self.urls.filesystem_relative(assets[logical_path])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)
        return assets

    def publish_brand_image(self, kind: str, contents: bytes) -> str:
        url = self._immutable_url(f'branding/{kind}.png', contents)
        target = self.output_dir / self.urls.filesystem_relative(url)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
            temporary = Path(handle.name)
            try:
                handle.write(contents)
                handle.close()
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
        return url

    def _is_excluded(self, logical_path: str) -> bool:
        return (
            logical_path in {'sw.js', *WEB_MANIFEST_SOURCES.values()} | self.excluded_paths
            or any(logical_path.startswith(prefix) for prefix in self.excluded_prefixes)
        )

    def _immutable_url(self, logical_path: str, contents: bytes) -> str:
        digest = hashlib.sha256(contents).hexdigest()[:12]
        relative = Path(logical_path)
        filename = f'{relative.stem}.{digest}{relative.suffix}'
        return self.urls.public(
            '/assets/immutable/' + (relative.parent / filename).as_posix()
        )

    def _rewrite_css_urls(self, logical_path: str, contents: bytes, assets: dict[str, str]) -> bytes:
        try:
            stylesheet = contents.decode('utf-8')
        except UnicodeDecodeError:
            return contents

        def replace(match):
            url = match.group(2).strip()
            if url.startswith(('/', '#', 'data:', 'http:', 'https:', '//')):
                return match.group(0)
            target = posixpath.normpath(posixpath.join(posixpath.dirname(logical_path), url))
            if target not in assets:
                return match.group(0)
            return 'url(' + json.dumps(assets[target]) + ')'

        return re.sub(r'url\(\s*([\'\"]?)([^\'\")]+)\1\s*\)', replace, stylesheet).encode('utf-8')

    def _write_lookup_manifest(self, published: PublishedAssets) -> None:
        target = self.output_dir / 'assets' / 'asset-manifest.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(published.assets, ensure_ascii=False, sort_keys=True, separators=(',', ':')),
            encoding='utf-8',
        )

    def _write_web_manifests(self, published: PublishedAssets) -> None:
        for output_name, source_name in WEB_MANIFEST_SOURCES.items():
            source = self.source_dir / source_name
            manifest = json.loads(source.read_text(encoding='utf-8'))
            locale = output_name.removeprefix('manifest.').removesuffix('.json')
            if locale in WEB_MANIFEST_LOCALIZATIONS:
                description, wide_label, narrow_label = WEB_MANIFEST_LOCALIZATIONS[locale]
                manifest['description'] = description
                manifest['lang'] = locale
                for screenshot in manifest.get('screenshots', ()):
                    screenshot['label'] = wide_label if screenshot.get('form_factor') == 'wide' else narrow_label
            manifest = apply_manifest_branding(self._rewrite_asset_urls(manifest, published), published.branding)
            target = self.output_dir / 'assets' / output_name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def _rewrite_asset_urls(self, value, published: PublishedAssets):
        if isinstance(value, list):
            return [self._rewrite_asset_urls(item, published) for item in value]
        if isinstance(value, dict):
            return {key: self._rewrite_asset_urls(item, published) for key, item in value.items()}
        if isinstance(value, str) and value.startswith('/assets/'):
            logical_name = value.removeprefix('/assets/')
            return published.assets.get(logical_name, self.urls.public(value))
        if isinstance(value, str) and value.startswith('/') and not value.startswith('//'):
            return self.urls.public(value)
        return value

    def _write_service_worker(self, published: PublishedAssets) -> None:
        source = self.source_dir / 'sw.js'
        if not source.is_file():
            return
        release_material = dict(published.assets)
        branding = published.branding
        brand_urls = tuple(url for url in (branding.logo, branding.favicon) if url)
        if branding.name or brand_urls or branding.hide_version_info:
            release_material['site_branding'] = (branding.name, branding.hide_version_info, *brand_urls)
        release_id = hashlib.sha256(
            json.dumps(release_material, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest()[:12]
        mutable_manifests = [
            self.urls.public(f'/assets/{name}') for name in WEB_MANIFEST_SOURCES
        ]
        index_url = self.urls.public('/index.html')
        precache_urls = [
            index_url,
            *(url for name, url in published.assets.items()
              if not name.startswith("vendor/highlight/")),
            *brand_urls,
            *mutable_manifests,
        ]
        worker = source.read_text(encoding='utf-8')
        worker = worker.replace('__EPUB_BROWSER_RELEASE_ID__', release_id)
        worker = worker.replace('__EPUB_BROWSER_PRECACHE_URLS__', json.dumps(precache_urls, separators=(',', ':')))
        worker = worker.replace('__EPUB_BROWSER_MUTABLE_MANIFEST_URLS__', json.dumps(mutable_manifests, separators=(',', ':')))
        worker = worker.replace('__EPUB_BROWSER_INDEX_URL__', json.dumps(index_url))
        target = self.output_dir / 'sw.js'
        target.write_text(worker, encoding='utf-8')


def rewrite_asset_urls(html: str, published: PublishedAssets) -> str:
    """Replace generated pages' project-owned asset URLs with immutable URLs."""

    def replace(match):
        logical_name = match.group(1)
        return published.assets.get(logical_name, match.group(0))

    return re.sub(r'/assets/([A-Za-z0-9_./-]+)(?:\?v=\d+)?', replace, html)


def apply_manifest_branding(manifest, branding):
    if branding.name:
        manifest.update(name=branding.name, short_name=branding.name)
    description = get_bundle(manifest.get('lang', 'en'))['library.description']
    manifest['description'] = description.replace('{brand}', branding.name or 'EPUB Browser')
    return manifest
