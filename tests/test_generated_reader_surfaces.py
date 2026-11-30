import json
import os
import shutil
import tempfile
import threading
import unittest
import subprocess
import sys
import re
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from epub_browser.asset_publisher import AssetPublisher
from epub_browser.library import EPUBLibrary
from epub_browser.models import BookMetadata, ConvertedBook
from epub_browser.pdf_processor import PDFMetadata, PDFPageMetadata
from epub_browser.processor import EPUBProcessor, server_book_public_path_allowed
from epub_browser.reader_pages import ReaderPageRenderer
from epub_browser.site import LibraryBook, publish_library_shell, render_kindle_library_page, render_library_shell
from epub_browser.urls import SiteURLs


class GeneratedReaderSurfaceTests(unittest.TestCase):
    def test_bulk_toc_action_is_available_on_shared_book_and_reader_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(Path('epub_browser/assets'), directory).publish()
            for mode in ('ssg', 'server'):
                epub = ReaderPageRenderer(
                    book_id='fixture',
                    metadata=BookMetadata(title='Test', authors=(), tags=(),
                                          cover=None, language='en', epub_identifier=None),
                    chapters=[{'title': 'One', 'path': 'one.xhtml'}], toc=[],
                    description='', asset_manifest=assets, deployment_mode=mode)
                pdf = ReaderPageRenderer.from_pdf_metadata(
                    book_id='pdf', metadata=PDFMetadata(
                        title='PDF', authors=(), tags=(), language='en',
                        pages=(PDFPageMetadata(1, 600, 800),), encrypted=False,
                        has_extractable_text=False, cover=None),
                    cover_path=None, asset_manifest=assets, urls=SiteURLs(),
                    deployment_mode=mode)
                for renderer in (epub, pdf):
                    chapter = (renderer.create_pdf_chapter_template(0, 'document.pdf')
                               if renderer is pdf else
                               renderer.create_chapter_template('<p>One</p>', '', 0, 'One'))
                    with self.subTest(mode=mode, format=renderer.source_format, setting='gestures'):
                        self.assertIn('id="scrollNextChapterToggle" checked', chapter)
                        gestures = chapter.split('data-i18n="settings.gestureBehavior"', 1)[1].split('</fieldset>', 1)[0]
                        self.assertIn('id="clickPageToggle"', gestures)
                        self.assertIn('id="scrollNextChapterToggle"', gestures)
                        self.assertIn('id="scrollPreviousChapterToggle" checked', gestures)
                        self.assertIn('data-i18n-data-tip="settings.scrollNextChapterHelp"', gestures)
                        self.assertIn('data-i18n-data-tip="settings.scrollPreviousChapterHelp"', gestures)
                    for page in (renderer.render_index(), chapter):
                        with self.subTest(mode=mode, format=renderer.source_format):
                            self.assertEqual(page.count('id="bookTocToggleAll"'), 1)
                            self.assertIn('data-i18n-title="reader.collapseAll" hidden', page)
                            self.assertIn('class="toc-action-icon"', page)

    def test_kindle_toc_preserves_deep_branches_and_shares_bulk_behavior(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(Path('epub_browser/assets'), directory).publish()
            renderer = ReaderPageRenderer(
                book_id='fixture', metadata=BookMetadata(
                    title='Test', authors=(), tags=(), cover=None,
                    language='en', epub_identifier=None),
                chapters=[{'title': 'One', 'path': 'one.xhtml'}], toc=[],
                description='', asset_manifest=assets, deployment_mode='ssg')
            for mode in ('ssg', 'server'):
                renderer.deployment_mode = mode
                page = renderer.create_kindle_index_page(toc_data=[
                    {'kind': 'section', 'level': 0, 'title': 'Part'},
                    {'kind': 'section', 'level': 4, 'title': 'Group'},
                    {'kind': 'chapter', 'level': 5, 'title': 'One', 'chapter_index': 0},
                ])
                self.assertIn('data-toc-level="5"', page)
                self.assertIn('id="kTocToggleAll"', page)
                self.assertIn('kTocTree.reveal(current.parentNode)', page)
                self.assertNotIn('Object.assign', page)
                self.assertNotIn('addEventListener', page)

    def test_source_toc_indentation_keeps_every_depth_distinct(self):
        chromium = shutil.which('chromium') or '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
        if not Path(chromium).exists():
            self.skipTest('Chromium is needed for TOC geometry')
        with tempfile.TemporaryDirectory() as directory:
            for stylesheet, container in [('book.css', 'class="chapter-list"'),
                                          ('chapter.css', 'id="bookHomeTocList"')]:
                css = Path('epub_browser/assets', stylesheet).read_text()
                rows = ''.join(f'<li class="toc-item toc-level-{min(i, 3)}" data-toc-level="{i}" style="--toc-depth:{i}">Level {i}</li>' for i in range(6))
                page = Path(directory, 'toc.html')
                page.write_text('<style>' + css + '</style><ul ' + container + '>' + rows + '</ul><script>' +
                    "const xs = [...document.querySelectorAll('[data-toc-level]')].map(x => x.getBoundingClientRect().left);" +
                    "document.body.textContent = xs.every((x,i) => !i || x > xs[i-1]) ? 'DEPTH_PASS' : 'DEPTH_FAIL';</script>")
                result = subprocess.run([chromium, '--headless', '--no-sandbox', '--disable-gpu',
                    '--user-data-dir=' + str(Path(directory, 'profile')), '--dump-dom', page.as_uri()],
                    capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0)
                self.assertIn('DEPTH_PASS', result.stdout[-300:], stylesheet)

    def test_toc_disclosure_buttons_stay_centered_in_both_surfaces(self):
        chromium = shutil.which('chromium') or '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
        if not Path(chromium).exists():
            self.skipTest('Chromium is needed for disclosure geometry')
        with tempfile.TemporaryDirectory() as directory:
            for stylesheet, container in [('book.css', 'class="chapter-list"'),
                                          ('chapter.css', 'id="bookHomeTocList"')]:
                css = Path('epub_browser/assets', stylesheet).read_text()
                css += Path('epub_browser/assets/toc-tree.css').read_text()
                rows = ''.join(
                    '<li class="toc-item" data-toc-level="0" style="--toc-depth:0">'
                    f'<button class="toc-branch-toggle" aria-expanded="{expanded}">▸</button>'
                    f'<a href="#">{title}</a></li>'
                    for expanded in ('true', 'false')
                    for title in ('Short title', 'Long chapter title ' * 8)
                )
                script = """
                    const buttons = [...document.querySelectorAll('button')];
                    const ok = buttons.every(button => {
                        const b = button.getBoundingClientRect();
                        const r = button.parentElement.getBoundingClientRect();
                        const icon = getComputedStyle(button, '::before');
                        return Math.abs((b.top+b.bottom-r.top-r.bottom)/2) < 1
                            && b.height >= 44 && icon.content !== 'none'
                            && getComputedStyle(button).display === 'flex';
                    });
                    document.body.textContent = ok ? 'CENTER_PASS' : 'CENTER_FAIL';
                """
                page = Path(directory, 'toc.html')
                page.write_text('<style>' + css + '</style><ul style="width:260px" ' +
                                container + '>' + rows + '</ul><script>' + script + '</script>')
                result = subprocess.run([chromium, '--headless', '--no-sandbox', '--disable-gpu',
                    '--user-data-dir=' + str(Path(directory, 'profile')), '--dump-dom', page.as_uri()],
                    capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0)
                self.assertIn('CENTER_PASS', result.stdout[-300:], stylesheet)

    def test_chapter_navigation_focus_does_not_frame_the_reading_surface(self):
        chromium = os.environ.get('EPUB_BROWSER_CHROMIUM') or shutil.which('chromium')
        if not chromium:
            candidate = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
            chromium = candidate if Path(candidate).exists() else None
        if not chromium:
            self.skipTest('Chromium is needed for reader geometry checks')
        css = Path('epub_browser/assets/theme.css').read_text() + Path('epub_browser/assets/chapter.css').read_text()
        sample = """<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
        <style>CSS
a:focus { outline: 2px solid blue; transition: none !important; }</style><div class="container"><div class="eb-content-container" id="card">
        <article id="eb-content" tabindex="-1"><p>Text</p><p id="indent" style="margin-left:30px">Verse</p>
        <a id="link" href="#target">Read more</a></article></div></div>
        <script>
        window.addEventListener('load', function() { setTimeout(function() {
        const results = [];
        const article = document.getElementById('eb-content');
        article.focus({preventScroll:true});
        results.push(document.activeElement === article);
        results.push(getComputedStyle(article).outlineStyle === 'none');
        const link = document.getElementById('link'); link.focus();
        results.push(getComputedStyle(link).outlineStyle !== 'none');
        document.body.dataset.check = results.every(Boolean) ? 'CANVAS_PASS' : JSON.stringify({results,active:document.activeElement.id,outline:getComputedStyle(link).outlineStyle,focus:link.matches(':focus')});
        }, 50); });
        </script>""".replace('CSS', css)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, 'canvas.html')
            path.write_text(sample)
            for width in (600, 1200):
                with self.subTest(width=width):
                    result = subprocess.run([
                        chromium, '--headless', '--no-sandbox', '--disable-gpu',
                        '--no-first-run', '--no-default-browser-check',
                        '--user-data-dir=' + str(Path(directory, f'profile-{width}')),
                        f'--window-size={width},900', '--virtual-time-budget=500', '--dump-dom', path.as_uri(),
                    ], capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stderr[-1000:])
                    from lxml import html as parser
                    self.assertEqual(parser.fromstring(result.stdout).find('body').get('data-check'), 'CANVAS_PASS')

    def test_publisher_body_margins_do_not_push_reader_content_outside_card(self):
        chromium = os.environ.get('EPUB_BROWSER_CHROMIUM') or shutil.which('chromium')
        if not chromium:
            candidate = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
            chromium = candidate if Path(candidate).exists() else None
        if not chromium:
            self.skipTest('Chromium is needed for the reader geometry regression')
        css = Path('epub_browser/assets/chapter.css').read_text()
        # Gutenberg-style body margins scope onto the article. The reader owns
        # its outer geometry, while intentional paragraph indents remain intact.
        sample = """<style>CSS</style>
        <style>[data-eb-styles]{margin-left:15%;margin-right:15%}
        [data-eb-styles] p.poem{margin-left:30%}</style>
        <div class="eb-content-container" id="card">
          <article id="eb-content" data-eb-styles><a id="scene">
            <h3>ACT I</h3><p>SCENE I. London.</p><p class="poem">A verse</p>
          </a></article>
        </div><script>
        const results = [];
        for (const width of [340, 720, 1000]) {
          const card = document.getElementById('card');
          card.style.width = width + 'px';
          const article = document.getElementById('eb-content');
          const outer = card.getBoundingClientRect();
          const inner = article.getBoundingClientRect();
          results.push(inner.left >= outer.left && inner.right <= outer.right);
          results.push(parseFloat(getComputedStyle(document.querySelector('.poem')).marginLeft) > 0);
        }
        document.body.textContent = results.every(Boolean) ? 'GEOMETRY_PASS' : 'GEOMETRY_FAIL';
        </script>""".replace('CSS', css)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, 'geometry.html')
            path.write_text(sample)
            result = subprocess.run([
                chromium, '--headless', '--no-sandbox', '--disable-gpu',
                '--no-first-run', '--no-default-browser-check',
                '--user-data-dir=' + str(Path(directory, 'profile')),
                '--dump-dom', path.as_uri(),
            ], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr[-2000:])
            self.assertIn('GEOMETRY_PASS', result.stdout[-500:])

    def test_reader_preferences_and_shelf_controls_share_format_and_mode_boundaries(self):
        from lxml import html as parser
        for mode in ('ssg', 'server'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                assets = AssetPublisher(Path('epub_browser/assets'), directory).publish()
                epub = EPUBProcessor('book.epub', directory, asset_manifest=assets,
                                     book_id='epub-book', deployment_mode=mode)
                epub.book_title = 'An EPUB'
                epub.chapters = [{'title': 'One'}]
                pdf = ReaderPageRenderer.from_pdf_metadata(
                    book_id='pdf-book', metadata=PDFMetadata(
                        title='A PDF', authors=(), tags=(), language='en',
                        pages=(PDFPageMetadata(1, 612.0, 792.0),), encrypted=False,
                        has_extractable_text=True, cover=None),
                    cover_path=None, asset_manifest=assets, urls=SiteURLs(),
                    deployment_mode=mode)
                for renderer in (epub, pdf):
                    page = parser.fromstring(renderer.render_index())
                    button = page.get_element_by_id('toggleShelfBtn')
                    self.assertEqual(button.get('aria-pressed'), 'false')
                    self.assertEqual(page.get_element_by_id('toggleShelfBtnText').get('aria-live'), 'polite')
                epub_page = parser.fromstring(epub.create_chapter_template('<p>Text</p>', '', 0, 'One'))
                self.assertFalse(epub_page.xpath('//*[@id="showChapterOutlineToggle" or @id="tocToggle" or @id="mobileTocBtn"]'))
                pdf_page = parser.fromstring(pdf.create_pdf_chapter_template(0, '/book/pdf-book/document.pdf'))
                self.assertFalse(pdf_page.xpath('//*[@id="showChapterOutlineToggle"]'))
                for page in (epub_page, pdf_page):
                    arrange = page.get_element_by_id('mobileToolbarOrderToggle')
                    self.assertEqual(arrange.get('aria-expanded'), 'false')
                    self.assertIn('hidden', page.get_element_by_id(arrange.get('aria-controls')).attrib)
                    buttons = page.xpath('//div[contains(concat(" ", normalize-space(@class), " "), " mobile-controls ")]/*')
                    ids = [button.get('id') for button in buttons]
                    self.assertTrue(all(ids))
                    self.assertEqual(len(ids), len(set(ids)))
                    mobile = page.get_element_by_id('keepMobileToolbarVisibleToggle')
                    self.assertNotIn('checked', mobile.attrib)
                    self.assertEqual(mobile.xpath('ancestor::fieldset')[0].find('legend').get('data-i18n'),
                                     'settings.mobileToolbar')
                    self.assertEqual(page.get_element_by_id(mobile.get('aria-describedby')).get('data-i18n'),
                                     'settings.mobileToolbarHelp')
                    for control, group in (
                        ('paginationModeToggle', 'settings.readingMode'),
                        ('showReadingProgressBarToggle', 'settings.displayOptions'),
                        ('imageNoteEntrancesToggle', 'settings.displayOptions'),
                        ('notificationPosition', 'settings.displayOptions'),
                    ):
                        fieldset = page.get_element_by_id(control).xpath('ancestor::fieldset')[0]
                        self.assertEqual(fieldset.find('legend').get('data-i18n'), group)
                alignment = epub_page.get_element_by_id('textAlignmentSelect')
                self.assertEqual([o.get('value') for o in alignment],
                                 ['default', 'left', 'right', 'center', 'justify'])
                self.assertEqual(alignment.getparent().getparent().get('id'), 'font-tab')
                for page in (epub_page,pdf_page):
                    self.assertIn('fa-layer-group',page.get_element_by_id('bookshelfBtn').xpath('.//i')[0].get('class'))
                    self.assertIn('fa-bookmark',page.xpath('//*[@data-bookmark-toggle]')[0].xpath('.//i')[0].get('class'))
                    preference=page.get_element_by_id('notificationPosition')
                    self.assertEqual({option.get('value') for option in preference},{'auto','top','bottom','top-left','top-right','bottom-left','bottom-right'})
                    self.assertIsNotNone(page.get_element_by_id('notificationPreview'))

                pdf_page = parser.fromstring(pdf.create_pdf_chapter_template(0, 'document.pdf'))
                self.assertFalse(pdf_page.xpath('//*[@id="textAlignmentSelect"]'))
                for page in (epub_page, pdf_page):
                    toggle = page.get_element_by_id('imageNoteEntrancesToggle')
                    self.assertIsNone(toggle.get('checked'))
                    self.assertTrue(toggle.xpath('ancestor::*[@id="reading-tab"]'))
                    help_button = page.get_element_by_id('imageNoteEntrancesHelp')
                    self.assertEqual(help_button.tag, 'button')
                    self.assertIsNotNone(help_button.get('data-settings-tip'))

    def test_pdf_metadata_hydrates_page_chapters_and_a_complete_page_toc(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            metadata = PDFMetadata(
                title='A PDF',
                authors=('Author One', 'Author Two'),
                tags=('reference',),
                language='fr',
                pages=(
                    PDFPageMetadata(1, 612.0, 792.0),
                    PDFPageMetadata(2, 792.0, 612.0, ('Opening', 'Part I')),
                    PDFPageMetadata(3, 612.0, 792.0),
                ),
                encrypted=False,
                has_extractable_text=True,
                cover=None,
            )

            processor = ReaderPageRenderer.from_pdf_metadata(
                book_id='pdf-book',
                metadata=metadata,
                cover_path='cover.png',
                asset_manifest=assets,
                urls=SiteURLs('/reader/'),
                deployment_mode='server',
            )

            pdf_html = processor.create_pdf_chapter_template(1, '/book/pdf-book/document.pdf')
            self.assertRegex(pdf_html, r'(?s)data-annotation-hub.*data-vocabulary="pdf-book".*data-reading-insights')

            self.assertEqual(processor.book_title, 'A PDF')
            self.assertEqual(processor.authors, ['Author One', 'Author Two'])
            self.assertEqual(processor.tags, ['reference'])
            self.assertEqual(processor.lang, 'fr')
            self.assertEqual(processor.get_metadata().cover, 'cover.png')
            self.assertEqual(processor.chapters, [
                {'title': 'Page 1', 'path': 'chapter_0.html'},
                {'title': 'Page 2', 'path': 'chapter_1.html'},
                {'title': 'Page 3', 'path': 'chapter_2.html'},
            ])
            self.assertEqual(processor._build_toc_data(), [
                {
                    'title': 'Page 1', 'level': 0, 'kind': 'chapter',
                    'chapter_index': 0, 'chapter_file': 'chapter_0.html',
                    'page_label': '1', 'outline_labels': [],
                },
                {
                    'title': 'Page 2', 'level': 0, 'kind': 'chapter',
                    'chapter_index': 1, 'chapter_file': 'chapter_1.html',
                    'page_label': '2', 'outline_labels': ['Opening', 'Part I'],
                },
                {
                    'title': 'Page 3', 'level': 0, 'kind': 'chapter',
                    'chapter_index': 2, 'chapter_file': 'chapter_2.html',
                    'page_label': '3', 'outline_labels': [],
                },
            ])

            book_html = processor.render_index()
            self.assertIn('data-id="toc-container"', book_html)
            # Only outline entries are listed; the three page chapters are not.
            self.assertEqual(book_html.count('class="chapter-link"'), 1)
            self.assertIn('data-i18n="pdf.page"', book_html)
            self.assertEqual(book_html.count('Opening'), 1)
            self.assertEqual(book_html.count('Part I'), 1)
            self.assertNotIn('class="chapter-outline-labels"', book_html)
            self.assertNotIn('— Opening', book_html)
            self.assertIn('>Opening · Part I</span>', book_html)
            self.assertRegex(
                book_html,
                r'<a class="chapter-link" href="/reader/book/pdf-book/chapter_1\.html" '
                r'id="eb_ci_1" data-chapter-index="1">'
                r'<span class="chapter-title-with-sync"><span class="chapter-title"[^>]*>'
                r'Opening · Part I</span></span>'
                r'<span class="chapter-page" data-i18n="pdf\.page"',
            )
            self.assertNotIn('data-ai-reading-hub', book_html)
            self.assertNotIn('data-ai-book-chat', book_html)
            self.assertNotIn('data-ai-reading-indicators', book_html)
            self.assertIn('data-reading-insights', book_html)
            self.assertRegex(book_html, r'class="book-source-format"[^>]*data-i18n="pdf.formatBadge"')
            self.assertIn('aria-label="PDF"', book_html)

    def test_chapter_pages_prefetch_the_next_chapter_with_one_shared_asset(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            metadata = PDFMetadata(
                title='A PDF', authors=(), tags=(), language='en',
                pages=(
                    PDFPageMetadata(1, 612.0, 792.0),
                    PDFPageMetadata(2, 612.0, 792.0),
                ),
                encrypted=False, has_extractable_text=True, cover=None,
            )
            pdf = ReaderPageRenderer.from_pdf_metadata(
                book_id='pdf-book', metadata=metadata, cover_path=None,
                asset_manifest=assets, urls=SiteURLs('/reader/'),
                deployment_mode='server',
            )
            epub = EPUBProcessor(
                'book.epub', directory, asset_manifest=assets,
                book_id='epub-book', urls=SiteURLs('/reader/'),
                deployment_mode='ssg',
            )
            epub.book_title = 'An EPUB'
            epub.chapters = [{'title': 'One'}, {'title': 'Two'}]

            pdf_html = pdf.create_pdf_chapter_template(
                0, '/api/books/pdf-book/document',
            )
            epub_html = epub.create_chapter_template('<p>Text</p>', '', 0, 'One')
            prefetch_script = re.compile(
                r'<script src="((?:/reader)?/assets/immutable/chapter-prefetch\.[0-9a-f]{12}\.js)" defer></script>'
            )
            reader_script = re.compile(
                r'<script src="[^"]*/assets/immutable/chapter\.[0-9a-f]{12}\.js" defer></script>'
            )
            urls = []
            for markup in (epub_html, pdf_html):
                prefetch = prefetch_script.search(markup)
                reader = reader_script.search(markup)
                self.assertIsNotNone(prefetch)
                self.assertIsNotNone(reader)
                urls.append(prefetch.group(1))
                self.assertLess(
                    prefetch.start(),
                    reader.start(),
                    'the prefetch module must load before the reader script',
                )
            self.assertEqual(urls[0], urls[1], 'EPUB and PDF share the same prefetch module')

            chapter_js = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
            self.assertIn('window.EpubChapterPrefetch.create(', chapter_js)
            self.assertIn('chapterPrefetch.afterChapterRendered(', chapter_js)
            self.assertIn('chapterPrefetch.take(', chapter_js)

            for markup in (epub_html, pdf_html):
                self.assertIn('id="bookHomeLocateCurrent"', markup)
                self.assertIn(
                    'data-i18n-aria-label="reader.locateCurrentChapter"', markup,
                )
                self.assertIn('id="bookHomeShortcut"', markup)
                self.assertIn('id="mobileBookHomeShortcut"', markup)
                self.assertIn('href="index.html"', markup)

    def test_prefetched_navigation_invalidates_in_flight_chapter_requests(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        start = script.index('function navigateReaderChapter(')
        navigation = script[start:script.index('\n    function applyReaderChapterResponse(', start)]

        self.assertLess(
            navigation.index('activeReaderChapterRequest += 1;'),
            navigation.index('if (isContinuousScroll)'),
        )
        self.assertIn('if (readerChapterXhr) readerChapterXhr.abort();', navigation)

    def test_pdf_page_adds_only_a_scoped_descriptor_to_the_shared_reader(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            metadata = PDFMetadata(
                title='A PDF', authors=(), tags=(), language='en',
                pages=(
                    PDFPageMetadata(1, 612.0, 792.0),
                    PDFPageMetadata(2, 792.5, 612.25, ('Opening',)),
                    PDFPageMetadata(3, 612.0, 792.0),
                ),
                encrypted=False, has_extractable_text=True, cover=None,
            )
            pdf = ReaderPageRenderer.from_pdf_metadata(
                book_id='pdf-book', metadata=metadata, cover_path=None,
                asset_manifest=assets, urls=SiteURLs(),
                deployment_mode='server',
            )
            epub = EPUBProcessor(
                'book.epub', directory, asset_manifest=assets,
                book_id='epub-book', deployment_mode='server',
            )
            epub.book_title = 'An EPUB'
            epub.chapters = [{'title': 'One'}]

            pdf_html = pdf.create_pdf_chapter_template(
                1, '/api/books/pdf-book/document',
            )
            epub_html = epub.create_chapter_template('<p>Text</p>', '', 0, 'One')

            # Server renders the minimal reader at request time: no legacy
            # Kindle redirect scripts are embedded in the server templates.
            self.assertNotIn('kindle_chapter', epub_html)
            self.assertNotIn('location.replace', epub_html)

            shared_markers = (
                'class="chapter-top-bar app-header"',
                'id="bookHomeFloating"',
                'id="tocFloating"',
                'id="eb-content"',
                'id="paginationInfo"',
                'id="settingsModal"',
                'data-tab="font"',
                'id="font-tab"',
                'data-tab="reading"',
                'id="reading-tab"',
                'id="continuousScrollToggle"',
                'id="continuousScrollDirection"',
                'data-annotation-hub',
                'data-reading-insights',
            )
            for marker in shared_markers:
                self.assertEqual(pdf_html.count(marker), epub_html.count(marker), marker)

            # Drilling into a book's insights must offer the way back to the
            # overview on both formats, exactly like the book page does.
            for chapter_html in (epub_html, pdf_html):
                self.assertIn(
                    'data-reading-insights data-reading-insights-show-overview',
                    chapter_html,
                )

            for asset_name in (
                'chapter', 'annotation-position', 'annotation',
                'annotation-hub', 'dictionary', 'reading-insights',
            ):
                pattern = rf'/assets/immutable/{asset_name}\.[0-9a-f]{{12}}\.(?:js|css)'
                self.assertEqual(
                    re.findall(pattern, pdf_html), re.findall(pattern, epub_html),
                    asset_name,
                )

            self.assertIn('class="pdf-page-content"', pdf_html)
            self.assertIn('data-pdf-page-number="2"', pdf_html)
            self.assertIn('data-pdf-page-width="792.5"', pdf_html)
            self.assertIn('data-pdf-page-height="612.25"', pdf_html)
            self.assertIn('data-pdf-has-extractable-text="true"', pdf_html)
            self.assertIn('data-chapter-index="1"', pdf_html)
            self.assertIn('data-book-hash="pdf-book"', pdf_html)
            self.assertIn('aria-label="Page 2 of 3"', pdf_html)
            self.assertIn('data-i18n-aria-label="pdf.pageOf"', pdf_html)
            self.assertIn('window.EpubPDFConfig=', pdf_html)
            self.assertIn('"documentUrl":"/api/books/pdf-book/document"', pdf_html)
            self.assertNotIn('"pages":', pdf_html)
            self.assertIn('"hasExtractableText":true', pdf_html)
            self.assertRegex(
                pdf_html,
                r'"pdfjsModuleUrl":"/assets/immutable/vendor/pdfjs/build/pdf\.[0-9a-f]{12}\.mjs"',
            )
            self.assertRegex(
                pdf_html,
                r'"pdfjsWorkerUrl":"/assets/immutable/vendor/pdfjs/build/pdf\.worker\.[0-9a-f]{12}\.mjs"',
            )
            self.assertRegex(
                pdf_html,
                r'<link rel="stylesheet" href="/assets/immutable/pdf-chapter\.[0-9a-f]{12}\.css">',
            )
            self.assertRegex(
                pdf_html,
                r'<script src="/assets/immutable/pdf-chapter\.[0-9a-f]{12}\.js" defer></script>',
            )
            self.assertNotIn('pdf-chapter.', epub_html)
            self.assertIn('id="pdfSearchToggle"', pdf_html)
            self.assertIn('id="pdfSearchDrawer"', pdf_html)
            self.assertIn('class="toc-floating reader-drawer pdf-search-drawer"', pdf_html)
            self.assertIn('id="mobilePdfSearchToggle"', pdf_html)
            self.assertIn('id="mobilePdfZoomOut"', pdf_html)
            self.assertRegex(
                pdf_html,
                r'id="pageWidthSlider"[^>]+min="25"[^>]+max="400"[^>]+step="1"',
            )
            self.assertRegex(
                pdf_html,
                r'id="pageWidthValue"[^>]+type="number"[^>]+min="25"[^>]+max="400"',
            )
            self.assertIn('data-pdf-zoom-control', pdf_html)
            self.assertNotIn('id="fontSizeSlider"', pdf_html)
            self.assertIn('id="fontSizeSlider"', epub_html)
            self.assertIn('for="fontSizeSlider"', epub_html)
            self.assertRegex(
                epub_html,
                r'id="pageWidthSlider"[^>]+min="1"[^>]+max="4"[^>]+step="1"',
            )
            self.assertNotIn('id="pageWidthValue"', epub_html)
            for removed_pdf_action in (
                'id="pdfPrint"', 'id="pdfDownload"',
                'id="mobilePdfPrint"', 'id="mobilePdfDownload"',
                'data-ai-learning-canvas', 'data-ai-followup-drawer',
                'data-ai-reading-hub',
            ):
                self.assertNotIn(removed_pdf_action, pdf_html)
            self.assertIn('data-ai-learning-canvas', epub_html)
            self.assertIn('data-ai-followup-drawer', epub_html)
            self.assertIn('data-ai-reading-hub', epub_html)
            self.assertIn('<body class="pdf-source">', pdf_html)
            self.assertNotIn('<body class="pdf-source">', epub_html)
            pdf_css = Path('epub_browser/assets/pdf-chapter.css').read_text(encoding='utf-8')
            self.assertNotIn('body.pdf-source .container {', pdf_css)
            self.assertIn('body.pdf-source .eb-content-container {', pdf_css)
            self.assertIn('body.pdf-source .pdf-page-canvas {', pdf_css)
            self.assertIn('overflow: visible;', pdf_css)
            self.assertNotIn('id="pdfSearchToggle"', epub_html)
            self.assertNotIn('id="pdfSearchDrawer"', epub_html)
            self.assertNotIn('id="mobilePdfSearchToggle"', epub_html)
            self.assertNotIn('pdf-selection-menu', pdf_html)
            self.assertNotIn('cdn.', pdf_html)
            for duplicate_ui in (
                'pdf-reader', 'pdf-settings', 'pdf-selection-menu',
                'pdf-annotation-tab', 'pdf-annotation-toolbar',
            ):
                self.assertNotIn(duplicate_ui, pdf_html)

    def test_kindle_minimal_templates_are_self_contained_es5_and_cookie_driven(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor('book.epub', directory)
            processor.book_title = 'Kindle Book'
            processor.lang = 'en'
            processor.chapters = [
                {'title': 'One'}, {'title': 'Two'}, {'title': 'Three'},
            ]
            toc = processor._build_toc_data()
            self.assertEqual([item['title'] for item in toc], ['One', 'Two', 'Three'])

            index_html = processor.create_kindle_index_page(toc)
            self.assertIn('href="kindle_chapter_0.html"', index_html)
            self.assertIn('href="kindle_chapter_2.html"', index_html)
            self.assertIn('id="kResume"', index_html)
            self.assertIn('getCookie(', index_html)
            self.assertIn('Continue reading', index_html)
            self.assertIn('data-k-toc-chapter="2"', index_html)

            middle = processor.create_kindle_chapter_page('<p>Text</p>', '', 1, 'Two')
            self.assertIn('class="prev"', middle)
            self.assertIn('class="next"', middle)
            self.assertIn('href="kindle_chapter_0.html"', middle)
            self.assertIn('href="kindle_chapter_2.html"', middle)
            self.assertIn("chapter_1.html", middle)
            # Tap-to-turn toggle lives on chapter pages and stays ES5/cookie-driven.
            self.assertIn('id="kClickScroll"', middle)
            self.assertIn('kToggleClickScroll', middle)
            self.assertIn('data-i18n="tapTurn"', middle)
            self.assertIn("kindle_click_scroll", middle)
            self.assertIn('id="kReadingMode"', middle)
            self.assertIn("kindle_reading_mode", middle)
            self.assertIn('id="kSettingsBackdrop"', middle)
            self.assertIn('href="kindle.html#chapter-1"', middle)
            self.assertIn('id="kFontSizeValue"', middle)

            first = processor.create_kindle_chapter_page('<p>One</p>', '', 0, 'One')
            last = processor.create_kindle_chapter_page('<p>Three</p>', '', 2, 'Three')
            self.assertNotIn('class="prev"', first)
            self.assertNotIn('class="next"', last)
            self.assertIn('class="next"', first)
            self.assertIn('class="prev"', last)

            for page in (index_html, middle):
                self.assertNotIn('/assets/', page)
                self.assertIn('<style>', page)
                self.assertIn('<script>', page)
                # ES5 only and no browser APIs the legacy Kindle WebKit lacks.
                for banned in (
                    "=>", "const ", "let ", "Promise", "classList",
                    "localStorage", "fetch(", "addEventListener",
                ):
                    self.assertNotIn(banned, page)

    def test_kindle_index_without_toc_offers_chapter_jump(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor('book.epub', directory)
            processor.book_title = 'Kindle Book'
            processor.lang = 'en'
            processor.chapters = [{'title': 'One'}, {'title': 'Two'}]
            index_html = processor.create_kindle_index_page([])
        self.assertNotIn('class="k-toc"', index_html)
        self.assertIn('class="k-toc-empty"', index_html)
        self.assertIn('data-i18n="noContentsBook"', index_html)
        self.assertIn('id="kChapterJump"', index_html)
        self.assertIn('data-i18n-placeholder="goToChapter"', index_html)
        self.assertIn("kindle_chapter_' + (chapter - 1)", index_html)

    def test_kindle_minimal_library_page_is_self_contained_and_es5(self):
        with tempfile.TemporaryDirectory() as directory:
            books = (
                LibraryBook(
                    book_id='alpha',
                    title='Alpha Book',
                    authors=('One Author',),
                    tags=(),
                    cover=None,
                ),
                LibraryBook(
                    book_id='beta',
                    title='Beta Book',
                    authors=(),
                    tags=(),
                    cover=None,
                ),
            )
            page = render_kindle_library_page(books, SiteURLs())
            self.assertIn('href="/book/alpha/kindle.html"', page)
            self.assertIn('href="/book/beta/kindle.html"', page)
            self.assertIn('Alpha Book', page)
            self.assertIn('One Author', page)
            self.assertIn('kTheme', page)
            self.assertNotIn('/assets/', page)
            for banned in (
                "=>", "const ", "let ", "Promise", "classList",
            ):
                self.assertNotIn(banned, page)

    def test_kindle_library_links_pdf_books_with_image_pages(self):
        books = (
            LibraryBook('alpha', 'Alpha Book', ('One Author',), (), None),
            LibraryBook(
                'pdf-book', 'PDF Book', ('PDF Author',), (), None,
                source_format='pdf', kindle_pdf=True,
            ),
        )
        page = render_kindle_library_page(books, SiteURLs())
        self.assertIn('href="/book/alpha/kindle.html"', page)
        self.assertIn('data-book="pdf-book"', page)
        self.assertIn('data-format="pdf"', page)
        self.assertIn('class="k-lib-format"', page)
        self.assertIn('href="/book/pdf-book/kindle.html"', page)
        pdf_row = page.split('data-book="pdf-book"', 1)[1].split('</li>', 1)[0]
        self.assertIn('href="/book/pdf-book/kindle.html"', pdf_row)
        self.assertNotIn('aria-disabled', pdf_row)
        self.assertNotIn('data-i18n="pdfUnsupported"', pdf_row)
        self.assertNotIn('/assets/', page)

    def test_kindle_library_links_pdf_books_without_pages_to_book_page(self):
        books = (
            LibraryBook('alpha', 'Alpha Book', ('One Author',), (), None),
            LibraryBook(
                'pdf-book', 'PDF Book', ('PDF Author',), (), None,
                source_format='pdf',
            ),
        )
        page = render_kindle_library_page(books, SiteURLs())
        self.assertIn('href="/book/alpha/kindle.html"', page)
        self.assertIn('data-book="pdf-book"', page)
        self.assertIn('data-format="pdf"', page)
        self.assertIn('class="k-lib-format"', page)
        # The shelf never claims Kindle mode cannot read PDFs in general; the
        # per-book limitation is only explained on the book page.
        self.assertNotIn('pdfUnsupported', page)
        self.assertNotIn('k-lib-unsupported', page)
        pdf_row = page.split('data-book="pdf-book"', 1)[1].split('</li>', 1)[0]
        self.assertIn('href="/book/pdf-book/kindle.html"', pdf_row)
        self.assertNotIn('aria-disabled', pdf_row)
        self.assertNotIn('/assets/', page)

    def test_kindle_pdf_page_reader_is_dependency_free_es5(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            metadata = PDFMetadata(
                title='A PDF', authors=(), tags=(), language='en',
                pages=(
                    PDFPageMetadata(1, 612.0, 792.0),
                    PDFPageMetadata(2, 612.0, 792.0),
                ),
                encrypted=False, has_extractable_text=True, cover=None,
            )
            renderer = ReaderPageRenderer.from_pdf_metadata(
                book_id='pdf-book', metadata=metadata, cover_path=None,
                asset_manifest=assets,
                urls=SiteURLs(), deployment_mode='ssg',
            )
            page = renderer.create_kindle_pdf_page(2)
            landscape_page = renderer.create_kindle_pdf_page(2, landscape=True)
        self.assertIn('kindle_pdf/page_', page)
        self.assertIn("image.src = 'kindle_pdf/page_'", page)
        self.assertIn('class="k-header k-reader-header"', page)
        self.assertIn('class="k-reader-footer"', page)
        self.assertIn('aria-modal="true"', page)
        self.assertIn('data-i18n="fitPage"', page)
        self.assertIn('data-i18n-aria-label="goToPage"', page)
        self.assertIn('role="status"', page)
        self.assertIn('var kPdfLandscape = true;', landscape_page)
        self.assertIn('id="kPdfPrev"', page)
        self.assertIn('id="kPdfNext"', page)
        self.assertIn('kPdfShow', page)
        self.assertIn('kindle_pdf_pos_', page)
        self.assertIn('href="kindle.html"', page)
        self.assertIn('data-i18n="contents"', page)
        self.assertIn('data-k-pdf-fit="width"', page)
        self.assertIn('kPdfZoomStep(-1)', page)
        self.assertIn('kPdfZoomStep(1)', page)
        self.assertIn('data-i18n-aria-label="zoomOut"', page)
        self.assertIn('id="kPdfScaleValue"', page)
        self.assertNotIn('/assets/', page)
        for banned in ("=>", "const ", "let ", "Promise", "classList"):
            self.assertNotIn(banned, page)

    def test_kindle_pdf_toc_page_lists_outline_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            metadata = PDFMetadata(
                title='A PDF', authors=(), tags=(), language='en',
                pages=(
                    PDFPageMetadata(1, 612.0, 792.0, ('Cover',)),
                    PDFPageMetadata(2, 612.0, 792.0, ('Chapter One', 'Part I')),
                    PDFPageMetadata(3, 612.0, 792.0),
                ),
                encrypted=False, has_extractable_text=True, cover=None,
            )
            renderer = ReaderPageRenderer.from_pdf_metadata(
                book_id='pdf-book', metadata=metadata, cover_path=None,
                asset_manifest=assets,
                urls=SiteURLs(), deployment_mode='ssg',
            )
            toc = renderer.create_kindle_pdf_toc_page()
        self.assertIn('href="kindle_chapter.html#page-1"', toc)
        self.assertIn('href="kindle_chapter.html#page-2"', toc)
        self.assertNotIn('href="kindle_chapter.html#page-3"', toc)
        self.assertIn('Chapter One', toc)
        self.assertIn('Part I', toc)
        self.assertIn('href="/kindle-library.html"', toc)
        self.assertIn('data-i18n="contents"', toc)
        self.assertNotIn('/assets/', toc)
        for banned in ("=>", "const ", "let ", "Promise", "classList"):
            self.assertNotIn(banned, toc)

    def test_kindle_pdf_toc_page_without_outline_offers_page_jump(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            metadata = PDFMetadata(
                title='A PDF', authors=(), tags=(), language='en',
                pages=(
                    PDFPageMetadata(1, 612.0, 792.0),
                    PDFPageMetadata(2, 612.0, 792.0),
                    PDFPageMetadata(3, 612.0, 792.0),
                ),
                encrypted=False, has_extractable_text=True, cover=None,
            )
            renderer = ReaderPageRenderer.from_pdf_metadata(
                book_id='pdf-book', metadata=metadata, cover_path=None,
                asset_manifest=assets,
                urls=SiteURLs(), deployment_mode='ssg',
            )
            toc = renderer.create_kindle_pdf_toc_page()
            index = renderer.render_index()
        self.assertNotIn('data-k-pdf-page=', toc)
        self.assertIn('class="k-toc-empty"', toc)
        self.assertIn('id="kPdfTocPage"', toc)
        self.assertIn('max="3"', toc)
        self.assertIn('data-i18n="noContents"', toc)
        self.assertIn('data-i18n="jump"', toc)
        self.assertNotIn('class="chapter-link"', index)
        self.assertIn('class="toc-empty"', index)
        self.assertIn('id="pdfTocPage"', index)
        self.assertIn('data-i18n="pdf.noContents"', index)

    def test_book_page_empty_toc_uses_the_same_state_for_epub_and_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            epub = ReaderPageRenderer(
                book_id='epub-book',
                metadata=BookMetadata(
                    title='An EPUB', authors=('A',), tags=(), language='en',
                    cover=None, epub_identifier='urn:epub', source_format='epub',
                ),
                chapters=[{'title': 'One', 'path': 'chapter_0.html'}],
                toc=[{
                    'title': 'Missing', 'src': 'missing.xhtml',
                    'level': 0, 'kind': 'chapter',
                }],
                description='',
                asset_manifest=assets,
                deployment_mode='ssg',
                urls=SiteURLs(),
                ai_reading_enabled=False,
            )
            epub_index = epub.render_index()
            pdf_metadata = PDFMetadata(
                title='A PDF', authors=(), tags=(), language='en',
                pages=(PDFPageMetadata(1, 612.0, 792.0),),
                encrypted=False, has_extractable_text=True, cover=None,
            )
            pdf = ReaderPageRenderer.from_pdf_metadata(
                book_id='pdf-book', metadata=pdf_metadata, cover_path=None,
                asset_manifest=assets,
                urls=SiteURLs(), deployment_mode='ssg',
            )
            pdf_index = pdf.render_index()
        self.assertNotIn('class="chapter-link"', epub_index)
        self.assertIn('class="toc-empty"', epub_index)
        self.assertIn('data-i18n="book.noContents"', epub_index)
        # EPUB jumps by chapter number, PDF by page number, same layout.
        self.assertIn('id="epubTocChapter"', epub_index)
        self.assertIn('data-i18n-placeholder="book.goToChapter"', epub_index)
        self.assertIn("chapter_' + (chapter - 1)", epub_index)
        self.assertIn('class="toc-empty"', pdf_index)
        self.assertIn('id="pdfTocPage"', pdf_index)

    def test_kindle_pdf_page_reader_degrades_for_encrypted_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            metadata = PDFMetadata(
                title='A PDF', authors=(), tags=(), language='en',
                pages=(PDFPageMetadata(1, 612.0, 792.0),),
                encrypted=True, has_extractable_text=False, cover=None,
            )
            renderer = ReaderPageRenderer.from_pdf_metadata(
                book_id='pdf-book', metadata=metadata, cover_path=None,
                asset_manifest=assets,
                urls=SiteURLs(), deployment_mode='ssg',
            )
            page = renderer.create_kindle_pdf_page(1, unsupported=True)
        self.assertIn('data-i18n="pdfUnsupported"', page)
        self.assertIn('href="/kindle-library.html"', page)
        self.assertNotIn('id="kPdfPage"', page)

    def test_ssg_kindle_library_links_pdf_books_with_image_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            books = (
                LibraryBook('epub-book', 'EPUB Book', (), (), None),
                LibraryBook(
                    'pdf-book', 'PDF Book', (), (), None,
                    source_format='pdf', kindle_pdf=True,
                ),
            )
            publish_library_shell(
                root, books, assets, SiteURLs(), kindle=True
            )
            page = (root / 'kindle-library.html').read_text(encoding='utf-8')
            self.assertIn('href="/book/epub-book/kindle.html"', page)
            self.assertIn('data-book="pdf-book"', page)
            self.assertIn('data-format="pdf"', page)
            self.assertIn('href="/book/pdf-book/kindle.html"', page)
            pdf_row = page.split('data-book="pdf-book"', 1)[1].split('</li>', 1)[0]
            self.assertIn('href="/book/pdf-book/kindle.html"', pdf_row)
            self.assertNotIn('aria-disabled', pdf_row)
            self.assertNotIn('data-i18n="pdfUnsupported"', pdf_row)
            metadata = json.loads(
                (root / 'book-metadata.json').read_text(encoding='utf-8')
            )
            pdf_entry = next(item for item in metadata if item['hash'] == 'pdf-book')
            self.assertTrue(pdf_entry['kindlePdf'])

    def test_ssg_kindle_library_links_pdf_books_without_pages_to_book_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            books = (
                LibraryBook('epub-book', 'EPUB Book', (), (), None),
                LibraryBook(
                    'pdf-book', 'PDF Book', (), (), None, source_format='pdf',
                ),
            )
            publish_library_shell(
                root, books, assets, SiteURLs(), kindle=True
            )
            page = (root / 'kindle-library.html').read_text(encoding='utf-8')
            self.assertIn('href="/book/epub-book/kindle.html"', page)
            self.assertIn('data-book="pdf-book"', page)
            self.assertIn('data-format="pdf"', page)
            self.assertNotIn('k-lib-unsupported', page)
            self.assertNotIn('pdfUnsupported', page)
            self.assertIn('href="/book/pdf-book/kindle.html"', page)

    def test_ssg_chapter_template_embeds_kindle_entry_script(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            epub = EPUBProcessor(
                'book.epub', directory, asset_manifest=assets,
                book_id='epub-book', deployment_mode='ssg',
                kindle_support=True,
            )
            epub.book_title = 'An EPUB'
            epub.chapters = [{'title': 'One'}, {'title': 'Two'}]
            chapter_html = epub.create_chapter_template('<p>Text</p>', '', 1, 'Two')
            self.assertIn(
                "location.replace('kindle_chapter_1.html')", chapter_html
            )
            self.assertIn("ua.indexOf('silk') !== -1", chapter_html)
            self.assertIn('full=1', chapter_html)

    def test_ssg_chapter_template_omits_kindle_entry_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            epub = EPUBProcessor('book.epub', directory, deployment_mode='ssg')
            epub.book_title = 'An EPUB'
            epub.chapters = [{'title': 'One'}, {'title': 'Two'}]
            chapter_html = epub.create_chapter_template('<p>Text</p>', '', 1, 'Two')
            self.assertNotIn('kindle_chapter', chapter_html)
            self.assertNotIn('location.replace', chapter_html)

    def test_ssg_library_shell_kindle_support_is_opt_in(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            books = (LibraryBook('alpha', 'Alpha', ('A',), (), None),)
            publish_library_shell(
                Path(directory), books, assets, SiteURLs(), kindle=True
            )
            self.assertTrue((Path(directory) / 'kindle-library.html').exists())
            library_html = Path(directory, 'index.html').read_text(encoding='utf-8')
            self.assertIn(
                "location.replace('kindle-library.html')", library_html
            )
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            books = (LibraryBook('alpha', 'Alpha', ('A',), (), None),)
            publish_library_shell(
                Path(directory), books, assets, SiteURLs()
            )
            self.assertFalse((Path(directory) / 'kindle-library.html').exists())
            library_html = Path(directory, 'index.html').read_text(encoding='utf-8')
            self.assertNotIn('kindle-library.html', library_html)

    def test_ssg_kindle_library_publishes_bounded_catalogue_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            urls = SiteURLs("/reader")
            assets = AssetPublisher(Path('epub_browser/assets'), directory).publish()
            books = tuple(
                LibraryBook(f'book-{i:02}', f'Book {i}', (), (), None, chapter_count=2)
                for i in range(13)
            )
            publish_library_shell(root, books, assets, urls, kindle=True)
            first = (root / 'kindle-library.html').read_text(encoding='utf-8')
            second = (root / 'kindle-library-2.html').read_text(encoding='utf-8')
            self.assertEqual(first.count('<li data-book='), 12)
            self.assertNotIn('data-book="book-12"', first)
            self.assertEqual(second.count('<li data-book='), 1)
            self.assertIn('data-book="book-12"', second)
            self.assertIn('href="/reader/kindle-library-2.html#kAllBooks"', first)
            self.assertIn('href="/reader/kindle-library.html#kAllBooks"', second)

    def test_server_library_shell_writes_no_kindle_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'), directory,
            ).publish()
            publish_library_shell(
                Path(directory), (), assets, SiteURLs(), deployment_mode='server'
            )
            self.assertFalse((Path(directory) / 'kindle-library.html').exists())
            library_html = Path(directory, 'index.html').read_text(encoding='utf-8')
            self.assertNotIn('kindle-library.html', library_html)

    def test_server_includes_real_account_controls_but_ssg_includes_none(self):
        server_html = self._server_html()
        ssg_html = self._library_html()

        for control_id in (
            "accountMenu",
            "accountPanel",
            "accountAppearanceTab",
            "accountAppearancePanel",
            "accountDayTheme",
            "accountNightTheme",
            "accountAutoTheme",
            "accountPasswordForm",
            "sessionList",
            "patCreateForm",
            "patList",
            "patCreatedSecret",
            "patLive",
            "adminWebhooksSection",
            "adminWebhookForm",
            "adminWebhookSecretRegion",
            "adminWebhookList",
            "adminWebhookDeliveries",
            "adminMenu",
            "adminPanel",
            "adminClose",
            "adminUserForm",
            "adminBookSearch",
            "adminBookVisibilityFilter",
            "adminBookTagFilter",
            "adminBookSort",
            "adminBookPageSize",
            "adminBookRefresh",
            "adminBookList",
            "adminBookLegacyList",
            "adminBookPagination",
            "adminBookLive",
            "adminBookEditorModal",
            "adminBookEditorContent",
            "adminBookEditorClose",
        ):
            self.assertRegex(server_html, rf'\bid=(?:["\'])?{control_id}(?:["\' >])')
            self.assertNotIn(control_id, ssg_html)

        self.assertRegex(
            server_html,
            r'/assets/immutable/auth\.[0-9a-f]{12}\.js',
        )
        self.assertNotIn('auth.js', ssg_html)
        self.assertNotRegex(ssg_html, r'/assets/immutable/auth\.[0-9a-f]{12}\.js')
        self.assertNotIn('readingInsights.navigation', ssg_html)
        self.assertNotIn('reading-insights', ssg_html)
        self.assertLess(server_html.index('/immutable/auth.'), server_html.rindex('/immutable/library.'))
        self.assertNotIn('id=loginForm', server_html)
        self.assertRegex(
            server_html,
            r'/assets/immutable/account\.[0-9a-f]{12}\.css',
        )
        self.assertRegex(server_html, r'class=(?:["\'])?account-layout(?:["\' >])')
        self.assertRegex(server_html, r'class=(?:["\'])?account-grid(?:["\' >])')
        self.assertRegex(server_html, r'data-i18n=(?:["\'])?account\.pats\.title(?:["\' >])')
        self.assertRegex(server_html, r'data-i18n=(?:["\'])?account\.pats\.neverExpiresWarning(?:["\' >])')
        self.assertLess(
            server_html.index('id="adminSectionBooksTab"'),
            server_html.index('id="adminSectionWebhooksTab"'),
        )

    def test_server_admin_books_surface_is_semantic_and_localized(self):
        server_html = self._server_html()
        ssg_html = self._library_html()

        self.assertRegex(
            server_html,
            r'<section\b[^>]*aria-labelledby=(?:["\'])?adminSectionBooksTab',
        )
        for key in ('searchLabel', 'visibilityFilter', 'tagFilter', 'pageSize', 'refresh'):
            self.assertIn('data-i18n="admin.books.' + key + '"', server_html)
        self.assertIn('data-i18n="library.sort.label"', server_html)
        self.assertIn('data-i18n-placeholder="admin.books.searchPlaceholder"', server_html)
        self.assertRegex(server_html, r'<input\b(?=[^>]*id=(?:["\'])?adminBookSearch)(?=[^>]*type=(?:["\'])?search)')
        self.assertRegex(server_html, r'<div\b(?=[^>]*id=(?:["\'])?adminBookTableSurface)(?=[^>]*hidden)')
        self.assertRegex(server_html, r'<div\b(?=[^>]*id=(?:["\'])?adminBookTableSurface)(?=[^>]*class=(?:["\'])?admin-books-workspace)')
        self.assertRegex(server_html, r'<div\b(?=[^>]*class=(?:["\'])?account-form admin-books-controls)(?=[^>]*role=(?:["\'])?search)(?=[^>]*aria-labelledby=(?:["\'])?adminBooksTitle)')
        self.assertRegex(server_html, r'<table\b[^>]*class=(?:["\'])?account-admin-table')
        self.assertRegex(server_html, r'<tbody\b[^>]*id=(?:["\'])?adminBookList')
        self.assertRegex(server_html, r'<ul\b[^>]*id=(?:["\'])?adminBookLegacyList')
        self.assertRegex(server_html, r'<nav\b[^>]*id=(?:["\'])?adminBookPagination')
        self.assertRegex(server_html, r'<p\b(?=[^>]*id=(?:["\'])?adminBookLive)(?=[^>]*aria-live=(?:["\'])?polite)')
        self.assertRegex(
            server_html,
            r'<div\b(?=[^>]*id=(?:["\'])?adminBookEditorModal)'
            r'(?=[^>]*role=(?:["\'])?dialog)'
            r'(?=[^>]*aria-modal=(?:["\'])?true)'
            r'(?=[^>]*aria-hidden=(?:["\'])?true)'
            r'(?=[^>]*hidden)',
        )
        self.assertRegex(
            server_html,
            r'<button\b(?=[^>]*id=(?:["\'])?adminBookEditorClose)'
            r'(?=[^>]*data-i18n-aria-label=(?:["\'])?admin.books.closeEditor)',
        )
        for key in ('book', 'access', 'profile', 'results', 'updated', 'action'):
            self.assertIn('data-i18n="admin.books.header.' + key + '"', server_html)
        for value in ('10', '20', '50', '100'):
            self.assertRegex(server_html, r'<option\b[^>]*value=(?:["\'])?' + value + r'(?:["\' >])')
        self.assertRegex(server_html, r'<option\b(?=[^>]*value=(?:["\'])?20)(?=[^>]*selected)')
        for control_id in (
            'adminBookSearch', 'adminBookVisibilityFilter', 'adminBookTagFilter', 'adminBookSort',
            'adminBookPageSize', 'adminBookRefresh', 'adminBookList',
            'adminBookLegacyList', 'adminBookPagination', 'adminBookLive',
        ):
            self.assertNotIn(control_id, ssg_html)

    def test_dictionary_import_uses_custom_file_controls_without_a_progress_surface(self):
        server_html = self._server_html()
        account_css = Path('epub_browser/assets/account.css').read_text(encoding='utf-8')
        auth_js = Path('epub_browser/assets/auth.js').read_text(encoding='utf-8')

        self.assertRegex(server_html, r'<input\b(?=[^>]*name=(?:["\'])?mdict_archive)(?=[^>]*class=(?:["\'])?account-file-input)')
        self.assertRegex(server_html, r'\bdata-account-file-name=(?:["\'])?mdict_archive(?:["\' >])')
        self.assertRegex(
            server_html,
            r'\baccept=(?:["\'])?\.zip,application/zip,application/octet-stream(?:["\' >])',
        )
        self.assertNotIn('adminDictionaryProgress', server_html)
        self.assertNotIn('setDictionaryProgress', auth_js)
        self.assertNotIn("loadDictionaries({silent: true})", auth_js)
        self.assertIn('function confirmDictionaryAction', auth_js)
        self.assertIn('root.EpubDialog.confirm', auth_js)
        self.assertNotIn("confirmAdminAction('admin.confirmDeleteDictionary'", auth_js)
        self.assertNotIn("dictionary_media_upload_failed", auth_js)
        self.assertIn("'X-EPUB-Browser-Dictionary-Format': format", auth_js)
        self.assertIn("var text = key ? t(key) : '';", auth_js)
        self.assertIn("var setDictionaryFormat = function() {};", auth_js)
        self.assertIn("setDictionaryFormat = function(format) {", auth_js)
        self.assertRegex(server_html, r'<section\b[^>]*id=(?:["\'])?adminSystemLimits')
        self.assertIn('data-i18n="admin.systemLimits"', server_html)
        self.assertIn('data-i18n="admin.systemLimitsDescription"', server_html)
        self.assertIn('no built-in capacity, count, or concurrency limit', server_html)
        self.assertNotIn('512 MB', server_html)
        self.assertNotIn('500,000 entries', server_html)
        self.assertNotIn('16 KB', server_html)
        self.assertNotIn('1–4 requests', server_html)
        self.assertIn('.dictionary-format-option input {', account_css)
        self.assertIn('clip-path: inset(50%);', account_css)
        self.assertNotIn('.dictionary-format-option input:checked {', account_css)

    def test_server_admin_ai_jobs_surface_is_semantic_and_localized(self):
        server_html = self._server_html()
        ssg_html = self._library_html()

        for panel_class, panel_id, key in (
            ('admin-ai-configuration-panel', 'adminAiConfigurationTitle', 'admin.ai.configuration'),
            ('admin-ai-permissions-panel', 'adminAiPermissionsTitle', 'admin.ai.permissions'),
            ('admin-ai-jobs', 'adminAiJobsTitle', 'admin.ai.jobs.title'),
        ):
            self.assertIn(panel_class, server_html)
            self.assertRegex(
                server_html,
                rf'<(?:section|h4)\b[^>]*(?:id=(?:["\'])?{panel_id}|aria-labelledby=(?:["\'])?{panel_id})',
            )
            self.assertIn('data-i18n="' + key + '"', server_html)
        self.assertRegex(
            server_html,
            r'<section\b[^>]*(?:id=(?:["\'])?adminAiConfigurationSection|'
            r'aria-labelledby=(?:["\'])?adminSectionAiConfigurationTab)',
        )
        self.assertRegex(
            server_html,
            r'<section\b[^>]*(?:id=(?:["\'])?adminAiPermissionsSection|'
            r'aria-labelledby=(?:["\'])?adminSectionAiPermissionsTab)',
        )
        self.assertRegex(server_html, r'<section\b[^>]*aria-labelledby=(?:["\'])?adminSectionAiJobsTab')
        self.assertIn('data-i18n="admin.ai.jobs.statusFilter"', server_html)
        self.assertIn('data-i18n="admin.ai.jobs.pageSize"', server_html)
        self.assertIn('data-i18n="admin.ai.jobs.refresh"', server_html)
        self.assertRegex(server_html, r'<table\b[^>]*class=(?:["\'])?account-admin-table')
        self.assertIn('<thead>', server_html)
        self.assertRegex(server_html, r'<tbody\b[^>]*id=(?:["\'])?adminAiJobsBody')
        self.assertRegex(server_html, r'<nav\b[^>]*id=(?:["\'])?adminAiJobsPagination')
        self.assertRegex(
            server_html,
            r'<p\b(?=[^>]*id=(?:["\'])?adminAiJobsLive)(?=[^>]*aria-live=(?:["\'])?polite)',
        )
        for status in ('all', 'queued', 'running', 'complete', 'failed', 'interrupted'):
            self.assertIn('data-i18n="admin.ai.jobs.status.' + status + '"', server_html)
        for page_size in ('10', '20', '50', '100'):
            self.assertRegex(
                server_html,
                r'<option\b[^>]*value=(?:["\'])?' + page_size + r'(?:["\' >])',
            )
        for control_id in (
            'adminAiJobsStatus', 'adminAiJobsPageSize', 'adminAiJobsRefresh',
            'adminAiJobsBody', 'adminAiJobsPagination', 'adminAiJobsLive',
        ):
            self.assertNotIn(control_id, ssg_html)

    def test_admin_ai_job_table_uses_page_flow_without_a_nested_scroller(self):
        stylesheet = Path('epub_browser/assets/account.css').read_text(
            encoding='utf-8'
        )
        scroll_start = stylesheet.index('.admin-ai-jobs-table-scroll,')
        scroll_rule = stylesheet[scroll_start:stylesheet.index('}', scroll_start)]
        table_start = stylesheet.index('.admin-ai-jobs-table {')
        table_rule = stylesheet[table_start:stylesheet.index('}', table_start)]

        self.assertIn('max-height: none;', scroll_rule)
        self.assertIn('overflow: visible;', scroll_rule)
        self.assertIn('min-width: 0;', table_rule)
        self.assertIn('table-layout: fixed;', table_rule)
        self.assertIn('@media (max-width: 820px)', stylesheet)
        self.assertIn('content: attr(data-label);', stylesheet)

    def test_admin_ai_and_book_tables_use_page_flow_for_the_current_page(self):
        stylesheet = Path('epub_browser/assets/account.css').read_text(
            encoding='utf-8'
        )
        rule_start = stylesheet.index('.admin-ai-jobs-table-scroll,')
        table_rule = stylesheet[rule_start:stylesheet.index('}', rule_start)]

        self.assertIn('.admin-books-table-scroll {', table_rule)
        self.assertIn('min-height: 0;', table_rule)
        self.assertIn('max-height: none;', table_rule)
        self.assertIn('overflow: visible;', table_rule)
        self.assertRegex(
            stylesheet,
            r'@media \(max-width: 1200px\)[\s\S]*?'
            r'\.admin-books-table-scroll\s*\{[^}]*overflow-x:\s*auto;',
        )

    def test_shared_locale_navigation_clips_accessibility_text_without_removing_it(self):
        stylesheet = Path('epub_browser/assets/breadcrumb.css').read_text(
            encoding='utf-8'
        )

        rule_start = stylesheet.find('.app-nav-locale .sr-only {')
        self.assertNotEqual(rule_start, -1)
        hidden_rule = stylesheet[rule_start:stylesheet.index('}', rule_start)]
        for declaration in (
            'position: absolute !important;',
            'width: 1px !important;',
            'height: 1px !important;',
            'overflow: hidden !important;',
            'clip-path: inset(50%) !important;',
            'white-space: nowrap !important;',
        ):
            self.assertIn(declaration, hidden_rule)
        self.assertNotIn('display: none', hidden_rule)
        self.assertNotIn('visibility: hidden', hidden_rule)
        for surface, html in (
            ('book', self._book_html()),
            ('chapter', self._chapter_html()),
        ):
            with self.subTest(surface=surface):
                self.assertRegex(
                    html,
                    r'<span\b(?=[^>]*id=(?:["\'])?localeCurrentLabel)'
                    r'(?=[^>]*class=(?:["\'])?sr-only)',
                )
                self.assertRegex(
                    html,
                    r'<select\b(?=[^>]*id=(?:["\'])?localeSelect)'
                    r'(?=[^>]*class=(?:["\'])?sr-only)',
                )

    def test_server_account_chrome_has_accessible_oidc_account_and_admin_surfaces(self):
        server_html = self._server_html()

        for attribute, value in (
            ('id', 'accountOidcCard'), ('id', 'accountOidcList'),
            ('id', 'accountOidcLink'), ('id', 'accountOidcUnlink'),
            ('id', 'adminSectionOidcTab'), ('aria-controls', 'adminOidcSection'),
            ('id', 'adminOidcSection'), ('data-admin-panel', 'oidc'),
            ('id', 'adminOidcForm'), ('id', 'adminOidcMessage'),
            ('aria-live', 'polite'),
        ):
            self.assertRegex(
                server_html,
                rf'{re.escape(attribute)}=(?:["\'])?{re.escape(value)}',
            )
        self.assertRegex(
            server_html,
            r'<select\b(?=[^>]*id=(?:["\'])?localeSelect)'
            r'(?=[^>]*class=(?:["\'])?sr-only)',
        )

    def test_admin_book_table_uses_page_flow_with_nonvisual_accessibility_copy(self):
        server_html = self._server_html()
        stylesheet = Path('epub_browser/assets/account.css').read_text(
            encoding='utf-8'
        )

        rule_start = stylesheet.index('.admin-books-table-scroll {')
        table_scroll_rule = stylesheet[rule_start:stylesheet.index('}', rule_start)]
        self.assertIn('min-height: 0;', table_scroll_rule)
        self.assertIn('max-height: none;', table_scroll_rule)
        self.assertIn('overflow: visible;', table_scroll_rule)
        self.assertRegex(
            stylesheet,
            r'@media \(max-width: 1200px\)[\s\S]*?'
            r'\.admin-books-table-scroll\s*\{[^}]*overflow-x:\s*auto;',
        )
        self.assertRegex(
            server_html,
            r'<h4\b(?=[^>]*id=(?:["\'])?adminBooksTitle)',
        )
        self.assertRegex(
            server_html,
            r'<caption\b[^>]*class=(?:["\'])?sr-only visually-hidden',
        )
        self.assertRegex(
            server_html,
            r'<p\b(?=[^>]*id=(?:["\'])?adminBookLive)'
            r'(?=[^>]*class=(?:["\'])?sr-only visually-hidden)',
        )

    def test_account_surfaces_use_the_library_form_and_card_system(self):
        stylesheet = Path('epub_browser/assets/account.css').read_text(
            encoding='utf-8'
        )

        for selector in (
            '.auth-card',
            '.auth-primary-button',
            '.account-layout',
            '.account-grid',
            '.account-card',
            '.account-form',
            '.account-list-item',
            '.account-user-item',
            '.account-user-badge',
            '.account-user-details',
            '.account-danger-action',
            '.account-oidc-summary',
        ):
            self.assertIn(selector, stylesheet)
        self.assertIn('.account-oidc-card .account-form-message:empty', stylesheet)
        self.assertIn('.account-oidc-empty {', stylesheet)
        self.assertIn('border: 0;', stylesheet[
            stylesheet.index('.account-oidc-empty {'):
            stylesheet.index('}', stylesheet.index('.account-oidc-empty {'))
        ])
        identity_rule = stylesheet[
            stylesheet.index('.account-oidc-identity {'):
            stylesheet.index('}', stylesheet.index('.account-oidc-identity {'))
        ]
        self.assertIn('border: 0;', identity_rule)
        self.assertIn('.account-oidc-actions .account-danger-action {', stylesheet)
        self.assertIn('.account-user-danger-zone {', stylesheet)
        self.assertIn('.account-user-danger-zone > .bookshelf-action-btn {', stylesheet)
        self.assertIn('@media (max-width: 560px)', stylesheet)
        self.assertIn('var(--button-bg, #4361ee)', stylesheet)

    def test_account_modal_keeps_dynamic_lists_scrollable_on_mobile(self):
        html = self._server_html()
        stylesheet = Path('epub_browser/assets/bookshelf.css').read_text(
            encoding='utf-8'
        )
        self.assertIn('.account-modal-body {', stylesheet)
        body_rule = stylesheet[
            stylesheet.index('.account-modal-body {'):
            stylesheet.index('}', stylesheet.index('.account-modal-body {'))
        ]

        self.assertRegex(html, r'class=(?:["\'])?account-modal-body(?:["\' >])')
        self.assertIn('display: flex;', body_rule)
        self.assertIn('flex-direction: column;', body_rule)
        self.assertIn('min-height: 0;', body_rule)
        self.assertIn('overflow-y: auto;', body_rule)
        self.assertRegex(html, r'id=(?:["\'])?accountPanelLoading(?:["\' >])')
        self.assertRegex(html, r'id=(?:["\'])?adminPanelLoading(?:["\' >])')

    def test_processor_convert_preserves_caller_supplied_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.epub"
            self._write_minimal_epub(source)

            processor = EPUBProcessor(
                str(source),
                str(root / "staging"),
                book_id="stable_id",
            )
            converted = processor.convert()

            self.assertIsInstance(converted, ConvertedBook)
            self.assertEqual(converted.book_id, "stable_id")
            self.assertEqual(converted.output_dir, root / "staging" / "epub_stable_id" / "web")
            self.assertEqual(processor.book_hash, "stable_id")
            self.assertEqual(converted.metadata.epub_identifier, "urn:test:stable")
            self.assertEqual(converted.chapter_count, 1)

    def test_server_processor_preserves_root_relative_navigation_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "root-relative-link.epub"
            navigation_path = (
                "/leetcode/ChapterFour/0001~0099/0001.Two-Sum/"
            )
            self._write_minimal_epub(
                source,
                chapter_body=f'<a href="{navigation_path}">Two Sum</a>',
            )
            processor = EPUBProcessor(
                str(source),
                str(root / "staging"),
                book_id="stable_id",
                deployment_mode="server",
            )

            converted = processor.convert()
            chapter = json.loads(
                Path(
                    converted.output_dir,
                    "content",
                    "chapter_0.json",
                ).read_text(encoding="utf-8")
            )

            self.assertIn(f'href="{navigation_path}"', chapter["content"])

    def test_processor_skips_non_linear_spine_items_from_public_chapters(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "non-linear-spine.epub"
            container = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
"""
            package = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Indexed</dc:title></metadata>
  <manifest>
    <item id="first" href="first.xhtml" media-type="application/xhtml+xml"/>
    <item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>
    <item id="leaders" href="leaders-one.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine><itemref idref="cover" linear="no"/><itemref idref="first"/><itemref idref="leaders"/></spine>
</package>
"""
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("mimetype", "application/epub+zip")
                archive.writestr("META-INF/container.xml", container)
                archive.writestr("OEBPS/content.opf", package)
                archive.writestr("OEBPS/first.xhtml", "<html><body><p>First</p></body></html>")
                archive.writestr(
                    "OEBPS/cover.xhtml",
                    "<html><body><p>Cover</p></body></html>",
                )
                archive.writestr("OEBPS/leaders-one.xhtml", "<html><body><p>Leader article</p></body></html>")

            processor = EPUBProcessor(str(source), str(root / "staging"))
            processor.extract_epub()
            self.assertTrue(processor.parse_opf("OEBPS/content.opf"))

            self.assertEqual(
                [chapter["path"] for chapter in processor.chapters],
                ["OEBPS/first.xhtml", "OEBPS/leaders-one.xhtml"],
            )
            self.assertEqual(
                [chapter["title"] for chapter in processor.chapters],
                ["Chapter 0", "Chapter 1"],
            )

    def test_ncx_section_that_repeats_first_article_target_does_not_consume_chapter_index(self):
        """OPF spine, not NCX grouping nodes, owns chapter_N indexes."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "grouped-toc.epub"
            container = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
"""
            package = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Grouped</dc:title></metadata>
  <manifest>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="article" href="article.xhtml" media-type="application/xhtml+xml"/>
    <item id="next" href="next.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine toc="ncx"><itemref idref="article"/><itemref idref="next"/></spine>
</package>
"""
            ncx = """<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <navMap>
    <navPoint id="section"><navLabel><text>Leaders</text></navLabel><content src="article.xhtml"/>
      <navPoint id="article"><navLabel><text>First article</text></navLabel><content src="article.xhtml"/></navPoint>
    </navPoint>
    <navPoint id="next"><navLabel><text>Next article</text></navLabel><content src="next.xhtml"/></navPoint>
  </navMap>
</ncx>
"""
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("mimetype", "application/epub+zip")
                archive.writestr("META-INF/container.xml", container)
                archive.writestr("OEBPS/content.opf", package)
                archive.writestr("OEBPS/toc.ncx", ncx)
                archive.writestr("OEBPS/article.xhtml", "<html><body>Article</body></html>")
                archive.writestr("OEBPS/next.xhtml", "<html><body>Next</body></html>")

            processor = EPUBProcessor(str(source), str(root / "staging"))
            processor.extract_epub()
            self.assertTrue(processor.parse_opf("OEBPS/content.opf"))

            self.assertEqual(
                [(chapter["title"], chapter["path"]) for chapter in processor.chapters],
                [
                    ("First article", "OEBPS/article.xhtml"),
                    ("Next article", "OEBPS/next.xhtml"),
                ],
            )
            self.assertEqual(
                processor._build_toc_data(),
                [
                    {"title": "Leaders", "level": 0, "kind": "chapter", "chapter_index": 0, "chapter_file": "chapter_0.html"},
                    {
                        "title": "First article", "level": 1,
                        "kind": "chapter", "chapter_index": 0,
                        "chapter_file": "chapter_0.html",
                    },
                    {
                        "title": "Next article", "level": 0,
                        "kind": "chapter", "chapter_index": 1,
                        "chapter_file": "chapter_1.html",
                    },
                ],
            )

    def test_epub3_navigation_document_is_preferred_over_ncx(self):
        """An EPUB 3 nav document supplies the authoritative hierarchical TOC."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "epub3-nav.epub"
            container = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
"""
            package = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>EPUB 3 navigation</dc:title></metadata>
  <manifest>
    <item id="nav" href="navigation.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="article" href="text/article.xhtml" media-type="application/xhtml+xml"/>
    <item id="next" href="text/next.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine toc="ncx"><itemref idref="article"/><itemref idref="next"/></spine>
</package>
"""
            ncx = """<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <navMap><navPoint id="legacy"><navLabel><text>Legacy title</text></navLabel><content src="text/article.xhtml"/></navPoint></navMap>
</ncx>
"""
            navigation = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
  <body>
    <nav epub:type="landmarks"><ol><li><a href="cover.xhtml">Cover</a></li></ol></nav>
    <nav epub:type="toc">
      <ol>
        <li><span>Part I</span><ol><li><a href="text/article.xhtml#start">Opening</a></li></ol></li>
        <li><a href="text/next.xhtml">Next article</a></li>
      </ol>
    </nav>
  </body>
</html>
"""
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("mimetype", "application/epub+zip")
                archive.writestr("META-INF/container.xml", container)
                archive.writestr("OEBPS/content.opf", package)
                archive.writestr("OEBPS/navigation.xhtml", navigation)
                archive.writestr("OEBPS/toc.ncx", ncx)
                archive.writestr("OEBPS/text/article.xhtml", "<html><body>Article</body></html>")
                archive.writestr("OEBPS/text/next.xhtml", "<html><body>Next</body></html>")

            processor = EPUBProcessor(str(source), str(root / "staging"))
            processor.extract_epub()
            self.assertTrue(processor.parse_opf("OEBPS/content.opf"))

            self.assertEqual(
                [(chapter["title"], chapter["path"]) for chapter in processor.chapters],
                [
                    ("Opening", "OEBPS/text/article.xhtml"),
                    ("Next article", "OEBPS/text/next.xhtml"),
                ],
            )
            self.assertEqual(
                processor._build_toc_data(),
                [
                    {"title": "Part I", "level": 0, "kind": "section"},
                    {
                        "title": "Opening", "level": 1, "kind": "chapter",
                        "chapter_index": 0, "chapter_file": "chapter_0.html", "anchor": "start",
                    },
                    {
                        "title": "Next article", "level": 0, "kind": "chapter",
                        "chapter_index": 1, "chapter_file": "chapter_1.html",
                    },
                ],
            )

    def test_real_section_index_page_keeps_its_own_opf_chapter_index(self):
        """A spine page must not vanish because NCX repeats its first child."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "section-index.epub"
            container = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
"""
            package = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Section index</dc:title></metadata>
  <manifest>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="section" href="leaders.xhtml" media-type="application/xhtml+xml"/>
    <item id="article" href="article.xhtml" media-type="application/xhtml+xml"/>
    <item id="next" href="next.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine toc="ncx"><itemref idref="section"/><itemref idref="article"/><itemref idref="next"/></spine>
</package>
"""
            ncx = """<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <navMap>
    <navPoint id="section"><navLabel><text>Leaders</text></navLabel><content src="article.xhtml"/>
      <navPoint id="article"><navLabel><text>First article</text></navLabel><content src="article.xhtml"/></navPoint>
    </navPoint>
    <navPoint id="next"><navLabel><text>Next article</text></navLabel><content src="next.xhtml"/></navPoint>
  </navMap>
</ncx>
"""
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("mimetype", "application/epub+zip")
                archive.writestr("META-INF/container.xml", container)
                archive.writestr("OEBPS/content.opf", package)
                archive.writestr("OEBPS/toc.ncx", ncx)
                archive.writestr(
                    "OEBPS/leaders.xhtml",
                    '<html><body><h2 class="section_index_title">Leaders</h2></body></html>',
                )
                archive.writestr("OEBPS/article.xhtml", "<html><body>Article</body></html>")
                archive.writestr("OEBPS/next.xhtml", "<html><body>Next</body></html>")

            processor = EPUBProcessor(str(source), str(root / "staging"))
            processor.extract_epub()
            self.assertTrue(processor.parse_opf("OEBPS/content.opf"))

            self.assertEqual(
                [chapter["title"] for chapter in processor.chapters],
                ["Leaders", "First article", "Next article"],
            )
            self.assertEqual(
                processor._build_toc_data(),
                [
                    {
                        "title": "Leaders", "level": 0,
                        "kind": "chapter", "chapter_index": 0,
                        "chapter_file": "chapter_0.html",
                    },
                    {
                        "title": "First article", "level": 1,
                        "kind": "chapter", "chapter_index": 1,
                        "chapter_file": "chapter_1.html",
                    },
                    {
                        "title": "Next article", "level": 0,
                        "kind": "chapter", "chapter_index": 2,
                        "chapter_file": "chapter_2.html",
                    },
                ],
            )

    def test_ncx_order_is_preserved_when_it_differs_from_spine_order(self):
        """The reader directory follows NCX; chapter_N still follows OPF."""
        processor = object.__new__(EPUBProcessor)
        processor.chapters = [
            {"title": "First in spine", "path": "OEBPS/first.xhtml"},
            {"title": "Second in spine", "path": "OEBPS/second.xhtml"},
        ]
        processor.toc = [
            {"title": "Second in NCX", "src": "OEBPS/second.xhtml", "level": 0},
            {"title": "First in NCX", "src": "OEBPS/first.xhtml", "level": 0},
        ]

        self.assertEqual(
            processor._build_toc_data(),
            [
                {
                    "title": "Second in NCX", "level": 0,
                    "kind": "chapter", "chapter_index": 1,
                    "chapter_file": "chapter_1.html",
                },
                {
                    "title": "First in NCX", "level": 0,
                    "kind": "chapter", "chapter_index": 0,
                    "chapter_file": "chapter_0.html",
                },
            ],
        )

    def test_ncx_omitted_spine_page_is_not_added_to_toc(self):
        """The reader directory is strictly the NCX, not a synthetic spine list."""
        processor = object.__new__(EPUBProcessor)
        processor.chapters = [
            {"title": "Cover page", "path": "OEBPS/cover.xhtml"},
            {"title": "Chapter", "path": "OEBPS/chapter.xhtml"},
        ]
        processor.toc = [
            {"title": "Chapter", "src": "OEBPS/chapter.xhtml", "level": 0},
        ]

        self.assertEqual(
            processor._build_toc_data(),
            [{
                "title": "Chapter", "level": 0,
                "kind": "chapter", "chapter_index": 1,
                "chapter_file": "chapter_1.html",
            }],
        )

    def test_processor_rejects_zip_entries_that_escape_extraction_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "unsafe.epub"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("../outside.txt", "escaped")

            processor = EPUBProcessor(str(source), str(root / "staging"))

            with self.assertRaisesRegex(ValueError, "Unsafe EPUB archive path"):
                processor.extract_epub()
            self.assertFalse(Path(processor.temp_dir, "outside.txt").exists())
            self.assertFalse((root / "outside.txt").exists())

    def test_processor_rejects_manifest_paths_that_escape_extraction_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "unsafe-manifest.epub"
            container = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>
"""
            package = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Unsafe</dc:title></metadata>
  <manifest><item id="chapter" href="../../../secret.html" media-type="application/xhtml+xml"/></manifest>
  <spine><itemref idref="chapter"/></spine>
</package>
"""
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("mimetype", "application/epub+zip")
                archive.writestr("META-INF/container.xml", container)
                archive.writestr("OEBPS/content.opf", package)

            processor = EPUBProcessor(str(source), str(root / "staging"))
            secret = Path(processor.temp_dir).parent / "secret.html"
            secret.write_text("LOCAL-SECRET-MUST-NOT-BE-PUBLISHED", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Unsafe EPUB internal path"):
                processor.convert()

            generated = Path(processor.web_dir)
            if generated.exists():
                for page in generated.rglob("*.html"):
                    self.assertNotIn(
                        "LOCAL-SECRET-MUST-NOT-BE-PUBLISHED",
                        page.read_text(encoding="utf-8"),
                    )

    def test_epub_internal_path_resolver_rejects_absolute_and_encoded_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor("book.epub", directory)

            self.assertEqual(
                processor._resolve_internal_path("chapter%201.xhtml", "OEBPS"),
                "OEBPS/chapter 1.xhtml",
            )
            self.assertEqual(
                processor._resolve_internal_path("../Images/cover.jpg", "OEBPS/Text"),
                "OEBPS/Images/cover.jpg",
            )
            for reference in (
                "../../secret.html",
                "%2e%2e/secret.html",
                "%252e%252e/secret.html",
                "/etc/passwd",
                "C:\\secret.html",
                "file:///etc/passwd",
            ):
                with self.subTest(reference=reference), self.assertRaisesRegex(
                    ValueError,
                    "Unsafe EPUB internal path",
                ):
                    processor._resolve_internal_path(reference, "OEBPS")

    def test_processor_rejects_traversal_in_chapter_resource_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "unsafe-link.epub"
            self._write_minimal_epub(
                source,
                chapter_body='<img src="../../../secret.png" alt="">',
            )
            processor = EPUBProcessor(str(source), str(root / "staging"))

            with self.assertRaisesRegex(ValueError, "Unsafe EPUB internal path"):
                processor.convert()

    def test_server_processor_makes_malicious_epub_markup_and_metadata_inert(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor(
                "book.epub",
                directory,
                deployment_mode="server",
            )
            processor.book_title = '</title><script id="title-payload">alert(1)</script>'
            processor.authors = ['<img src=x onerror="alert(2)">']
            processor.tags = ['</span><script id="tag-payload">alert(3)</script>']
            processor.description = '<img src=x onerror="alert(4)"><b>description</b>'
            processor.chapters = [{
                "title": '<svg onload="alert(5)">One</svg>',
                "path": "chapter.xhtml",
            }]
            processor.toc = [
                {
                    "title": '<img src=x onerror="alert(6)">Contents',
                    "src": "chapter.xhtml",
                    "level": 0,
                    "anchor": 'bad\" onmouseover=\"alert(7)',
                    "old_file_name": "chapter.xhtml",
                }
            ]
            Path(processor.web_dir).mkdir(parents=True)
            body, styles = processor.process_html_content(
                '''<html><head>
                <link rel="stylesheet" href="https://attacker.example/track.css">
                <style>@import "https://attacker.example/x"; p { color: red; }</style>
                </head><body>
                <script id="body-payload">alert(8)</script>
                <img src="javascript:alert(9)" onerror="alert(10)">
                <a href="JaVaScRiPt:alert(11)" onclick="alert(12)">unsafe</a>
                <form action="/logout"><button>submit</button></form>
                <iframe srcdoc="<script>alert(13)</script>"></iframe>
                <svg onload="alert(14)"><script>alert(15)</script></svg>
                <p class="kept">Safe text</p>
                </body></html>''',
                "chapter.xhtml",
            )
            chapter_html = processor.create_chapter_template(
                body,
                styles,
                0,
                processor.chapters[0]["title"],
            )
            processor.create_index_page()
            book_html = Path(processor.web_dir, "index.html").read_text(
                encoding="utf-8"
            )

        combined = book_html + chapter_html
        for payload in (
            '<script id="title-payload"',
            '<script id="tag-payload"',
            "body-payload",
            " onerror=",
            " onclick=",
            " onmouseover=",
            "javascript:",
            "attacker.example",
            'action="/logout"',
            "<iframe",
            "<svg",
        ):
            self.assertNotIn(payload.lower(), combined.lower())
        self.assertIn('alert(1)', book_html)
        self.assertIn('description', book_html)
        self.assertIn('<p class="kept">Safe text</p>', chapter_html)

    def test_server_processor_preserves_safe_epub_inline_styles(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor(
                "book.epub",
                directory,
                deployment_mode="server",
            )
            body, _ = processor.process_html_content(
                '''<body><p style="color: #234; text-align: center;
                background-image: url(https://attacker.example/pixel.png);
                behavior: url(#payload)" onclick="alert(1)">Styled text</p></body>''',
                "Text/chapter.xhtml",
            )

        self.assertIn('style="color: #234; text-align: center"', body)
        self.assertNotIn("attacker.example", body)
        self.assertNotIn("background-image", body)
        self.assertNotIn("behavior", body)
        self.assertNotIn("onclick", body)

    def test_server_processor_preserves_safe_css_rules_with_local_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor(
                "book.epub",
                directory,
                deployment_mode="server",
            )
            extracted = Path(processor.extract_dir)
            extracted.mkdir(parents=True)
            (extracted / "book.css").write_text(
                '''@import "https://attacker.example/payload.css";
                @font-face { font-family: "Book Serif";
                  src: url("Fonts/book.woff2") format("woff2"); }
                p.body { color: #234; text-align: justify;
                  background-image: url("Images/paper.png"); }
                a.track { color: navy;
                  background-image: url("https://attacker.example/pixel.png"); }
                a.sprite { color: teal;
                  background-image: image-set("https://attacker.example/2x.png" 2x); }''',
                encoding="utf-8",
            )

            processor.copy_resources()
            rendered = Path(
                processor.web_dir,
                "resources",
                "book.css",
            ).read_text(encoding="utf-8")

        self.assertIn('@font-face', rendered)
        self.assertIn('font-family: "Book Serif"', rendered)
        self.assertIn('url("Fonts/book.woff2")', rendered)
        self.assertIn('p.body', rendered)
        self.assertIn('text-align: justify', rendered)
        self.assertIn('url("Images/paper.png")', rendered)
        self.assertIn('a.track', rendered)
        self.assertIn('color: navy', rendered)
        self.assertIn('a.sprite', rendered)
        self.assertIn('color: teal', rendered)
        self.assertNotIn('@import', rendered)
        self.assertNotIn('attacker.example', rendered)

    def test_server_book_description_preserves_safe_metadata_markup(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor(
                "book.epub",
                directory,
                deployment_mode="server",
            )
            processor.book_title = "Styled Book"
            processor.description = (
                '<p class="summary">First <em>formatted</em> paragraph.</p>'
                '<ul><li>One</li><li>Two</li></ul>'
                '<a href="javascript:alert(1)" onclick="alert(2)">unsafe</a>'
                '<script>alert(3)</script>'
            )
            Path(processor.web_dir).mkdir(parents=True)
            processor.create_index_page()
            rendered = Path(processor.web_dir, "index.html").read_text(
                encoding="utf-8"
            )

        self.assertRegex(
            rendered,
            r'<p class=(?:"summary"|summary)>First <em>formatted</em> paragraph\.',
        )
        self.assertRegex(rendered, r'<ul><li>One(?:</li>)?<li>Two')
        self.assertIn('<a>unsafe</a>', rendered)
        self.assertNotIn('javascript:', rendered)
        self.assertNotIn('onclick', rendered)
        self.assertNotIn('<script>alert(3)</script>', rendered)

    def test_server_processor_sanitizes_copied_svg_resources(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor(
                "book.epub",
                directory,
                deployment_mode="server",
            )
            extracted = Path(processor.extract_dir)
            extracted.mkdir(parents=True)
            (extracted / "diagram.svg").write_text(
                '''<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)">
                <script>alert(2)</script>
                <foreignObject><iframe src="https://attacker.example"></iframe></foreignObject>
                <a href="javascript:alert(3)"><rect width="10" height="10" fill="red"/></a>
                <path d="M0 0L10 10" stroke="black"/>
                </svg>''',
                encoding="utf-8",
            )
            (extracted / "payload.htm").write_text(
                '<script id="resource-payload">fetch("/api/session")</script>',
                encoding="utf-8",
            )
            (extracted / "payload.svgz").write_bytes(b"compressed-active-svg")
            (extracted / "payload.js").write_text(
                'fetch("/api/session")',
                encoding="utf-8",
            )
            (extracted / "safe.css").write_text(
                "p { color: red; }",
                encoding="utf-8",
            )
            (extracted / "unsafe.css").write_text(
                '@import "https://attacker.example/payload.css";',
                encoding="utf-8",
            )
            (extracted / "cover.png").write_bytes(b"passive-image")
            (extracted / "cover.jpe").write_bytes(b"jpe-cover")
            (extracted / "cover.jfif").write_bytes(b"jfif-cover")

            body, _ = processor.process_html_content(
                '<body><a href="payload.htm">payload</a>'
                '<img src="payload.svgz"></body>',
                "chapter.xhtml",
            )

            processor.copy_resources()
            rendered = Path(
                processor.web_dir,
                "resources",
                "diagram.svg",
            ).read_text(encoding="utf-8")
            resources = Path(processor.web_dir, "resources")
            blocked_resources = {
                name: (resources / name).exists()
                for name in ("payload.htm", "payload.svgz", "payload.js")
            }
            safe_css = (resources / "safe.css").read_text(encoding="utf-8")
            unsafe_css = (resources / "unsafe.css").read_text(encoding="utf-8")
            cover_bytes = (resources / "cover.png").read_bytes()
            jpe_cover_bytes = (resources / "cover.jpe").read_bytes()
            jfif_cover_bytes = (resources / "cover.jfif").read_bytes()

        for payload in (
            "script",
            "foreignObject",
            "iframe",
            "onload",
            "javascript:",
            "attacker.example",
        ):
            self.assertNotIn(payload.lower(), rendered.lower())
        self.assertIn("path", rendered)
        self.assertIn("M0 0L10 10", rendered)
        self.assertNotIn("payload.htm", body)
        self.assertNotIn("payload.svgz", body)
        self.assertEqual(blocked_resources, {
            "payload.htm": False,
            "payload.svgz": False,
            "payload.js": False,
        })
        self.assertRegex(safe_css, r"^p\s*\{\s*color:\s*red;?\s*\}$")
        self.assertEqual(unsafe_css, "")
        self.assertEqual(cover_bytes, b"passive-image")
        self.assertEqual(jpe_cover_bytes, b"jpe-cover")
        self.assertEqual(jfif_cover_bytes, b"jfif-cover")
        self.assertTrue(server_book_public_path_allowed("resources/cover.jpe"))
        self.assertTrue(server_book_public_path_allowed("resources/cover.jfif"))

    def test_epub_images_receive_intrinsic_dimensions_when_the_source_has_none(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor('book.epub', directory)
            extracted = Path(processor.extract_dir)
            extracted.mkdir(parents=True)
            (extracted / 'cover.png').write_bytes(
                b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'
                b'\x00\x00\x02\x80\x00\x00\x01\xe0\x08\x06\x00\x00\x00'
            )

            rendered, _ = processor.process_html_content(
                '<body><img src="cover.png" alt="Cover"></body>', 'chapter.xhtml'
            )

        self.assertIn('src="resources/cover.png"', rendered)
        self.assertIn('width="640"', rendered)
        self.assertIn('height="480"', rendered)

    def test_ssg_processor_preserves_authored_content_but_makes_metadata_inert(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor("book.epub", directory, deployment_mode="ssg")
            processor.book_title = '<script id="ssg-title">title()</script>'
            processor.authors = ['<b id="ssg-author">Author</b>']
            processor.description = '<em id="ssg-description">Description</em>'
            processor.tags = ['<i id="ssg-tag">Tag</i>']
            processor.chapters = [{"title": '<u id="ssg-chapter">One</u>'}]
            Path(processor.web_dir).mkdir(parents=True)

            body, styles = processor.process_html_content(
                '''<html><head>
                <link rel="stylesheet" href="https://example.test/book.css">
                <style>p { color: red; background: url(image.png); }</style>
                </head><body><p style="color:red" onclick="run()">Text</p>
                <script id="ssg-body">body()</script></body></html>''',
                "chapter.xhtml",
            )
            chapter_html = processor.create_chapter_template(
                body,
                styles,
                0,
                processor.chapters[0]["title"],
            )
            processor.create_index_page()
            index_html = Path(processor.web_dir, "index.html").read_text(
                encoding="utf-8"
            )

            extracted = Path(processor.extract_dir)
            extracted.mkdir(parents=True)
            (extracted / "active.svg").write_text(
                '<svg onload="run()"><script>svg()</script></svg>',
                encoding="utf-8",
            )
            (extracted / "linked.htm").write_text(
                '<script>linked()</script>',
                encoding="utf-8",
            )
            processor.copy_resources()

            self.assertIn('onclick="run()"', chapter_html)
            self.assertIn('style="color:red"', chapter_html)
            self.assertIn('id="ssg-body"', chapter_html)
            self.assertIn("background: url(image.png)", chapter_html)
            self.assertIn("https://example.test/book.css", chapter_html)
            self.assertIn("title()", index_html)
            self.assertIn("Author", index_html)
            self.assertIn("Tag", index_html)
            self.assertIn("ssg-description", index_html)
            for active_metadata_marker in (
                "ssg-title",
                "ssg-author",
                "ssg-tag",
                "ssg-chapter",
            ):
                self.assertNotIn(active_metadata_marker, index_html + chapter_html)
            self.assertIn(
                'onload="run()"',
                Path(processor.web_dir, "resources", "active.svg").read_text(
                    encoding="utf-8"
                ),
            )
            self.assertTrue(
                Path(processor.web_dir, "resources", "linked.htm").exists()
            )

    def test_generated_book_pages_apply_base_path_without_runtime_url_repair(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor(
                "book.epub",
                directory,
                urls=SiteURLs("/reader/"),
            )
            processor.book_title = "A Book"
            Path(processor.web_dir).mkdir(parents=True)
            processor.create_index_page()
            book_html = Path(processor.web_dir, "index.html").read_text(encoding="utf-8")
            chapter_html = processor.create_chapter_template("<p>Text</p>", "", 0, "One")

        for html in (book_html, chapter_html):
            self.assertRegex(html, r"/reader/assets/immutable/")
            self.assertNotIn("function addBasePath", html)
        self.assertIn("window.initScriptBook()", book_html)
        self.assertIn("window.initScriptChapter()", chapter_html)

    def test_in_book_search_is_server_only_on_book_and_chapter_pages(self):
        def render(deployment_mode):
            with tempfile.TemporaryDirectory() as directory:
                processor = EPUBProcessor(
                    "book.epub",
                    directory,
                    deployment_mode=deployment_mode,
                )
                processor.book_title = "A Book"
                processor.chapters = [{"title": "One"}]
                Path(processor.web_dir).mkdir(parents=True)
                processor.create_index_page()
                book_html = Path(processor.web_dir, "index.html").read_text(
                    encoding="utf-8"
                )
                chapter_html = processor.create_chapter_template(
                    "<p>Text</p>", "", 0, "One"
                )
            return book_html, chapter_html

        server_book, server_chapter = render("server")
        ssg_book, ssg_chapter = render("ssg")

        self.assertIn("data-book-search", server_book)
        self.assertRegex(
            server_book, r"/assets/immutable/book-search\.[0-9a-f]{12}\.js"
        )
        self.assertIn('id="bookSearchForm"', server_book)
        self.assertIn('id="bookSearchModal"', server_book)
        self.assertLess(
            server_book.index('id="bookSearchToggle"'),
            server_book.index("data-book-review-toggle"),
            "Search opens from the action row before the review button",
        )
        self.assertIn("bookSearchDrawer", server_chapter)

        for html in (server_book, server_chapter):
            self.assertIn('id="bookSearchPageInput"', html)
            self.assertIn('id="bookSearchPageJump"', html)

        for html in (ssg_book, ssg_chapter):
            self.assertNotIn("data-book-search", html)
            self.assertNotIn("bookSearchDrawer", html)
            self.assertNotRegex(html, r"book-search\.[0-9a-f]{12}\.js")

    def test_server_reader_pages_gate_protected_startup_behind_cache_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor(
                "book.epub",
                directory,
                deployment_mode="server",
            )
            processor.book_title = "A Book"
            processor.chapters = [{"title": "One"}]
            Path(processor.web_dir).mkdir(parents=True)
            processor.create_index_page()
            book_html = Path(processor.web_dir, "index.html").read_text(
                encoding="utf-8"
            )
            chapter_html = processor.create_chapter_template(
                "<p>Text</p>",
                "",
                0,
                "One",
            )

        for html, client_name, init_name in (
            (book_html, "startBookClients", "initScriptBook"),
            (chapter_html, "startChapterClients", "initScriptChapter"),
        ):
            self.assertRegex(
                html,
                r'/assets/immutable/cache-boundary\.[0-9a-f]{12}\.js',
            )
            self.assertIn(
                f"window.EpubBrowserCacheBoundary.start({client_name})",
                html,
            )
            self.assertIn(f"function {client_name}()", html)
            self.assertIn(f"window.{init_name}()", html)
            self.assertLess(
                html.index("cache-boundary."),
                html.index("reading-progress."),
            )

        for html in (self._book_html(), self._chapter_html()):
            self.assertNotIn("EpubBrowserCacheBoundary.start", html)

    def test_server_reader_pages_load_auth_before_personal_data_clients(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor(
                "book.epub",
                directory,
                deployment_mode="server",
            )
            processor.book_title = "A Book"
            processor.chapters = [{"title": "One"}]
            Path(processor.web_dir).mkdir(parents=True)
            processor.create_index_page()
            book_html = Path(processor.web_dir, "index.html").read_text(
                encoding="utf-8"
            )
            chapter_html = processor.create_chapter_template(
                "<p>Text</p>",
                "",
                0,
                "One",
            )

        for html in (book_html, chapter_html):
            self.assertRegex(html, r'/assets/immutable/auth\.[0-9a-f]{12}\.js')
            self.assertLess(html.index('/immutable/auth.'), html.index('/immutable/reading-progress.'))
            self.assertNotIn('syncShelfBtn', html)

        for html in (self._book_html(), self._chapter_html()):
            self.assertNotRegex(html, r'/assets/immutable/auth\.[0-9a-f]{12}\.js')
            self.assertNotIn('EpubBrowserAuth.init', html)
            self.assertNotIn('syncShelfBtn', html)

    def test_dynamic_browser_urls_use_the_generated_base_path_runtime(self):
        scripts = {
            name: Path("epub_browser", "assets", name).read_text(encoding="utf-8")
            for name in (
                "cache-boundary.js",
                "library.js",
                "i18n/i18n-core.js",
                "bookshelf.js",
                "chapter.js",
                "annotation-hub.js",
            )
        }

        self.assertIn(
            "EpubBrowserURL.publicPath('/sw.js')",
            scripts["cache-boundary.js"],
        )
        self.assertIn("publicPath('/assets/manifest.'", scripts["i18n/i18n-core.js"])
        self.assertGreaterEqual(
            scripts["bookshelf.js"].count("EpubBrowserURL.publicPath('/book/"),
            1,
        )
        self.assertGreaterEqual(
            scripts["chapter.js"].count("EpubBrowserURL.publicPath('/book/"),
            3,
        )
        self.assertIn("publicPath('/book-metadata.json')", scripts["annotation-hub.js"])
        self.assertIn("publicPath('/book/'", scripts["annotation-hub.js"])
        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            self.assertLess(
                html.index("window.EpubBrowserBasePath"),
                html.index("window.EpubBrowserI18n.init()"),
            )

    def test_generated_footers_show_the_package_version_and_load_the_update_checker(self):
        package_version = subprocess.check_output(
            [sys.executable, "setup.py", "--version"],
            text=True,
        ).strip()

        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            footer = html[html.index('<footer'):html.index('</footer>')]
            self.assertRegex(
                footer,
                rf'data-current-version=(?:["\'])?{package_version}(?:["\' >])',
            )
            self.assertIn(f'v{package_version}', footer)
            self.assertRegex(
                html,
                r'/assets/immutable/version-check\.[0-9a-f]{12}\.js',
            )

    def test_ssg_footers_do_not_make_runtime_release_requests(self):
        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            footer = html[html.index('<footer'):html.index('</footer>')]
            self.assertNotIn('api.github.com', footer)
            self.assertRegex(footer, r'data-release-api(?:=(?:""|\'\'))?(?:[ >])')

        for html in (self._server_html(), self._server_book_html(), self._server_chapter_html()):
            footer = html[html.index('<footer'):html.index('</footer>')]
            self.assertRegex(footer, r'data-release-api=(?:"/api/version"|/api/version)')

    def test_shared_footer_link_uses_the_surrounding_text_color(self):
        css = Path("epub_browser/assets/theme.css").read_text(encoding="utf-8")
        link_rules = css[css.index(".eb-footer a {"):css.index("}", css.index(".eb-footer a {"))]

        self.assertIn("color: inherit;", link_rules)
        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            self.assertRegex(html, r'/assets/immutable/theme\.[0-9a-f]{12}\.css')

    def test_all_generated_pages_bootstrap_shared_i18n_before_ui_scripts(self):
        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            self.assertRegex(html, r'/assets/immutable/i18n/i18n-core\.[0-9a-f]{12}\.js')
            self.assertIn('window.EpubBrowserI18n.init()', html)
            self.assertIn('window.EpubBrowserI18n.registerDictionary("en"', html)
            self.assertLess(
                html.index('/assets/immutable/i18n/i18n-core.'),
                html.index('window.EpubBrowserI18n.init()'),
            )
            self.assertNotIn('/assets/manifest.json', html)
            self.assertRegex(
                html,
                r'<noscript><link\b(?=[^>]*\brel=(?:"manifest"|manifest))(?=[^>]*\bhref=(?:"/assets/manifest\.en\.json"|/assets/manifest\.en\.json))[^>]*>',
            )

    def test_chapter_separates_ui_and_epub_content_languages(self):
        html = self._chapter_html()

        self.assertIn('<html lang="en"', html)
        self.assertRegex(html, r'<article[^>]+id="eb-content"[^>]+lang="en"')
        self.assertRegex(html, r'<article[^>]+id="eb-content"[^>]+dir="auto"')

    def test_book_and_chapter_keep_epub_language_off_the_ui_shell(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor("book.epub", directory)
            processor.book_title = "A Book"
            processor.description = "Une description"
            processor.lang = "fr"
            processor.chapters = [{"title": "One"}]
            Path(processor.web_dir).mkdir(parents=True)
            processor.create_index_page()
            book_html = Path(processor.web_dir, "index.html").read_text(encoding="utf-8")
            chapter_html = processor.create_chapter_template("<p>Texte</p>", "", 0, "One")

        self.assertRegex(book_html, r'<html\s+lang=(?:"en"|en)(?:\s|>)')
        self.assertRegex(book_html, r'<div\b(?=[^>]*\bclass=(?:"book-info-desc"|book-info-desc))(?=[^>]*\blang=(?:"fr"|fr))(?=[^>]*\bdir=(?:"auto"|auto))[^>]*>')
        self.assertRegex(book_html, r'<h2\b(?=[^>]*\bclass=(?:"book-info-title"|book-info-title))(?=[^>]*\blang=(?:"fr"|fr))(?=[^>]*\bdir=(?:"auto"|auto))[^>]*>')
        self.assertIn('<html lang="en"', chapter_html)
        self.assertRegex(chapter_html, r'<article[^>]+id="eb-content"[^>]+lang="fr"')
        self.assertRegex(chapter_html, r'<article[^>]+id="eb-content"[^>]+dir="auto"')

    def test_book_card_reflows_on_narrow_screens_without_optional_content(self):
        styles = Path('epub_browser/assets/book.css').read_text(encoding='utf-8')

        self.assertRegex(
            styles,
            r'@media \(max-width: 480px\)\s*\{\s*\.book-info-card\s*\{[^}]*\}\s*'
            r'\.book-info-summary\s*\{\s*flex-direction: column;',
        )
        self.assertIn('        width: 100%;\n        min-width: 0;', styles)
        self.assertIn('        max-width: 100%;\n        white-space: normal;', styles)

    def test_book_page_localizes_shell_but_marks_metadata_as_content(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor('book.epub', directory)
            processor.book_title = 'A Book'
            processor.lang = 'fr'
            processor.description = '<p>Texte original</p>'
            Path(processor.web_dir).mkdir(parents=True)
            processor.create_index_page()
            html = Path(processor.web_dir, 'index.html').read_text(encoding='utf-8')

        self.assertRegex(html, r'data-i18n=(?:["\'])?book\.startReading')
        self.assertRegex(html, r'data-i18n=(?:["\'])?book\.tableOfContents')
        self.assertRegex(html, r'class=(?:["\'])?book-info-desc(?=[^>]*\blang=(?:["\'])?fr)')
        self.assertIn('A Book', html)
        self.assertIn('Texte original', html)

    def test_book_script_has_no_literal_user_notifications_or_confirmations(self):
        script = Path('epub_browser/assets/book.js').read_text(encoding='utf-8')

        self.assertNotRegex(script, r"showNotification\(\s*['\"]")
        self.assertNotRegex(script, r"confirm\(\s*['\"]")

    def test_chapter_script_routes_notifications_and_confirmations_through_i18n(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        self.assertNotRegex(script, r"showNotification\(\s*['\"]")
        self.assertNotRegex(script, r"confirm\(\s*['\"]")
        self.assertIn("'reader.loadingNextChapter'", script)
        self.assertIn('data-i18n="reader.chapterLoadFailed"', Path("epub_browser/reader_pages.py").read_text())
        self.assertIn("i18n.t('settings.saved'", script)
        self.assertNotIn('continuousChapterPresentation(', script)
        self.assertIn('i18n.t.bind(i18n)', script)
        self.assertIn("i18n.t('settings.continuousScrollTip'", script)

    def test_reader_chapter_navigation_swaps_only_the_reading_body(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        self.assertIn('function navigateReaderChapter(', script)
        start = script.index('function navigateReaderChapter(')
        end = script.index('\n    function handleKeyDown(', start)
        navigation = script[start:end]

        self.assertIn("link.search = '';", script)
        self.assertIn("requestBookContent(url, function(html)", navigation)
        self.assertIn("tempDiv.querySelector('#eb-content')", navigation)
        self.assertIn("chapterContent.getAttribute('data-chapter-index')", navigation)
        self.assertIn("chapterContent.getAttribute('data-book-hash')", navigation)
        self.assertIn('replaceReaderChapterContent(chapterContent, tempDiv, target);', navigation)
        self.assertIn('replaceContinuousChapterWindow(target, chapterContent, tempDiv);', navigation)
        self.assertIn('scrollToContinuousChapterTarget(target, loadedChapter);', navigation)
        self.assertIn('refreshPaginationChapter(target);', navigation)
        self.assertIn('updateReaderChapterHistory(target, options);', navigation)
        self.assertIn("window.addEventListener('popstate'", navigation)
        self.assertIn("navigateReaderChapter(window.location.href, { history: false });", navigation)
        self.assertIn('target.index === parseInt(chapter_index, 10)', navigation)
        self.assertIn('function replaceReaderChapterContent(chapterContent, source, target) {', script)
        self.assertIn('syncChapterScopedControls(target.index);', script)
        self.assertIn('wireReaderChapterNavigation();', script)
        self.assertIn('function syncChapterScopedControls(chapterIndex) {', script)
        self.assertRegex(
            script,
            r"document\.querySelectorAll\(\s*"
            r"'\[data-ai-learning-canvas\], \[data-ai-followup-drawer\]'\s*\)",
        )
        self.assertIn("setAttribute('data-chapter-index', chapterIndex);", script)

        keyboard = script[script.index('function handleKeyDown('):script.index('\n    prevPageBtn.addEventListener', script.index('function handleKeyDown('))]
        self.assertIn('navigateReaderChapter(prev, { history: true });', keyboard)
        self.assertIn('navigateReaderChapter(next, { history: true });', keyboard)

        toc_start = script.index("a.addEventListener('click', function(e) {")
        toc_end = script.index('li.appendChild(a);', toc_start)
        book_toc = script[toc_start:toc_end]
        self.assertIn('navigateReaderChapter(this.href, { history: true, link: this });', book_toc)
        self.assertIn('if (navigated) e.preventDefault();', book_toc)

    def test_ajax_reader_navigation_handles_continuous_and_pagination_modes(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        self.assertIn('function navigateReaderChapter(', script)
        self.assertIn('function replaceContinuousChapterWindow(', script)
        self.assertIn('function refreshPaginationChapter(', script)
        self.assertIn('abortContinuousChapterLoad();', script)
        self.assertIn('continuousChapterWindow = new EpubChapterWindow(target.index, 5);', script)
        self.assertIn('loadNextChapter();', script)
        self.assertIn('createPages(target);', script)
        self.assertIn('scrollToPaginationTarget(target);', script)

        toc_start = script.index("a.addEventListener('click', function(e) {")
        toc_end = script.index('li.appendChild(a);', toc_start)
        book_toc = script[toc_start:toc_end]
        self.assertIn('navigateReaderChapter(this.href, { history: true, link: this });', book_toc)
        self.assertIn('if (navigated) e.preventDefault();', book_toc)
        self.assertNotIn('window.scrollTo({top: targetTop, behavior:', book_toc)

    def test_pagination_mode_removes_reader_card_geometry_from_its_page_canvas(self):
        stylesheet = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')

        container_start = stylesheet.index('.pagination-mode .eb-content-container {')
        container_rule = stylesheet[container_start:stylesheet.index('}', container_start)]
        content_start = stylesheet.index('.pagination-mode #eb-content {')
        content_rule = stylesheet[content_start:stylesheet.index('}', content_start)]

        for declaration in (
            'margin: 0 !important;',
            'padding: 0;',
            'border: 0;',
            'border-radius: 0;',
            'background: var(--reader-page, var(--card-bg));',
            'box-sizing: border-box;',
        ):
            self.assertIn(declaration, container_rule)
        self.assertIn('box-shadow: none !important;', container_rule)

        for declaration in (
            'margin: 0 !important;',
            'padding-block: clamp(28px, 4vh, 48px) !important;',
            'padding-inline: 0 !important;',
            'border: 0;',
            'border-radius: 0;',
            'background: transparent;',
            'box-shadow: none;',
            'box-sizing: border-box;',
        ):
            self.assertIn(declaration, content_rule)

    def test_pagination_uses_the_css_canvas_height_and_measures_its_real_size(self):
        stylesheet = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        container_start = stylesheet.index('.pagination-mode .container {')
        container_rule = stylesheet[container_start:stylesheet.index('}', container_start)]
        content_container_start = stylesheet.index('.pagination-mode .eb-content-container {')
        content_container_rule = stylesheet[
            content_container_start:stylesheet.index('}', content_container_start)
        ]
        self.assertIn('height: 100vh;', container_rule)
        self.assertIn('height: 100dvh;', container_rule)
        self.assertIn('min-height: 0;', container_rule)
        self.assertIn('body.pagination-mode {', stylesheet)
        pagination_body_start = stylesheet.index('body.pagination-mode {')
        pagination_body_rule = stylesheet[
            pagination_body_start:stylesheet.index('}', pagination_body_start)
        ]
        self.assertIn('overflow: hidden;', pagination_body_rule)
        self.assertIn('flex: 1 1 0;', content_container_rule)
        self.assertIn('min-height: 0;', content_container_rule)

        self.assertRegex(
            stylesheet,
            r'@media \(max-width: 768px\)[\s\S]*?'
            r'\.pagination-mode \.container\s*\{[^}]*'
            r'padding-bottom:\s*calc\(60px \+ env\(safe-area-inset-bottom\)\);',
        )
        self.assertNotIn('.pagination-mode .navigation', stylesheet)
        self.assertIn('var nextHeight = contentContainer.clientHeight;', script)
        self.assertIn('paginationCanvasSizeChanged(nextWidth, nextHeight)', script)
        self.assertIn("window.addEventListener('resize', schedulePaginationCanvasSync", script)
        self.assertIn(
            'if (paginationCanvasWidthChanged(getPaginationCanvasWidth()))',
            script,
        )

    def test_mobile_pure_reading_reclaims_the_toolbar_space_before_repagination(self):
        stylesheet = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        self.assertIn(
            'body.pagination-mode.pure-reading-mode .container {',
            stylesheet,
        )
        self.assertIn(
            'body.pagination-mode.pure-reading-mode .mobile-controls {',
            stylesheet,
        )
        start = script.index('function applyPureModeState(syncPagination) {')
        end = script.index('\n    function savePureModeState()', start)
        pure_state = script[start:end]
        self.assertIn("document.body.classList.add('pure-reading-mode');", pure_state)
        self.assertIn("document.body.classList.remove('pure-reading-mode');", pure_state)
        self.assertIn('schedulePaginationCanvasSync();', pure_state)
        self.assertNotIn("mc.style.display", script)
        self.assertNotIn("eb.style.minHeight", script)

        create_pages_start = script.index('function createPages(')
        create_pages_end = script.index('\n    function scrollToPaginationTarget(', create_pages_start)
        create_pages = script[create_pages_start:create_pages_end]
        self.assertNotIn('var cols =', create_pages)
        self.assertNotIn('content.style.columnCount = cols;', create_pages)
        self.assertNotIn('window.innerHeight', create_pages)
        self.assertNotIn('contentContainer.style.height', create_pages)
        self.assertNotIn('content.style.height', create_pages)

        calculate_start = script.index('function calculateTotalPages(')
        calculate_end = script.index('\n    function showPage(', calculate_start)
        calculate_pages = script[calculate_start:calculate_end]
        self.assertIn('var w = getPaginationCanvasWidth();', calculate_pages)
        self.assertIn("content.style.columnCount = 'auto';", calculate_pages)
        self.assertLess(
            calculate_pages.index("content.style.columnCount = 'auto';"),
            calculate_pages.index('content.style.columnWidth = pageWidth + \'px\';'),
        )
        self.assertNotIn('contentContainer.style.width', calculate_pages)
        self.assertNotIn('contentContainer.style.flex', calculate_pages)

    def test_ajax_chapter_navigation_closes_reader_drawers_before_loading(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        navigation_start = script.index('function navigateReaderChapter(')
        navigation_end = script.index('\n    function wireReaderChapterNavigation()', navigation_start)
        navigation = script[navigation_start:navigation_end]

        self.assertIn('closeReaderDrawers(false);', navigation)
        self.assertLess(
            navigation.index('closeReaderDrawers(false);'),
            navigation.index('readerChapterXhr = requestBookContent('),
        )

    def test_pagination_boundary_chapter_navigation_uses_ajax(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        keyboard_start = script.index('function handleKeyDown(e) {')
        pagination_start = script.index('if (isPaginationMode) {', keyboard_start)
        pagination_end = script.index('\n        } else {', pagination_start)
        pagination_keyboard = script[pagination_start:pagination_end]
        self.assertIn('navigateReaderChapter(prev, { history: true });', pagination_keyboard)
        self.assertIn('navigateReaderChapter(next, { history: true });', pagination_keyboard)
        self.assertNotIn('location.href=prev', pagination_keyboard)
        self.assertNotIn('location.href=next', pagination_keyboard)

        prev_handler_start = script.index("prevPageBtn.addEventListener('click', function() {")
        prev_handler_end = script.index('\n    });', prev_handler_start)
        prev_handler = script[prev_handler_start:prev_handler_end]
        self.assertIn('navigateReaderChapter(prev, { history: true });', prev_handler)
        self.assertNotIn('location.href=prev', prev_handler)

        next_handler_start = script.index("nextPageBtn.addEventListener('click', function() {")
        next_handler_end = script.index('\n    });', next_handler_start)
        next_handler = script[next_handler_start:next_handler_end]
        self.assertIn('navigateReaderChapter(next, { history: true });', next_handler)
        self.assertNotIn('location.href=next', next_handler)

        nav_start = script.index('function updateNavButtons() {')
        nav_end = script.index('\n    }', nav_start)
        nav_buttons = script[nav_start:nav_end]
        self.assertIn(
            "currentPage === 0 && !readerChapterHref('.prev-chapter')",
            nav_buttons,
        )
        self.assertIn(
            "currentPage === totalPages - 1 && !readerChapterHref('.next-chapter')",
            nav_buttons,
        )

    def test_reader_tap_gesture_does_not_conflict_with_text_selection(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        start = script.index('function beginReaderTapGesture(e) {')
        end = script.index('\n    function initClickPageState()', start)
        gesture = script[start:end]

        self.assertIn("addEventListener('pointerdown', beginReaderTapGesture", script)
        self.assertIn("addEventListener('pointermove', moveReaderTapGesture", script)
        self.assertIn("addEventListener('pointerup', endReaderTapGesture", script)
        self.assertIn("addEventListener('pointercancel', cancelReaderTapGesture", script)
        self.assertIn('readerTapGesture.moved', gesture)
        self.assertIn('gesture.duration > 450', gesture)
        self.assertIn('selection && !selection.isCollapsed', gesture)
        self.assertIn('cancelPendingReaderTap();', gesture)
        self.assertIn("e.type === 'dblclick'", gesture)
        self.assertNotIn(
            "document.getElementById('eb-content').addEventListener('click'",
            script,
        )

    def test_pagination_click_paths_notify_the_active_reading_tracker(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        tracker = Path('epub_browser/assets/reading-sessions.js').read_text(encoding='utf-8')

        show_page_start = script.index('function showPage(idx, fromReaderNavigation) {')
        show_page_end = script.index('\n    function updateNavButtons()', show_page_start)
        show_page = script[show_page_start:show_page_end]
        signal_start = script.index('function announceReadingSessionPageTurn() {')
        signal_end = script.index('\n    function showPage(', signal_start)
        self.assertIn("new CustomEvent('epub:reader-page-turn')", script[signal_start:signal_end])
        self.assertIn('if (fromReaderNavigation && pageChanged) announceReadingSessionPageTurn();', show_page)
        self.assertIn("addListener(eventTarget, 'epub:reader-page-turn', recordInteraction);", tracker)

        prev_start = script.index("prevPageBtn.addEventListener('click', function() {")
        prev_end = script.index('\n    });', prev_start)
        next_start = script.index("nextPageBtn.addEventListener('click', function() {")
        next_end = script.index('\n    });', next_start)
        page_edge_start = script.index('function handleClickPage(e) {')
        page_edge_end = script.index('\n    function initClickPageState()', page_edge_start)
        self.assertIn('showPage(currentPage-1, true);', script[prev_start:prev_end])
        self.assertIn('showPage(currentPage+1, true);', script[next_start:next_end])
        page_edge = script[page_edge_start:page_edge_end]
        self.assertIn('prevPageBtn.click();', page_edge)
        self.assertIn('nextPageBtn.click();', page_edge)

    def test_pagination_chapter_toc_jumps_to_an_exact_page_boundary(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        toc_start = script.index('function generateToc() {')
        toc_end = script.index('\n    function updateTocHighlight(', toc_start)
        toc = script[toc_start:toc_end]
        self.assertIn('revealOutlineHeading(t);',toc)
        helper=script[script.index('function revealOutlineHeading('):toc_start]
        self.assertIn('showPage(outlinePageFor(heading),true)',helper)
        self.assertNotIn('scrollIntoView',helper)
        self.assertIn('content.scrollLeft)/pageWidth',script)

    def test_partial_chapter_swap_refreshes_ai_canvas_without_stale_results(self):
        chapter_script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        canvas_script = Path('epub_browser/assets/ai-canvas.js').read_text(encoding='utf-8')

        self.assertIn('function refreshPartialChapterCanvas(chapterIndex) {', chapter_script)
        self.assertIn('window.EpubBrowserAICanvas.refresh(chapterIndex);', chapter_script)
        self.assertIn('refreshPartialChapterCanvas(target.index);', chapter_script)

        self.assertIn('root.EpubBrowserAICanvas = {', canvas_script)
        self.assertIn('function refresh(chapterIndex) {', canvas_script)
        self.assertIn('refresh: refresh', canvas_script)
        self.assertIn('state.contextVersion += 1;', canvas_script)
        self.assertIn('closeEventSources();', canvas_script)
        self.assertIn('if (!isCurrentContext(context, contextVersion)) return null;', canvas_script)
        self.assertIn('if (!isCurrentContext(context, contextVersion)) return;', canvas_script)
        context_guard = canvas_script[
            canvas_script.index('function isCurrentContext('):canvas_script.index(
                '\n  function clearChapter(', canvas_script.index('function isCurrentContext(')
            )
        ]
        self.assertIn('var article = currentArticleFor(context);', context_guard)
        self.assertNotIn("document.querySelector('#eb-content')", context_guard)
        self.assertIn('data-ai-canvas-regenerate', canvas_script)
        self.assertIn('ai-chapter-guide-actions', canvas_script)
        self.assertIn('function confirmRegeneration(context)', canvas_script)
        self.assertIn("t('ai.regenerateScopeDescription'", canvas_script)
        self.assertIn('confirmRegeneration(context).then(function(confirmed)', canvas_script)
        self.assertRegex(
            canvas_script,
            r'function generate\(button, context, contextVersion, force\) \{\s*'
            r'if \(!isCurrentContext\(context, contextVersion\)\) return;',
        )
        self.assertEqual(
            canvas_script.count(
                'if (confirmed && isCurrentContext(context, contextVersion)) '
                'generate(button, context, contextVersion, false);'
            ),
            2,
        )
        self.assertIn('generate(regenerate, context, state.contextVersion, true);', canvas_script)

    def test_ai_reader_requests_are_opt_in_and_chapter_indicator_assets_are_present(self):
        """Opening a reader must not start AI work; indicators load only when needed."""
        canvas_script = Path('epub_browser/assets/ai-canvas.js').read_text(encoding='utf-8')
        hub_script = Path('epub_browser/assets/ai-reading-hub.js').read_text(encoding='utf-8')
        feature_loader = Path('epub_browser/assets/ai-feature-loader.js').read_text(encoding='utf-8')
        breadcrumb_stylesheet = Path('epub_browser/assets/breadcrumb.css').read_text(encoding='utf-8')

        init = canvas_script[canvas_script.index('function init() {'):canvas_script.index('\n  root.EpubBrowserAICanvas', canvas_script.index('function init() {'))]
        self.assertIn('if (requestedResultId()) load(state.button, initial, state.contextVersion)', init)
        self.assertIn("name === 'aiChat'", feature_loader)
        self.assertIn("'aiChatCss'", feature_loader)
        self.assertIn("function loadReadingIndicators()", feature_loader)
        self.assertIn("load('aiReadingHub').catch", feature_loader)
        self.assertIn('.ai-reading-chapter-badge', breadcrumb_stylesheet)
        self.assertIn("'ai-reading-chapter-label'", hub_script)
        self.assertIn('.ai-reading-chapter-label { display: none; }', breadcrumb_stylesheet)
        self.assertNotIn('.ai-reading-chapter-badge i { display: none; }', breadcrumb_stylesheet)

    def test_chapter_overview_waits_for_mermaid_rendering_and_layout(self):
        canvas_script = Path('epub_browser/assets/ai-canvas.js').read_text(encoding='utf-8')
        rich_text = Path('epub_browser/assets/ai-rich-text.js').read_text(encoding='utf-8')

        self.assertIn('map.aiMapRenderPromise = Promise.resolve(root.EpubBrowserAIRich.render', canvas_script)
        self.assertIn('function waitForLayout()', canvas_script)
        self.assertIn('return Promise.resolve(map && map.aiMapRenderPromise).then', canvas_script)
        self.assertIn('setMapTriggerLoading(mapTrigger, true)', canvas_script)
        self.assertIn('if (controls) controls.fit();', canvas_script)
        self.assertIn('return root.mermaid.render(id, text).then', rich_text)
        self.assertIn('return parent.aiRichRenderPromise || Promise.resolve();', rich_text)

    def test_chapter_ai_surfaces_render_feynman_teach_only_for_a_chapter_explanation(self):
        """A chapter explanation is a Server-only learning surface, never empty chrome."""
        canvas = Path('epub_browser/assets/ai-canvas.js').read_text(encoding='utf-8')
        drawer = Path('epub_browser/assets/ai-reading.js').read_text(encoding='utf-8')
        canvas_css = Path('epub_browser/assets/ai-canvas.css').read_text(encoding='utf-8')
        drawer_css = Path('epub_browser/assets/ai-reading.css').read_text(encoding='utf-8')

        self.assertIn('function appendTeach(article, result, chapterIndex)', canvas)
        self.assertIn('data-ai-chapter-teach', canvas)
        self.assertIn('teach.explanation', canvas)
        self.assertIn("t('ai.teachCheck')", canvas)
        self.assertNotIn('fas fa-graduation-cap', canvas)
        self.assertNotIn('fas fa-lightbulb', canvas)
        self.assertNotIn('fas fa-diagram-project', canvas)
        self.assertIn('fas fa-rotate-right', canvas)
        self.assertIn('content.teach', drawer)
        self.assertIn('ai-reading-teach', drawer)
        self.assertIn("t('ai.teachCheck')", drawer)
        self.assertIn('.ai-chapter-teach', canvas_css)
        self.assertIn('font-size: 16px', canvas_css)
        self.assertIn('.ai-reading-teach', drawer_css)

        teach_renderer = canvas[
            canvas.index('function appendTeach(article, result, chapterIndex)'):
            canvas.index('\n  function apply(', canvas.index('function appendTeach(article, result, chapterIndex)'))
        ]
        self.assertLess(
            teach_renderer.index('if (!teach.explanation) return;'),
            teach_renderer.index("el('section', 'ai-chapter-teach')"),
        )
        self.assertIn("setAttribute('data-ai-canvas-chapter', String(chapterIndex))", teach_renderer)
        self.assertNotIn('innerHTML', teach_renderer)
        self.assertIn('article.appendChild(section);', teach_renderer)
        self.assertNotIn('guide.nextSibling', teach_renderer)
        self.assertIn(".ai-chapter-teach,script,style,noscript", canvas)
        apply_renderer = canvas[canvas.index('  function apply(result, article, chapterIndex) {'):canvas.index('\n  function chapterContext(', canvas.index('  function apply(result, article, chapterIndex) {'))]
        self.assertLess(apply_renderer.index('paragraphNotes.forEach'), apply_renderer.index('appendTeach(article, result, chapterIndex);'))
        self.assertLess(apply_renderer.index('appendTeach(article, result, chapterIndex);'), apply_renderer.index('appendReflection(article, result, chapterIndex);'))

    def test_canvas_notes_delegate_markdown_to_the_safe_rich_text_renderer(self):
        canvas = Path('epub_browser/assets/ai-canvas.js').read_text(encoding='utf-8')
        rich_text = Path('epub_browser/assets/ai-rich-text.js').read_text(encoding='utf-8')

        self.assertIn(
            "root.EpubBrowserAIRich.renderMarkdown(parent, source, 'ai-canvas-rich-block')",
            canvas,
        )
        self.assertIn('function renderMarkdown(parent, source, className)', rich_text)
        self.assertIn('root.markdownit', rich_text)
        self.assertIn('html: false', rich_text)

    def test_ai_markdown_component_supports_commonmark_lists_rules_and_safe_html(self):
        fixture = r'''
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const context = {
  atob(value) { return Buffer.from(value, 'base64').toString('binary'); },
};
context.window = context;
context.document = {
  createElement(tagName) {
    return {
      tagName: tagName.toUpperCase(), className: '', children: [], dataset: {},
      classList: { add() {} },
      appendChild(child) { this.children.push(child); return child; },
      querySelectorAll() { return []; },
      set textContent(value) { this._textContent = String(value || ''); },
      get textContent() { return this._textContent || ''; },
    };
  },
};
vm.createContext(context);
vm.runInContext(fs.readFileSync('epub_browser/assets/vendor/markdown-it/markdown-it.min.js', 'utf8'), context);
vm.runInContext(fs.readFileSync('epub_browser/assets/ai-rich-text.js', 'utf8'), context);

const parent = context.document.createElement('div');
context.EpubBrowserAIRich.renderMarkdown(parent, [
  '---',
  '',
  '1. **First point**  ',
  '   Supporting paragraph.',
  '',
  '2. **Second point**  ',
  '   - nested detail',
  '',
  '3. **Third point**',
  '',
  '<script>alert(1)</script>',
  '[unsafe](javascript:alert(1))',
  '![tracking pixel](https://example.com/pixel.gif)',
].join('\n'));
const output = parent.innerHTML;

assert.match(output, /<hr>/);
assert.equal((output.match(/<ol>/g) || []).length, 1);
assert.equal((output.match(/<li>/g) || []).length, 4);
assert.match(output, /<ul>/);
assert.doesNotMatch(output, /<script>/);
assert.match(output, /&lt;script&gt;/);
assert.doesNotMatch(output, /href="javascript:/);
assert.doesNotMatch(output, /<img/);
assert.doesNotMatch(output, /pixel\.gif/);
assert.match(output, /tracking pixel/);
'''
        completed = subprocess.run(
            ['node', '-e', fixture],
            cwd=Path.cwd(),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_feynman_renderers_preserve_empty_and_populated_paragraph_semantics(self):
        fixture = r'''
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function element(tagName) {
  const node = {
    tagName: tagName.toUpperCase(), attributes: {}, children: [], childNodes: [],
    className: '', style: {}, parentNode: null,
    appendChild(child) { child.parentNode = this; this.children.push(child); this.childNodes.push(child); return child; },
    insertBefore(child, reference) { const index = reference ? this.children.indexOf(reference) : -1; child.parentNode = this; if (index < 0) return this.appendChild(child); this.children.splice(index, 0, child); this.childNodes.splice(index, 0, child); return child; },
    setAttribute(name, value) { this.attributes[name] = String(value); },
    getAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attributes, name) ? this.attributes[name] : null; },
    addEventListener() {},
    querySelector(selector) { return findAll(this, selector)[0] || null; },
    querySelectorAll(selector) { return findAll(this, selector); },
  };
  Object.defineProperty(node, 'textContent', { get() { return node._textContent || ''; }, set(value) { node._textContent = String(value || ''); node.children = []; node.childNodes = []; } });
  return node;
}

function matches(node, selector) {
  if (!node || typeof node.getAttribute !== 'function') return false;
  if (selector.charAt(0) === '.') return node.className.split(/\s+/).includes(selector.slice(1));
  if (selector === '[data-ai-chapter-teach]') return node.getAttribute('data-ai-chapter-teach') !== null;
  const guide = selector.match(/^\[data-ai-chapter-guide\]\[data-ai-canvas-chapter="(.*)"\]$/);
  return guide && node.getAttribute('data-ai-chapter-guide') !== null && node.getAttribute('data-ai-canvas-chapter') === guide[1];
}

function findAll(node, selector) {
  const found = [];
  (node.children || []).forEach(child => {
    if (matches(child, selector)) found.push(child);
    found.push(...findAll(child, selector));
  });
  return found;
}

const document = { body: element('body'), readyState: 'loading', documentElement: { dataset: {} }, createElement: element, createTextNode: text => ({ textContent: text }), addEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; } };
const window = { EpubBrowserMode: 'server', document, EpubBrowserAuth: { fetch() { return Promise.resolve({ ok: true, json() { return Promise.resolve({ followups: [] }); } }); } } };
const context = { window, document, console, Promise, setTimeout, clearTimeout };
let canvas = fs.readFileSync('epub_browser/assets/ai-canvas.js', 'utf8');
canvas = canvas.replace('  function apply(result, article, chapterIndex) {', '  root.__testAppendTeach = appendTeach;\n  function apply(result, article, chapterIndex) {');
vm.runInNewContext(canvas, context);
let drawer = fs.readFileSync('epub_browser/assets/ai-reading.js', 'utf8');
drawer = drawer.replace('  function addEvidenceHighlightControl(parent, evidence, resultId) {', "  root.__testAddResult = function(body, result) { panel = { querySelector: function(selector) { return selector === '.ai-reading-body' ? body : null; } }; requestContext = { scope: 'book' }; addResult(result); };\n\n  function addEvidenceHighlightControl(parent, evidence, resultId) {");
vm.runInNewContext(drawer, context);

assert.equal(typeof window.__testAppendTeach, 'function');
assert.equal(typeof window.__testAddResult, 'function');
const result = { id: 'empty-teach', content: { teach: { explanation: '', analogy: 'Unused analogy', check_question: 'Unused check' }, quick: { title: '', summary: '', key_points: [] }, chapter_summary: {}, structure: { overview: '', nodes: [] }, deep: {}, evidence: [] } };
const canvasArticle = element('article');
window.__testAppendTeach(canvasArticle, result, 0);
assert.equal(canvasArticle.querySelector('[data-ai-chapter-teach]'), null);
const drawerBody = element('div');
window.__testAddResult(drawerBody, result);
assert.equal(drawerBody.querySelector('.ai-reading-teach'), null);

const populated = { id: 'populated-teach', content: {
  teach: {
    explanation: 'First plain paragraph.\n\nSecond plain paragraph.\n\nThird plain paragraph.\n\nFourth plain paragraph.\n\nFifth must be capped.',
    analogy: 'Everyday analogy.',
    check_question: 'Can you teach it back?'
  },
  quick: { title: 'Guide', summary: 'Summary', key_points: [] },
  chapter_summary: {}, structure: { overview: '', nodes: [] }, deep: {}, evidence: []
} };
const populatedArticle = element('article');
window.__testAppendTeach(populatedArticle, populated, 2);
const canvasTeach = populatedArticle.querySelector('[data-ai-chapter-teach]');
assert.ok(canvasTeach);
assert.deepEqual(
  canvasTeach.children.map(child => child.tagName),
  ['HEADER', 'P', 'P', 'P', 'P', 'DIV', 'DIV']
);
assert.deepEqual(
  canvasTeach.querySelectorAll('.ai-chapter-teach-explanation').map(child => child.textContent),
  ['First plain paragraph.', 'Second plain paragraph.', 'Third plain paragraph.', 'Fourth plain paragraph.']
);
assert.equal(canvasTeach.children[5].children[1].textContent, 'Everyday analogy.');
assert.equal(canvasTeach.children[6].children[1].textContent, 'Can you teach it back?');

const stale = element('aside');
drawerBody.appendChild(stale);
window.__testAddResult(drawerBody, populated);
assert.equal(drawerBody.children.includes(stale), false);
const drawerTeach = drawerBody.querySelector('.ai-reading-teach');
assert.deepEqual(
  drawerTeach.children.map(child => child.tagName),
  ['H4', 'P', 'P', 'P', 'P', 'H5', 'P', 'H5', 'P']
);
assert.deepEqual(
  drawerTeach.querySelectorAll('.ai-reading-teach-explanation').map(child => child.textContent),
  ['First plain paragraph.', 'Second plain paragraph.', 'Third plain paragraph.', 'Fourth plain paragraph.']
);
assert.equal(drawerTeach.children[6].textContent, 'Everyday analogy.');
assert.equal(drawerTeach.children[8].textContent, 'Can you teach it back?');

const explanationOnly = { id: 'explanation-only', content: {
  teach: { explanation: 'Only paragraph.', analogy: '', check_question: '' },
  quick: { title: '', summary: '', key_points: [] },
  chapter_summary: {}, structure: { overview: '', nodes: [] }, deep: {}, evidence: []
} };
window.__testAddResult(drawerBody, explanationOnly);
assert.equal(drawerBody.children.includes(drawerTeach), false);
assert.deepEqual(
  drawerBody.querySelector('.ai-reading-teach').children.map(child => child.tagName),
  ['H4', 'P']
);
'''
        result = subprocess.run(
            ['node', '-e', fixture],
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_annotation_menu_includes_a_text_only_copy_action(self):
        script = Path("epub_browser/assets/annotation.js").read_text(encoding="utf-8")

        self.assertIn('annotation-btn-copy', script)
        self.assertIn('copyText(source.text)', script)

    def test_new_annotation_actions_keep_highlight_immediate_and_note_familiar(self):
        script = Path("epub_browser/assets/annotation.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/annotation.css").read_text(encoding="utf-8")

        self.assertIn("self.createAnnotationFromSource(source, Settings.defaultColor, '');", script)
        self.assertNotIn('showColorPicker', script)
        self.assertIn("dialog.className = 'annotation-dialog annotation-note-dialog';", script)
        self.assertNotIn("CONFIG.getColors().slice", script)
        self.assertEqual(script.count('createExpandableColorPicker('), 3)
        self.assertIn("footer.className = 'annotation-dialog-footer';", script)
        shared_surface = css[css.index('.annotation-note-dialog,'):css.index('/* Compact annotation dialog */')]
        self.assertIn('.annotation-detail-dialog {', shared_surface)
        self.assertIn('width: min(420px, calc(100vw - 24px));', shared_surface)
        self.assertIn('.annotation-note-dialog .annotation-dialog-header,', shared_surface)
        self.assertIn('.annotation-note-dialog .annotation-dialog-body,', shared_surface)
        self.assertIn('.annotation-note-dialog .annotation-dialog-footer,', shared_surface)
        mobile_styles = css[css.index('@media (max-width: 768px)'):]
        self.assertIn('.annotation-note-dialog .annotation-dialog-footer,', mobile_styles)
        self.assertIn('flex-direction: row;', mobile_styles)
        self.assertIn('.annotation-note-dialog .annotation-btn,', mobile_styles)

    def test_reader_overlays_close_outside_and_dictionary_picker_stays_compact(self):
        annotation = Path("epub_browser/assets/annotation.js").read_text(encoding="utf-8")
        dictionary = Path("epub_browser/assets/dictionary.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/dictionary.css").read_text(encoding="utf-8")

        self.assertIn('bindDialogOutsideClick: function(dialog, dismiss)', annotation)
        self.assertIn('this.bindDialogOutsideClick(dialog, function() { self.cancelPendingDraft(); });', annotation)
        self.assertIn('self.bindDialogOutsideClick(dialog, function() { self.closeDialog(); });', annotation)
        self.assertIn("dialog.className = 'annotation-dialog annotation-detail-dialog';", annotation)
        self.assertIn('getAnnotationAnchorRect: function(annotation)', annotation)
        self.assertIn('self.positionFloatingDialog(dialog, dialog._epubAnchor);', annotation)
        self.assertIn('function closeWhenClickedOutside(dialog)', dictionary)
        self.assertIn('closeWhenClickedOutside(dialog);', dictionary)
        self.assertIn('if (choices.length > 1)', dictionary)
        self.assertIn("label.setAttribute('data-i18n', 'dictionary.choose');", dictionary)
        self.assertIn("var preferredDictionaryStorageKey = 'epub-browser.dictionary-preference';", dictionary)
        self.assertIn('function dictionaryChoiceId(choices, defaultDictionaryId)', dictionary)
        self.assertIn('dictionaryChoiceId(choices, data.default_dictionary_id)', dictionary)
        self.assertIn('savePreferredDictionary(select.value);', dictionary)
        self.assertIn("var isPackagedHtml = format === 'mdict' || format === 'stardict:h';", dictionary)
        self.assertIn("definition.sandbox = allowScripts && (isPackagedHtml || isStarDictParts)", dictionary)
        self.assertIn("'allow-same-origin allow-scripts' : 'allow-same-origin';", dictionary)
        self.assertIn("default-src \\'none\\'; base-uri ' + origin + '; connect-src \\'none\\';", dictionary)
        self.assertIn("var scriptSource = allowScripts && (isPackagedHtml || isStarDictParts) ? origin + \" 'unsafe-inline'\" : \"'none'\";", dictionary)
        self.assertIn("script-src ' + scriptSource + '; style-src ' + origin + ' \\'unsafe-inline\\';", dictionary)
        self.assertIn("font-src ' + origin + ' data:", dictionary)
        self.assertIn('function resolveDictionaryPackageResources(source, entry, bookId, assetBasePath)', dictionary)
        self.assertIn('function dictionaryAssetBaseUrl(bookId, dictionaryId, assetBasePath)', dictionary)
        self.assertIn('function dictionaryAssetUrl(bookId, dictionaryId, assetBasePath, reference)', dictionary)
        self.assertIn("function renderStarDictParts(source, entry, bookId, assetBasePath)", dictionary)
        self.assertIn("format === 'stardict:parts'", dictionary)
        self.assertIn("/^stardict:[ml]+$/.test(format)", dictionary)
        self.assertNotIn('appendInlineMarkdown', dictionary)
        self.assertIn('display: inline-flex', css)
        self.assertIn('max-width: 220px', css)

    def test_annotation_storage_exposes_reading_independent_read_apis(self):
        script = Path("epub_browser/assets/annotation.js").read_text(encoding="utf-8")

        self.assertIn('var AnnotationStorage = {', script)
        self.assertIn('init: function() {', script)
        self.assertIn('getAll: function() {', script)
        self.assertIn('getByBook: function(bookHash) {', script)
        self.assertIn('getStorageType: function() {', script)
        self.assertIn('isBackendAvailable: function() {', script)
        self.assertIn('global.AnnotationStorage = AnnotationStorage;', script)

    def test_chapter_can_focus_an_annotation_requested_by_query_parameter(self):
        script = Path("epub_browser/assets/chapter.js").read_text(encoding="utf-8")
        annotation_script = Path("epub_browser/assets/annotation.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/annotation.css").read_text(encoding="utf-8")

        self.assertIn("requestedAnnotationId()", script)
        self.assertIn("focusAnnotation(annotationId, focusOptions)", script)
        self.assertIn("waitForContentReady: true", script)
        self.assertIn("chapterIndex: parseInt(chapter_index, 10)", script)
        self.assertIn("focusAnnotation: function(id, options)", annotation_script)
        self.assertIn("annotation-focus-active", css)

    def test_reader_annotation_edits_are_silent_when_successful(self):
        script = Path("epub_browser/assets/annotation.js").read_text(encoding="utf-8")

        self.assertNotIn("Utils.showNotification('Annotation added', 'success')", script)
        self.assertNotIn("Utils.showNotification('Annotation updated', 'success')", script)
        self.assertNotIn("Utils.showNotification('Annotation deleted', 'info')", script)
        self.assertIn("Utils.showNotification(tr('addFailed', { error: err.message }), 'error')", script)
        self.assertIn("Utils.showNotification(tr('updateFailed', { error: err.message }), 'error')", script)
        self.assertIn("Utils.showNotification(tr('deleteFailed', { error: err.message }), 'error')", script)

    def test_annotation_editor_routes_user_copy_through_i18n(self):
        script = Path('epub_browser/assets/annotation.js').read_text(encoding='utf-8')

        self.assertNotRegex(script, r"Utils\.showNotification\(\s*['\"]")
        self.assertNotRegex(script, r"confirm\(\s*['\"]")
        self.assertIn("i18n.t('annotations.noteOptional'", script)
        self.assertIn("i18n.t('annotations.storageLocationChanged'", script)
        self.assertIn("tr('defaultColorTip')", script)
        self.assertIn("tr('colorReorderTip')", script)
        color_css = Path('epub_browser/assets/annotation.css').read_text(encoding='utf-8')
        self.assertIn('content: attr(data-tooltip);', color_css)

    def test_reader_does_not_append_an_emoji_to_noted_highlights(self):
        script = Path("epub_browser/assets/annotation.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/annotation.css").read_text(encoding="utf-8")

        self.assertNotIn('has-note', script)
        self.assertNotIn("content: '📝'", css)

    def test_remove_from_shelf_uses_theme_safe_destructive_colors(self):
        css = Path("epub_browser/assets/book.css").read_text(encoding="utf-8")

        rules = css[css.index('#toggleShelfBtn.in-shelf {'):css.index('}', css.index('#toggleShelfBtn.in-shelf {'))]
        hover_rules = css[css.index('#toggleShelfBtn.in-shelf:hover {'):css.index('}', css.index('#toggleShelfBtn.in-shelf:hover {'))]
        self.assertIn('background: #c0392b;', rules)
        self.assertIn('color: #fff;', rules)
        self.assertIn('background: #a93226;', hover_rules)

    def test_cloud_annotations_retry_restoration_without_applying_a_stale_chapter_response(self):
        script = Path("epub_browser/assets/annotation.js").read_text(encoding="utf-8")

        self.assertIn('renderVersion: 0,', script)
        self.assertIn('var renderVersion = ++this.renderVersion;', script)
        self.assertIn('if (renderVersion !== self.renderVersion) return;', script)
        self.assertIn('return false;', script)
        self.assertIn('self.renderAll(true);', script)
        self.assertIn("Utils.showNotification(tr('restoreFailed'), 'error')", script)

    def test_continuous_reader_loads_chapter_relative_annotation_positioning(self):
        html = self._chapter_html()
        chapter_script = Path("epub_browser/assets/chapter.js").read_text(encoding="utf-8")
        annotation_script = Path("epub_browser/assets/annotation.js").read_text(encoding="utf-8")

        positioning = re.search(r'/assets/immutable/annotation-position\.[0-9a-f]{12}\.js', html)
        annotations = re.search(r'/assets/immutable/annotation\.[0-9a-f]{12}\.js', html)
        self.assertIsNotNone(positioning)
        self.assertIsNotNone(annotations)
        self.assertLess(positioning.start(), annotations.start())
        self.assertIn('getChapterIndexFromSource: function(source)', annotation_script)
        self.assertIn('StorageManager.getByBook(currentBookHash)', annotation_script)
        self.assertIn('refreshContinuousAnnotations();', chapter_script)

    def test_library_does_not_offer_a_manual_cache_update_button(self):
        script = Path("epub_browser/assets/library.js").read_text(encoding="utf-8")

        self.assertNotIn('update-cache-btn', script)
        self.assertNotIn('Updating cache...', script)

    def test_book_page_offers_a_progress_aware_continue_reading_action(self):
        html = self._book_html()
        server_html = self._server_book_html()
        script = Path("epub_browser/assets/book.js").read_text(encoding="utf-8")
        styles = Path("epub_browser/assets/book.css").read_text(encoding="utf-8")

        self.assertRegex(html, r'id=(?:["\'])?continueReadingBtn')
        self.assertRegex(html, r'id=(?:["\'])?continueReadingBtnText')
        self.assertRegex(html, r'id=(?:["\'])?continueReadingMenuToggle')
        self.assertRegex(html, r'id=(?:["\'])?clearReadingProgressMenu')
        self.assertRegex(html, r'id=(?:["\'])?clearReadingProgressBtn')
        self.assertRegex(html, r'data-i18n-aria-label=(?:["\'])?book\.clearReadingProgress')
        self.assertRegex(html, r'data-i18n=(?:["\'])?book\.clear')
        self.assertIn("updateContinueReadingButton(book_hash);", script)
        self.assertIn("setClearReadingProgressAvailability(!!resumeChapter);", script)
        self.assertIn("clearButton.hidden = !available;", script)
        self.assertIn("clearMenuToggle.setAttribute('aria-expanded'", script)
        self.assertIn("window.EpubDialog.confirm({", script)
        self.assertIn("message: bookT('book.clearReadingProgressConfirm')", script)
        self.assertIn("'DELETE',", script)
        self.assertIn("true,\n                true", script)
        self.assertIn("if (!result || result.error)", script)
        self.assertIn("book.clearReadingProgressFailed", script)
        clear_handler = script.index("window.EpubDialog.confirm({")
        server_request = script.index("window.EpubReadingProgress.request(", clear_handler)
        self.assertIn("if (!window.EpubReadingProgress.isServerMode())", script)
        self.assertLess(
            server_request,
            script.index("clearLocalProgress();", server_request),
        )
        self.assertNotIn("matchMedia", script)
        self.assertIn(".continue-reading-control.has-reading-progress:hover #continueReadingBtn", styles)
        self.assertIn("transform: none;", styles)
        self.assertIn(".continue-reading-control.has-reading-progress:focus-within", styles)
        self.assertIn(".continue-reading-menu-toggle[aria-expanded=\"true\"] i", styles)
        self.assertRegex(
            styles,
            r"\.continue-reading-menu\s*\{[^}]*width:\s*100%;[^}]*min-width:\s*0;",
        )
        self.assertIn("@media (prefers-reduced-motion: reduce)", styles)
        self.assertIn("overflow: visible;", styles)
        self.assertIn("document.getElementById(readKey)", script)
        self.assertIn("chapterLinks[i].id.split('#')[0] === readKey", script)
        self.assertIn("bookT('book.continueReading')", script)
        self.assertIn("bookT('book.startReading')", script)
        self.assertNotIn('data-book-reading-time', html)
        self.assertIn('data-book-reading-time', server_html)
        self.assertIn('data-book-reading-time-label', server_html)
        self.assertLess(server_html.index('class="book-info-cover"'), server_html.index('data-book-reading-time'))
        self.assertIn("'/api/reading-sessions/' + encodeURIComponent(book_hash) + '/summary'", script)
        self.assertIn("bookT('book.readingTime'", script)
        self.assertIn("renderBookReadingTime(readingTime.dataset.activeSeconds)", script)
        self.assertIn('.book-reading-time', styles)
        self.assertIn('.book-info-cover-wrap', styles)
        self.assertIn('font-variant-numeric: tabular-nums;', styles)

    def test_book_toc_marks_server_synced_reading_progress_with_the_reader_identity(self):
        script = Path("epub_browser/assets/book.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/book.css").read_text(encoding="utf-8")

        self.assertIn("markReadingChapter(readKey, getProgressIdentity())", script)
        self.assertIn("if (window.EpubBrowserMode !== 'server') return '';", script)
        self.assertIn("return window.EpubReadingProgress.getUsername();", script)
        self.assertNotIn("return 'shared';", script)
        self.assertIn("markReadingChapter(currentChapter);", script)
        self.assertIn("if (username) {", script)
        self.assertIn("chapter-sync-tag", script)
        self.assertIn("chapter-title-with-sync", script)
        self.assertIn("bookT('book.cloudSyncUserAria'", script)
        self.assertIn("syncIcon.className = 'fas fa-cloud'", script)
        self.assertIn("syncLabel.textContent = bookT('bookshelf.sync')", script)
        self.assertIn(".chapter-sync-tag", css)
        self.assertIn(".chapter-sync-label", css)
        self.assertIn(".chapter-title-with-sync", css)
        self.assertIn(".chapter-page", css)
        self.assertIn("flex: 0 0 auto;", css)
        self.assertIn("margin-left: auto;", css)
        self.assertIn("padding-left: 16px;", css)
        self.assertIn("padding-left: 10px;", css)
        self.assertRegex(
            css,
            r"(?s)@media \(max-width: 480px\)\s*\{.*?\.chapter-sync-label\s*\{[^}]*display:\s*none;",
        )

    def test_reader_includes_chapter_sync_and_progress_bar_controls(self):
        book_html = self._book_html()
        chapter_html = self._chapter_html()
        css = Path("epub_browser/assets/chapter.css").read_text(encoding="utf-8")

        self.assertRegex(book_html, r'/assets/immutable/reading-progress\.[0-9a-f]{12}\.js')
        self.assertRegex(chapter_html, r'/assets/immutable/reading-progress\.[0-9a-f]{12}\.js')
        self.assertIn('id="showReadingProgressBarToggle"', chapter_html)
        self.assertIn('.reading-progress-container.is-progress-bar-hidden', css)

    def test_book_and_chapter_return_to_the_library_without_redirect_or_unused_fragment(self):
        for html in (self._book_html(), self._chapter_html()):
            self.assertNotIn('/index.html#', html)
            self.assertNotIn('/#AwU__ARVZEOf9_LKuztYxQ', html)
            self.assertRegex(html, r'href=(?:["\'])?/(?:["\' >])')

    def test_pages_link_one_shared_application_navigation_stylesheet(self):
        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            self.assertRegex(html, r'/assets/immutable/breadcrumb\.[0-9a-f]{12}\.css')
            self.assertIn('app-nav', html)
        css = Path("epub_browser/assets/breadcrumb.css").read_text(encoding="utf-8")
        self.assertIn("width: min(calc(100% - 40px), 1180px)", css)
        self.assertIn("min-height: 68px", css)
        self.assertIn(".app-nav-brand", css)
        self.assertIn(".app-nav-links", css)
        self.assertIn(".app-nav-actions", css)
        self.assertIn(".app-nav-theme", css)
        self.assertIn("backdrop-filter: blur(18px)", css)
        header_rule = css[
            css.index(".app-header {"):
            css.index("}", css.index(".app-header {"))
        ]
        self.assertIn("position: relative", header_rule)
        self.assertNotIn("position: sticky", header_rule)

    def test_mobile_application_navigation_uses_the_shared_reader_breakpoint(self):
        css = Path("epub_browser/assets/breadcrumb.css").read_text(encoding="utf-8")
        book_html = self._book_html()
        chapter_html = self._chapter_html()

        self.assertIn(".app-nav-brand span", css)
        self.assertIn("@media (max-width: 768px)", css)
        self.assertIn(".app-nav-links", css)
        self.assertIn("flex-wrap: wrap;", css)
        self.assertIn("min-width: 0;", css)
        self.assertIn("overflow-x: auto;", css)
        for html in (book_html, chapter_html):
            self.assertIn('app-nav-links', html)
            self.assertNotIn('app-context-path', html)
            self.assertIn('app-nav-theme', html)

    def test_small_reader_uses_bottom_controls_without_the_desktop_side_toolbar(self):
        shared_css = Path("epub_browser/assets/breadcrumb.css").read_text(
            encoding="utf-8"
        )
        chapter_css = Path("epub_browser/assets/chapter.css").read_text(
            encoding="utf-8"
        )

        self.assertIn("@media (max-width: 768px)", shared_css)
        shared_mobile = shared_css.split("@media (max-width: 768px)", 1)[1]
        shared_mobile = shared_mobile.split("@media (max-width: 430px)", 1)[0]
        chapter_mobile = chapter_css.split("@media (max-width: 768px)", 1)[-1]
        chapter_mobile = chapter_mobile.split("@media (max-width: 480px)", 1)[0]

        self.assertRegex(
            shared_mobile,
            r"\.reader-toolbar\.top-controls,\s*\.reading-controls\s*\{\s*display:\s*none;",
        )
        self.assertRegex(
            shared_mobile,
            r"\.app-nav-link\s*\{[^}]*min-height:\s*44px;",
        )
        self.assertRegex(
            chapter_mobile,
            r"\.mobile-controls\s*\{\s*display:\s*flex;",
        )
        self.assertRegex(
            chapter_mobile,
            r"\.mobile-controls\s+\.control-btn[^}]*min-height:\s*44px;",
        )
        self.assertIn(".mobile-controls .control-btn span {\n    display: none;", chapter_css)
        self.assertNotIn(".mobile-controls .control-btn::after", chapter_mobile)
        self.assertRegex(
            chapter_mobile,
            r"\.mobile-controls\s*\{[^}]*overflow-x:\s*auto;",
        )
        self.assertIn("env(safe-area-inset-bottom)", chapter_mobile)
        self.assertRegex(
            chapter_mobile,
            r"\.mobile-controls\s+#mobileTopBtn,\s*\.mobile-controls\s+#mobileBookHomeShortcut\s*\{\s*display:\s*none;",
        )
        self.assertRegex(
            chapter_mobile,
            r"\.mobile-controls\s+#mobileTopBtn\.is-visible,\s*\.mobile-controls\s+#mobileBookHomeShortcut\.is-visible\s*\{\s*display:\s*flex;",
        )

        chapter_script = Path("epub_browser/assets/chapter.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("mobileTopBtn.classList.toggle('is-visible', mobileState.visible)", chapter_script)
        self.assertIn("mobileTopBtn.disabled = mobileState.topDisabled", chapter_script)
        self.assertIn(
            "mobileBookHomeShortcut.classList.toggle('is-visible', mobileState.visible)",
            chapter_script,
        )

        chapter_html = self._chapter_html()
        self.assertNotIn('id="mobileAIReadingBtn"', chapter_html)
        self.assertNotIn('id="mobileAIChatBtn"', chapter_html)
        self.assertNotIn('data-ai-learning-canvas', chapter_html)
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor("book.epub", directory, deployment_mode="server")
            processor.book_title = "A Book"
            processor.chapters = [{"title": "One"}]
            server_chapter_html = processor.create_chapter_template("<p>Text</p>", "", 0, "One")
        self.assertIn('id="mobileAIReadingBtn"', server_chapter_html)
        mobile_ai_start = server_chapter_html.index('id="mobileAIReadingBtn"')
        mobile_ai_end = server_chapter_html.index('</button>', mobile_ai_start)
        mobile_ai_button = server_chapter_html[mobile_ai_start:mobile_ai_end]
        self.assertIn('data-ai-learning-canvas', mobile_ai_button)
        self.assertIn('aria-pressed="false"', mobile_ai_button)
        self.assertNotIn('data-ai-reading-hub', mobile_ai_button)
        self.assertIn('id="mobileAIChatBtn"', server_chapter_html)
        mobile_chat_start = server_chapter_html.index('id="mobileAIChatBtn"')
        mobile_chat_end = server_chapter_html.index('</button>', mobile_chat_start)
        mobile_chat_button = server_chapter_html[mobile_chat_start:mobile_chat_end]
        self.assertIn('data-ai-followup-drawer', mobile_chat_button)
        self.assertIn('data-i18n-aria-label="ai.askChapter"', mobile_chat_button)
        self.assertNotIn('id="mobileThemeBtn"', chapter_html)

    def test_theme_picker_stays_anchored_to_the_top_right_action_on_mobile(self):
        script = Path("epub_browser/assets/theme.js").read_text(encoding="utf-8")

        self.assertIn("var rect = toggleBtn.getBoundingClientRect();", script)
        self.assertIn("menu.style.left = 'auto';", script)
        self.assertNotIn("mobileThemeBtn", script)
        self.assertNotIn("menu.style.bottom = '80px';", script)

    def test_reader_chrome_uses_one_default_font_stack(self):
        for path in ("library.css", "book.css", "chapter.css"):
            css = Path("epub_browser/assets", path).read_text(encoding="utf-8")
            self.assertIn("font-family: var(--font-family, system-ui, -apple-system, sans-serif)", css)
        for path in ("library.js", "book.js"):
            script = Path("epub_browser/assets", path).read_text(encoding="utf-8")
            self.assertIn('fontFamily === "ebook-default"', script)
            self.assertIn("document.body.style.fontFamily = '';", script)

    def test_default_reader_assets_use_immutable_content_addressed_urls(self):
        library_html = self._library_html()
        book_html = self._book_html()
        self.assertRegex(library_html, r'/assets/immutable/library\.[0-9a-f]{12}\.css')
        self.assertRegex(library_html, r'/assets/immutable/library\.[0-9a-f]{12}\.js')
        self.assertRegex(book_html, r'/assets/immutable/book\.[0-9a-f]{12}\.css')
        self.assertRegex(book_html, r'/assets/immutable/book\.[0-9a-f]{12}\.js')
        self.assertNotIn('?v=', library_html + book_html)

    def test_reader_uses_versioned_vendor_paths(self):
        html = self._chapter_html()

        self.assertRegex(
            html,
            r"/assets/immutable/vendor/fontawesome/.+\.[0-9a-f]{12}\.css",
        )
        self.assertRegex(
            html,
            r"/assets/immutable/vendor/glightbox/.+\.[0-9a-f]{12}\.js",
        )
        self.assertRegex(
            html,
            r"/assets/immutable/lightbox-adapter\.[0-9a-f]{12}\.js",
        )
        self.assertNotIn("vendor/fancybox/", html)

    def test_pagination_mode_does_not_access_the_removed_custom_css_panel(self):
        script = Path("epub_browser/assets/chapter.js").read_text(encoding="utf-8")

        self.assertNotIn('document.querySelector(".custom-css-panel").style', script)

    def test_pagination_hides_desktop_and_mobile_ai_controls(self):
        html = self._server_chapter_html()
        css = Path("epub_browser/assets/chapter.css").read_text(encoding="utf-8")

        self.assertIn('data-ai-learning-canvas', html)
        self.assertIn('data-ai-followup-drawer', html)
        self.assertIn('id="mobileAIReadingBtn"', html)
        self.assertIn('id="mobileAIChatBtn"', html)
        self.assertIn(
            'body.pagination-mode [data-ai-learning-canvas]',
            css,
        )
        self.assertIn(
            'body.pagination-mode [data-ai-followup-drawer]',
            css,
        )

    def test_pagination_disables_only_incompatible_reading_settings(self):
        html = self._chapter_html()
        script = Path("epub_browser/assets/chapter.js").read_text(encoding="utf-8")

        self.assertIn(
            'desktopChapterSidebarToggle.disabled = isPaginationMode;',
            script,
        )
        self.assertIn(
            'autoHideDesktopChapterSidebarToggle.disabled = '
            'isPaginationMode || !showDesktopChapterSidebar;',
            script,
        )
        self.assertIn(
            'navigationBehaviorSettings.disabled = isPaginationMode;',
            script,
        )
        css = Path("epub_browser/assets/chapter.css").read_text(encoding="utf-8")
        self.assertIn('body.pagination-mode .pagination-incompatible-setting', css)
        self.assertIn('body.pagination-mode .desktop-setting-only', css)
        self.assertNotIn(
            'autoHideDesktopToolbarToggle.disabled = isPaginationMode;',
            script,
        )
        self.assertIn('id="clickPageToggle"', html)
        self.assertIn('clickPageToggle.disabled = !isPaginationMode;', script)

    def test_desktop_pagination_navigation_lives_in_the_reader_toolbar(self):
        html = self._chapter_html()
        toolbar_start = html.index('reader-toolbar top-controls chapter-tools')
        toolbar_end = html.index('<div class="eb-content-container"', toolbar_start)
        pagination_toolbar = html[toolbar_start:toolbar_end]
        self.assertIn('id="paginationInfo"', pagination_toolbar)
        control_ids = (
            'readerPreviousChapter',
            'prevPage',
            'reloadPages',
            'nextPage',
            'readerNextChapter',
        )
        positions = [pagination_toolbar.index(f'id="{control_id}"') for control_id in control_ids]
        self.assertEqual(positions, sorted(positions))
        self.assertIn('id="pageJumpToggle"', pagination_toolbar)
        self.assertIn('aria-controls="paginationPageJumpPopover"', pagination_toolbar)
        self.assertIn('aria-expanded="false"', pagination_toolbar)
        self.assertIn('id="paginationPageJumpPopover"', pagination_toolbar)
        self.assertIn('role="dialog"', pagination_toolbar)
        self.assertIn('aria-hidden="true"', pagination_toolbar)
        self.assertIn('id="pageJumpInput"', pagination_toolbar)
        self.assertIn('id="goToPage"', pagination_toolbar)
        self.assertNotIn('id="exitPaginationMode"', html)
        self.assertNotIn('id="togglePureMode"', html)
        self.assertNotIn('data-id="navigation"', html)
        self.assertNotIn('id="navigationHomeBtn"', html)

    def test_desktop_page_jump_uses_an_anchored_accessible_popover(self):
        css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        self.assertIn('.pagination-page-jump-popover {', css)
        self.assertIn('right: calc(100% + 12px);', css)
        self.assertIn('.pagination-page-jump-popover.is-open {', css)
        self.assertIn('function openPageJumpPopover()', script)
        self.assertIn('function closePageJumpPopover(restoreFocus)', script)
        self.assertIn("if (e.key === 'Escape'", script)
        self.assertIn('pageJumpInput.focus();', script)
        self.assertIn("pageJumpToggle.setAttribute('aria-expanded', 'true');", script)

    def test_pagination_page_status_never_enters_the_toolbar_layout(self):
        html = self._chapter_html()
        css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        toolbar_start = html.index('id="paginationInfo"')
        toolbar_end = html.index('</div>', toolbar_start)
        toolbar = html[toolbar_start:toolbar_end]

        self.assertEqual(toolbar.count('class="pagination-page-status"'), 2)
        start = css.index('.pagination-page-status {')
        rule = css[start:css.index('}', start)]
        self.assertIn('position: absolute !important;', rule)
        self.assertIn('width: 1px !important;', rule)
        self.assertIn('height: 1px !important;', rule)
        self.assertIn('overflow: hidden !important;', rule)
        self.assertIn('clip: rect(0, 0, 0, 0) !important;', rule)

    def test_reader_card_has_matching_top_and_bottom_spacing(self):
        css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        start = css.index('.eb-content-container {')
        rule = css[start:css.index('}', start)]

        self.assertIn('margin-top: 18px;', rule)
        self.assertIn('margin-bottom: 18px;', rule)

    def test_pagination_defaults_click_to_turn_on_without_overriding_a_saved_choice(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        start = script.index('function initClickPageState()')
        end = script.index('\n    function saveClickPageState()', start)
        init_state = script[start:end]

        self.assertIn("savedClickPageState = localStorage.getItem('clickPageEnabled');", init_state)
        self.assertIn('if (savedClickPageState === null && isPaginationMode)', init_state)
        self.assertIn("isClickPageEnabled = savedClickPageState === 'true';", init_state)
        self.assertIn('saveClickPageState();', init_state)

    def test_click_to_turn_setting_explains_its_three_tap_zones(self):
        html = self._chapter_html()

        start = html.index('id="clickPageToggle"')
        setting = html[start:html.index('</div>', start)]
        self.assertIn('class="settings-info-tip"', setting)
        self.assertIn('data-settings-tip', setting)
        self.assertIn('data-i18n-data-tip="settings.clickPageHelp"', setting)
        self.assertIn('data-i18n-aria-label="settings.clickPageHelp"', setting)

    def test_mobile_pagination_exposes_an_accessible_page_jump_action(self):
        html = self._chapter_html()
        css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        mobile_start = html.index('<div class="mobile-controls"')
        mobile_end = html.index('<!-- 书架弹窗 -->', mobile_start)
        mobile_controls = html[mobile_start:mobile_end]
        self.assertIn('id="mobilePageJumpBtn"', mobile_controls)
        self.assertIn('data-i18n-aria-label="reader.jump"', mobile_controls)
        self.assertIn('body:not(.pagination-mode) #mobilePageJumpBtn', css)
        self.assertIn("window.EpubDialog.prompt({", script)
        self.assertIn("inputType: 'number'", script)

    def test_mobile_pagination_centers_home_between_page_navigation(self):
        html = self._chapter_html()
        mobile_start = html.index('<div class="mobile-controls"')
        mobile_end = html.index('<!-- 书架弹窗 -->', mobile_start)
        mobile_controls = html[mobile_start:mobile_end]

        ordered_controls = (
            'id="mobileBookHomeBtn"',
            'data-i18n-aria-label="reader.previous"',
            '<i class="fas fa-home">',
            'data-i18n-aria-label="reader.next"',
            'id="mobilePageJumpBtn"',
            'id="mobileSettingsBtn"',
        )
        positions = [mobile_controls.index(control) for control in ordered_controls]
        self.assertEqual(positions, sorted(positions))
        # The home button must stay centered between the prev/next actions.
        home = positions[3]
        self.assertTrue(positions[2] < home < positions[4])

    def test_chapter_script_uses_an_immutable_content_addressed_url(self):
        self.assertRegex(self._chapter_html(), r'/assets/immutable/chapter\.[0-9a-f]{12}\.js')

    def test_initial_font_size_update_uses_content_loading_only(self):
        script = Path("epub_browser/assets/chapter.js").read_text(encoding="utf-8")

        self.assertIn('showLoading();\n        requestAnimationFrame(function()', script)
        self.assertIn('updateFontSize(s);', script)
        self.assertNotIn('applyFontSizeWithLoading', script)

    def test_epub_font_slider_overrides_publisher_body_size(self):
        chrome = next((path for path in (
            os.environ.get("EPUB_BROWSER_CHROMIUM"),
            shutil.which("google-chrome"),
            shutil.which("chromium"),
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ) if path and Path(path).is_file()), None)
        if not chrome:
            self.skipTest("Chromium is required to check computed font sizes")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            processor = EPUBProcessor("book.epub", directory)
            processor.chapters = [{"title": "One"}]
            extracted = Path(processor.extract_dir)
            extracted.mkdir()
            (extracted / "publisher.css").write_text(
                "body { font-size: 1em !important; text-align: justify; }"
                "h2 { font-size: 1.5em; } p strong { font-size: 18px; }",
                encoding="utf-8",
            )
            processor.copy_resources()
            chapter_path = "book/demo/chapter_0.html"
            (root / chapter_path).parent.mkdir(parents=True)
            shutil.move(Path(processor.web_dir) / "resources", (root / chapter_path).parent)
            chapter = processor.create_chapter_template(
                '<h2>Heading</h2><p id="sample"><strong>Text</strong></p>',
                '<link class="eb" rel="stylesheet" href="resources/publisher.css">',
                0, "One",
            )
            probe = """
            <script>
            window.addEventListener('error', event => {
                const detail = event.error ? event.error.stack : event.target.src;
                if (detail) document.documentElement.dataset.readerError =
                    (document.documentElement.dataset.readerError || '') + detail + ' | ';
            }, true);
            window.addEventListener('load', () => setTimeout(function () {
                const slider = document.querySelector('#fontSizeSlider');
                const paragraph = document.querySelector('#sample');
                const heading = document.querySelector('#eb-content h2');
                const sizes = [getComputedStyle(paragraph).fontSize];
                for (const level of [slider.min, slider.max]) {
                    slider.value = level;
                    slider.dispatchEvent(new Event('input'));
                    sizes.push(getComputedStyle(paragraph).fontSize);
                }
                const result = [slider.max, ...sizes, getComputedStyle(heading).fontSize,
                    getComputedStyle(paragraph.firstElementChild).fontSize,
                    getComputedStyle(paragraph).textAlign, localStorage.getItem('font_size')];
                document.body.dataset.fontResult = result.join('|');
            }, 800));
            </script>
            """
            (root / chapter_path).write_text(
                chapter.replace("</body>", probe + "</body>"), encoding="utf-8"
            )

            class QuietHandler(SimpleHTTPRequestHandler):
                def log_message(self, *args):
                    pass

            class ReaderTestServer(ThreadingHTTPServer):
                # Chromium opens parallel connections for the reader's assets.
                request_queue_size = 32

            with ReaderTestServer(("127.0.0.1", 0), partial(QuietHandler, directory=root)) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    result = subprocess.run([
                        chrome, "--headless", "--no-sandbox", "--disable-gpu",
                        f"--user-data-dir={root / 'chrome'}", "--virtual-time-budget=2500",
                        "--dump-dom", f"http://127.0.0.1:{server.server_port}/{chapter_path}",
                    ], capture_output=True, text=True, check=True, timeout=60)
                finally:
                    server.shutdown()
                    thread.join()
        match = re.search(r'data-font-result="([^"]+)"', result.stdout)
        self.assertIsNotNone(match, "The browser did not complete the font slider probe")
        browser_error = re.search(r'data-reader-error="([^"]+)"', result.stdout)
        self.assertEqual(
            match.group(1), "12|20.8px|14.4px|64px|96px|72px|justify|12",
            browser_error.group(1) if browser_error else None,
        )

    def test_content_loading_uses_the_active_theme_surface(self):
        css = Path("epub_browser/assets/loading.css").read_text(encoding="utf-8")

        self.assertIn('color-mix(in srgb, var(--card-bg) 72%, transparent)', css)
        self.assertNotIn('rgba(15, 23, 42, 0.32)', css)

    def test_content_loading_is_scoped_to_the_reading_content_container(self):
        css = Path("epub_browser/assets/chapter.css").read_text(encoding="utf-8")

        container_rules = css[css.index('.eb-content-container {'):css.index('}', css.index('.eb-content-container {'))]
        self.assertIn('position: relative;', container_rules)
        self.assertRegex(self._chapter_html(), r'/assets/immutable/chapter\.[0-9a-f]{12}\.css')

    def test_pagination_uses_a_chapter_top_bar_not_a_breadcrumb_container(self):
        html = self._chapter_html()

        self.assertIn('class="chapter-top-bar app-header"', html)
        self.assertNotIn('class="breadcrumb-container"', html)

    def test_chapter_application_header_keeps_the_shared_navigation_geometry(self):
        css = Path("epub_browser/assets/chapter.css").read_text(encoding="utf-8")

        self.assertIn(".container {", css)
        self.assertNotIn(".container, .chapter-top-bar", css)
        self.assertNotRegex(
            css,
            r"\.chapter-top-bar\s*\{[^}]*(?:width|max-width|margin|padding-top)\s*:",
        )

    def test_book_toc_offers_a_direct_book_home_link(self):
        html = self._chapter_html()
        css = Path("epub_browser/assets/chapter.css").read_text(encoding="utf-8")

        self.assertRegex(html, r'<a\b[^>]*\bclass="reader-book-details"[^>]*\bhref="index\.html"')
        self.assertIn('data-i18n-aria-label="reader.openBookHome"', html)
        from lxml import html as parser
        page=parser.fromstring(html)
        link=page.xpath('//a[@class="reader-book-details"]')[0]
        self.assertEqual(link.getparent().get('class'),'reader-navigation-footer')
        self.assertFalse(link.xpath('ancestor::*[contains(@class,"toc-header-actions")]'))
        self.assertIn('id="bookHomeClose"', html)
        self.assertIn('.toc-header-actions', css)
        self.assertIn('min-width: 44px;', css)

    def test_book_toc_can_locate_the_current_chapter(self):
        html = self._chapter_html()
        script = Path("epub_browser/assets/chapter.js").read_text(encoding="utf-8")

        self.assertIn('id="bookHomeLocateCurrent"', html)
        self.assertIn('data-i18n-aria-label="reader.locateCurrentChapter"', html)
        self.assertLess(html.index('id="bookHomeLocateCurrent"'), html.index('class="reader-book-details"'))
        self.assertIn('setBookTocActiveChapter(visibleChapterIndex, true, true)', script)

    def test_image_notes_reuse_annotations_without_a_region_selector(self):
        script = Path("epub_browser/assets/annotation.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/annotation.css").read_text(encoding="utf-8")

        self.assertIn('startMeta: { image: source.imageMeta }', script)
        self.assertIn('endMeta: { image: source.imageMeta }', script)
        self.assertIn('image-annotation-button', script)
        self.assertIn('imageForAnnotationId: function(id)', script)
        self.assertIn('HighlightInteraction.imageForAnnotationId(id)', script)
        self.assertIn('image-annotation-anchor', css)
        self.assertIn('.annotation-image-noted.annotation-focus-active', css)
        self.assertNotIn('selection rectangle', script.lower())

    def test_ai_vocabulary_marks_accept_short_words_and_idioms(self):
        script = Path("epub_browser/assets/ai-canvas.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/ai-canvas.css").read_text(encoding="utf-8")

        self.assertIn("annotation.kind === 'vocabulary' ? 1 : 8", script)
        self.assertIn('data-ai-canvas-kind="vocabulary"', css)

    def test_chapter_footer_uses_a_divider_instead_of_a_header_surface(self):
        css = Path("epub_browser/assets/chapter.css").read_text(encoding="utf-8")
        footer_rules = css[css.index(".eb-footer {"):css.index("}", css.index(".eb-footer {"))]

        self.assertIn("border-top: 1px solid var(--footer-border);", footer_rules)
        self.assertNotIn("background: var(--header-bg);", footer_rules)

    def test_reader_font_override_preserves_font_awesome_glyphs(self):
        css = Path("epub_browser/assets/chapter.css").read_text(encoding="utf-8")
        icon_override_start = css.index(
            "[data-eb-styles]:not(.ebook-font-default) :is(.fas, .far, .fab, .fa-solid"
        )
        icon_override = css[icon_override_start:css.index("}", icon_override_start) + 1]

        self.assertIn("Font Awesome 7 Free", icon_override)
        self.assertIn("font-weight: var(--fa-style, 900) !important;", icon_override)

    def test_chapter_content_has_desktop_breathing_room_below_the_app_header(self):
        css = Path("epub_browser/assets/chapter.css").read_text(encoding="utf-8")
        content_rules = css[css.index(".eb-content-container {"):css.index("}", css.index(".eb-content-container {"))]

        self.assertIn("margin-top: 18px;", content_rules)
        self.assertIn(".breadcrumb, .custom-css-panel, .eb-content-container", css)

    def test_book_and_chapter_do_not_repeat_location_breadcrumbs(self):
        for html in (self._book_html(), self._chapter_html()):
            self.assertNotIn('app-context-path', html)
            self.assertNotRegex(html, r'data-i18n-aria-label=(?:["\'])?(?:book|reader)\.breadcrumb')

    def test_generated_pages_do_not_include_fullscreen_loading_overlay(self):
        for html in (self._library_html(), self._chapter_html()):
            self.assertNotIn('id="loadingOverlay"', html)
        self.assertIn('id="contentLoading"', self._chapter_html())

    def test_chapter_initial_layout_reflow_stays_behind_the_content_mask(self):
        html = self._chapter_html()
        loading_css = Path("epub_browser/assets/loading.css").read_text(
            encoding="utf-8"
        )

        self.assertRegex(
            html,
            r'class="content-loading is-visible"[^>]+id="contentLoading"',
        )
        self.assertIn('backdrop-filter: blur(12px)', loading_css)

    def _library_html(self):
        with tempfile.TemporaryDirectory() as directory:
            library = EPUBLibrary(directory)
            library.create_library_home()
            return Path(directory, "index.html").read_text(encoding="utf-8")

    def _server_html(self):
        with tempfile.TemporaryDirectory() as directory:
            assets = AssetPublisher(
                Path('epub_browser/assets'),
                directory,
            ).publish()
            return render_library_shell(
                (), assets, SiteURLs(), deployment_mode="server",
            )

    def _chapter_html(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor("book.epub", directory)
            processor.book_title = "A Book"
            processor.chapters = [{"title": "One"}]
            return processor.create_chapter_template("<p>Text</p>", "", 0, "One")

    def _server_chapter_html(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor("book.epub", directory, deployment_mode="server")
            processor.book_title = "A Book"
            processor.chapters = [{"title": "One"}]
            return processor.create_chapter_template("<p>Text</p>", "", 0, "One")

    def _book_html(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor("book.epub", directory)
            processor.book_title = "A Book"
            Path(processor.web_dir).mkdir(parents=True)
            processor.create_index_page()
            return Path(processor.web_dir, "index.html").read_text(encoding="utf-8")

    def _server_book_html(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor("book.epub", directory, deployment_mode="server")
            processor.book_title = "A Book"
            Path(processor.web_dir).mkdir(parents=True)
            processor.create_index_page()
            return Path(processor.web_dir, "index.html").read_text(encoding="utf-8")

    @staticmethod
    def _write_minimal_epub(path, chapter_body="<h1>One</h1><p>Text</p>"):
        container = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""
        package = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="book-id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="book-id">urn:test:stable</dc:identifier>
    <dc:title>Stable Book</dc:title>
    <dc:creator>Test Author</dc:creator>
    <dc:language>en</dc:language>
  </metadata>
  <manifest>
    <item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine>
    <itemref idref="chapter"/>
  </spine>
</package>
"""
        chapter = f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>One</title></head>
<body>{chapter_body}</body></html>
"""
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("mimetype", "application/epub+zip")
            archive.writestr("META-INF/container.xml", container)
            archive.writestr("OEBPS/content.opf", package)
            archive.writestr("OEBPS/chapter.xhtml", chapter)

    def test_library_separates_primary_navigation_from_page_summary(self):
        html = self._library_html()

        self.assertRegex(html, r'<nav\b(?=[^>]*\bclass=["\'][^"\']*\bapp-nav-primary\b)(?=[^>]*\bdata-i18n-aria-label=(?:["\'])?library\.navigation(?:["\'])?)[^>]*>')
        self.assertRegex(html, r'<a\b(?=[^>]*\bclass=(?:["\'])?app-nav-brand)(?=[^>]*\baria-label=(?:["\'])?EPUB Browser(?:["\'])?)[^>]*>')
        self.assertRegex(html, r'<h1\b[^>]*\bdata-i18n=(?:["\'])?library\.title(?:["\'])?[^>]*>')
        breadcrumb = html[html.index('<nav'):html.index('</nav>')]
        self.assertRegex(breadcrumb, r'/assets/immutable/logo-mark-color\.[0-9a-f]{12}\.png')
        self.assertRegex(breadcrumb, r'app-nav-brand-mark[^>]*\bwidth=(?:"|\')?32(?:"|\')?')
        self.assertIn('app-nav-brand-mark', breadcrumb)
        self.assertIn('app-nav-links', breadcrumb)
        self.assertIn('app-nav-theme', breadcrumb)
        self.assertIn('id="bookshelfBtn"', breadcrumb)
        self.assertIn('id="annotationsBtn"', breadcrumb)
        self.assertIn('data-app-nav-links', breadcrumb)
        self.assertIn('data-book-cache-manage', breadcrumb)
        self.assertRegex(breadcrumb, r'<details[^>]*class="app-nav-more" hidden>')
        self.assertNotIn('data-book-cache-manage', html[html.index('</nav>'):])
        self.assertNotIn('id=libraryBookCount', breadcrumb)
        self.assertNotIn('id=libraryTagCount', breadcrumb)
        self.assertIn('class="library-overview"', html)
        self.assertIn('class="library-summary"', html)
        self.assertNotRegex(breadcrumb, r'\bid=(?:["\'])?loginCard(?:["\'])?')
        self.assertNotIn('library-info', html)

    def test_ssg_pages_share_the_locale_navigation_control(self):
        for surface, page in (
            ('library', self._library_html()),
            ('book', self._book_html()),
            ('chapter', self._chapter_html()),
        ):
            with self.subTest(surface=surface):
                self.assertEqual(
                    len(re.findall(r'\bid=(?:["\'])?localeSelect(?:["\' >])', page)),
                    1,
                )
                navigation = next(
                    nav
                    for nav in re.findall(r'<nav\b[^>]*>.*?</nav>', page, re.S)
                    if 'app-nav-actions' in nav
                )
                self.assertRegex(
                    navigation,
                    r'\bid=(?:["\'])?localeToggle(?:["\' >])',
                )
                self.assertRegex(
                    navigation,
                    r'\baria-haspopup=(?:["\'])?menu(?:["\' >])',
                )
                self.assertRegex(
                    navigation,
                    r'\baria-expanded=(?:["\'])?false(?:["\' >])',
                )
                for locale in ('en', 'zh-CN', 'zh-TW', 'ko', 'ja'):
                    self.assertRegex(
                        navigation,
                        rf'\bvalue=(?:["\'])?{locale}(?:["\' >])',
                    )
                self.assertRegex(
                    page,
                    r'/assets/immutable/locale-nav\.[0-9a-f]{12}\.js',
                )

    def test_locale_action_is_a_compact_icon_control(self):
        library = self._library_html()
        nav = re.search(
            r'<nav\b[^>]*\bclass=(?:["\'])?app-nav[^>]*>.*?</nav>',
            library,
            re.S,
        ).group(0)
        toggle = re.search(
            r'<button\b(?=[^>]*\bid=(?:["\'])?localeToggle(?:["\' >]))[^>]*>(.*?)</button>',
            nav,
            re.S,
        ).group(1)

        self.assertRegex(toggle, r'\bclass=(?:["\'])?fas fa-globe(?:["\'])?')
        self.assertRegex(
            toggle,
            r'<span\b(?=[^>]*\bid=(?:["\'])?localeCurrentLabel(?:["\' >]))'
            r'(?=[^>]*\bclass=(?:["\'])?sr-only(?:["\' >]))[^>]*>',
        )
        self.assertNotIn('app-nav-menu-chevron', toggle)

        css = Path('epub_browser/assets/breadcrumb.css').read_text(encoding='utf-8')
        locale_rules = css[
            css.index('.app-nav .app-nav-locale-toggle {'):
            css.index('}', css.index('.app-nav .app-nav-locale-toggle {'))
        ]
        self.assertIn('width: 44px;', locale_rules)
        self.assertIn('height: 44px;', locale_rules)
        self.assertIn('padding: 0;', locale_rules)
        self.assertNotIn('.app-nav-locale-toggle > .fa-globe', css)

    def test_desktop_floating_controls_only_keep_scroll_to_top(self):
        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            floating = re.search(r'class=(?:["\'])?reading-controls(?:["\' >])', html)
            self.assertIsNotNone(floating)
            self.assertGreater(html.index('scrollToTopBtn'), floating.start())
            self.assertLess(html.index('bookshelfBtn'), floating.start())

        chapter = self._chapter_html()
        chapter_floating = re.search(r'class=(?:["\'])?reading-controls(?:["\' >])', chapter)
        self.assertLess(chapter.index('settingsControlBtn'), chapter_floating.start())

        self.assertIn('reader-toolbar top-controls chapter-tools', chapter)
        toolbar = chapter[chapter.index('reader-toolbar top-controls chapter-tools'):]
        toolbar = toolbar[:toolbar.index('</div>')]
        for control_id in ('bookHomeToggle', 'settingsControlBtn'):
            self.assertIn(control_id, toolbar)
        self.assertNotIn('togglePagination', toolbar)

        css = Path('epub_browser/assets/breadcrumb.css').read_text(encoding='utf-8')
        self.assertIn('.reader-toolbar.top-controls {', css)
        self.assertIn('position: fixed;', css)
        self.assertIn('transform: translateY(-50%);', css)
        self.assertIn('body.reader-drawer-open .reader-toolbar.top-controls', css)
        self.assertIn('#scrollToTopBtn.is-visible', css)

    def test_hidden_scroll_to_top_does_not_leave_a_floating_surface(self):
        """The single scroll action owns its visual surface, not its wrapper."""
        css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        desktop_controls = css.split('@media (min-width: 769px)', 1)[1].split('}', 1)[0]

        self.assertIn('.top-controls {', desktop_controls)
        self.assertNotIn('.reading-controls', desktop_controls)

    def test_primary_navigation_is_stable_and_consistent_across_reader_pages(self):
        pages = (self._library_html(), self._book_html(), self._chapter_html())
        for html in pages:
            match = re.search(r'<nav\b[^>]*\bclass=(?:["\'])?app-nav[^>]*>.*?</nav>', html, re.S)
            self.assertIsNotNone(match)
            nav = match.group(0)
            self.assertRegex(nav, r'\bid=(?:["\'])?bookshelfBtn(?:["\' >])')
            shelf = re.search(r'<button\b[^>]*\bid=(?:["\'])?bookshelfBtn(?:["\' >])[^>]*>', nav)
            self.assertIsNotNone(shelf)
            self.assertNotRegex(shelf.group(0), r'\bstyle=(?:["\'])?display:\s*none')
            self.assertRegex(nav, r'data-annotation-hub')
            self.assertIn('data-app-nav-links', nav)
            self.assertIn('data-book-cache-manage', nav)
            self.assertRegex(nav, r'class=(?:["\'])?app-nav-brand')
            self.assertRegex(nav, r'class=(?:["\'])?app-nav-brand[^>]*\bhref=(?:["\'])?/(?:["\' >])')
            self.assertNotRegex(nav, r'class=(?:["\'])?app-nav-link[^>]*\bhref=(?:["\'])?/(?:["\' >])')
            self.assertNotRegex(nav, r'\bclass=(?:["\'])?[^"\']*\bis-active\b')
            self.assertNotRegex(nav, r'\baria-current=')
            self.assertNotRegex(nav, r'data-i18n=(?:["\'])?reader\.book(?:["\'])?')

        for asset in ('library.js', 'book.js', 'chapter.js'):
            script = Path('epub_browser/assets', asset).read_text(encoding='utf-8')
            self.assertNotIn("bookshelfBtn.style.display = ''", script)

    def test_reader_chapter_navigation_uses_one_accessible_drawer_system(self):
        chapter = self._chapter_html()
        chapter_js = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        chapter_css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')

        for panel_id in ('bookHomeFloating',):
            panel = re.search(
                rf'<nav\b[^>]*\bid=(?:["\'])?{panel_id}(?:["\' >])[^>]*>',
                chapter,
            )
            self.assertIsNotNone(panel)
            self.assertRegex(panel.group(0), r'\bclass=(?:["\'])?[^"\']*\breader-drawer\b')
            self.assertRegex(panel.group(0), r'\baria-hidden=(?:["\'])?true(?:["\' >])')

        from lxml import html as parser
        tree=parser.fromstring(chapter)
        outline=tree.get_element_by_id('tocFloating')
        self.assertEqual(outline.tag,'section')
        self.assertEqual(outline.xpath('ancestor::nav')[0].get('id'),'bookHomeFloating')
        self.assertIn('hidden',outline.attrib)

        self.assertRegex(chapter, r'\bid=(?:["\'])?readerDrawerBackdrop(?:["\' >])')
        self.assertRegex(chapter, r'\bid=(?:["\'])?bookHomeToggle[^>]*\baria-controls=(?:["\'])?bookHomeFloating')
        self.assertNotIn('id="tocToggle"',chapter)
        self.assertIn('function openReaderDrawer(', chapter_js)
        self.assertIn('function closeReaderDrawers(', chapter_js)
        self.assertIn("readerDrawerBackdrop.addEventListener('click'", chapter_js)
        self.assertIn("event.key === 'Escape'", chapter_js)
        self.assertIn('.reader-drawer-backdrop.is-active', chapter_css)
        self.assertIn('transform: translateX(calc(100% + 42px));', chapter_css)
        self.assertIn('body.reader-drawer-open', chapter_css)

    def test_pdf_search_registers_with_the_shared_reader_drawer_controller(self):
        chapter_js = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        pdf_js = Path('epub_browser/assets/pdf-chapter.js').read_text(encoding='utf-8')

        self.assertIn('function registerReaderDrawer(options)', chapter_js)
        self.assertIn('window.EpubReaderDrawers = {', chapter_js)
        self.assertIn("window.dispatchEvent(new CustomEvent('epub-browser:reader-drawers-ready'))", chapter_js)
        self.assertIn('readerDrawerEntries.forEach(function(entry)', chapter_js)

        self.assertIn('root.EpubReaderDrawers', pdf_js)
        self.assertIn('drawerController.register({', pdf_js)
        self.assertIn('mobileToggle: mobileToggle', pdf_js)
        self.assertIn('controller.close(true)', pdf_js)
        self.assertIn("root.addEventListener('epub-browser:reader-drawers-ready', bindReaderControls)", pdf_js)
        self.assertNotIn('function closeDrawer(', pdf_js)

    def test_shared_pdf_drawer_keeps_exclusive_focus_and_escape_lifecycle(self):
        chapter_js = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        opening = chapter_js[chapter_js.index('function openReaderDrawer('):chapter_js.index('\n    if (window.EpubReaderLayout)', chapter_js.index('function openReaderDrawer('))]
        closing = chapter_js[chapter_js.index('function closeReaderDrawers('):chapter_js.index('\n    function openReaderDrawer(', chapter_js.index('function closeReaderDrawers('))]

        self.assertLess(opening.index('closeReaderDrawers(false);'), opening.index("panel.classList.add('active');"))
        self.assertIn('if (restoreFocus && readerDrawerOpener) readerDrawerOpener.focus();', closing)
        self.assertIn("if (event.key === 'Escape' && document.body.classList.contains('reader-drawer-open'))", chapter_js)
        self.assertIn('closeReaderDrawers(true);', chapter_js)

    def test_continuous_scroll_previous_loading_is_a_persistent_user_choice(self):
        chapter = self._chapter_html()
        self.assertIn('id="continuousScrollDirection"', chapter)
        self.assertIn('data-i18n="settings.continuousScrollDirection"', chapter)
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        self.assertIn("localStorage.getItem('continuousScrollLoadPrevious') !== 'false'", script)
        self.assertIn("localStorage.setItem('continuousScrollLoadPrevious', loadPreviousOnScroll ? 'true' : 'false')", script)
        self.assertIn('continuousDirectionRow.hidden = !isContinuousScroll || isPaginationMode', script)
        self.assertIn('role="group" aria-labelledby="continuousScrollDirectionLabel"', chapter)
        self.assertIn('aria-describedby="continuousScrollDirectionHelp"', chapter)
        self.assertIn('name="continuousScrollDirection" value="both"', chapter)
        self.assertIn('name="continuousScrollDirection" value="down"', chapter)

    def test_continuous_reader_disables_the_chapter_local_toc(self):
        chapter = self._chapter_html()
        chapter_js = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        chapter_css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')

        self.assertNotIn('id="mobileTocBtn"', chapter)
        self.assertIn('document,isContinuousScroll,Boolean(window.EpubPDFConfig)',chapter_js)
        self.assertIn('.reader-toolbar.top-controls .control-btn[hidden]', chapter_css)
        self.assertIn('display: none !important;', chapter_css)
        self.assertRegex(chapter, r'/assets/immutable/reader-layout\.[0-9a-f]{12}\.js')

    def test_reader_settings_offer_four_responsive_page_widths(self):
        chapter = self._chapter_html()
        chapter_css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        appearance_tab = chapter[
            chapter.index('id="font-tab"'):chapter.index('id="reading-tab"')
        ]

        self.assertRegex(
            appearance_tab,
            r'id="pageWidthSlider"[^>]+min="1"[^>]+max="4"[^>]+value="3"',
        )
        self.assertNotIn('id="pageWidthValue"', appearance_tab)
        self.assertNotIn('<output', appearance_tab)
        for key in (
            'settings.pageWidth',
            'settings.pageWidthNarrow',
            'settings.pageWidthComfortable',
            'settings.pageWidthWide',
            'settings.pageWidthExtraWide',
        ):
            self.assertIn(f'data-i18n="{key}"', appearance_tab)
        self.assertIn('max-width: var(--reader-page-width, 1000px);', chapter_css)
        self.assertIn('updatePageWidth(pageWidthPreset, false);', Path(
            'epub_browser/assets/chapter.js'
        ).read_text(encoding='utf-8'))

    def test_desktop_chapter_sidebar_shares_width_and_balances_the_reader(self):
        chapter_css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        ai_chat_css = Path('epub_browser/assets/ai-chat.css').read_text(encoding='utf-8')

        self.assertRegex(
            chapter_css,
            r'\.toc-floating\s*\{[^}]*position:\s*fixed;',
        )
        self.assertIn('body.desktop-chapter-sidebar #bookHomeFloating {', chapter_css)
        persistent_sidebar = chapter_css[
            chapter_css.index('body.desktop-chapter-sidebar #bookHomeFloating {'):
            chapter_css.index('}', chapter_css.index('body.desktop-chapter-sidebar #bookHomeFloating {'))
        ]
        self.assertIn('box-shadow: var(--shadow-md);', persistent_sidebar)
        self.assertNotIn('var(--text)', persistent_sidebar)
        # The sidebar takes whatever the reading column leaves after both
        # gutters and the outer offset, clamped between 220px and 320px.
        self.assertIn(
            'calc(100vw - var(--reader-page-width, 1000px) - '
            '2 * var(--chapter-sidebar-gap) - var(--chapter-sidebar-offset))',
            chapter_css,
        )
        self.assertRegex(
            chapter_css,
            r'body\.desktop-chapter-sidebar:not\(\.ai-chat-open\)'
            r':not\(\.desktop-chapter-sidebar-auto-hide\)\s+\.container\s*\{[^}]*'
            r'left:\s*calc\(\(var\(--chapter-sidebar-offset\)\s*\+\s*'
            r'var\(--chapter-sidebar-width\)\)\s*/\s*2\)',
        )
        self.assertNotRegex(
            ai_chat_css,
            r'body\.ai-chat-open\.desktop-chapter-sidebar[^\{]*\.container\s*\{',
        )

    def test_reader_settings_group_desktop_layout_preferences(self):
        chapter = self._chapter_html()
        desktop_layout = re.search(
            r'<fieldset\b[^>]*class="[^"]*desktop-layout-settings[^"]*"[^>]*>(.*?)</fieldset>',
            chapter,
            re.S,
        )

        self.assertIsNotNone(desktop_layout)
        markup = desktop_layout.group(1)
        self.assertIn('data-i18n="settings.desktopLayout"', markup)
        self.assertIn('id="desktopChapterSidebarToggle"', markup)
        self.assertIn('data-i18n="settings.desktopChapterSidebar"', markup)
        self.assertIn('id="autoHideDesktopChapterSidebarToggle"', markup)
        self.assertIn('data-i18n="settings.autoHideDesktopChapterSidebar"', markup)
        self.assertIn('id="autoHideDesktopToolbarToggle"', markup)
        self.assertIn('data-i18n="settings.autoHideDesktopToolbar"', markup)
        self.assertNotIn('class="settings-section-description desktop-layout-help', markup)
        self.assertEqual(markup.count('class="settings-info-tip"'), 2)
        for help_key in (
            'settings.autoHideDesktopChapterSidebarHelp',
            'settings.autoHideDesktopToolbarHelp',
        ):
            self.assertIn(f'data-i18n-data-tip="{help_key}"', markup)
            self.assertIn(f'data-i18n-aria-label="{help_key}"', markup)
        self.assertEqual(markup.count('type="button" class="settings-info-tip"'), 2)

        chapter_css = Path('epub_browser/assets/breadcrumb.css').read_text(encoding='utf-8')
        self.assertIn('body.desktop-toolbar-auto-hide:not(.reader-drawer-open)', chapter_css)
        self.assertIn('right: var(--reader-edge-peek);', chapter_css)
        self.assertIn('.reader-toolbar.top-controls:hover', chapter_css)
        self.assertIn('.reader-toolbar.top-controls:focus-within', chapter_css)
        self.assertIn('(hover: hover) and (pointer: fine)', chapter_css)
        self.assertIn('@media (prefers-reduced-motion: reduce)', chapter_css)

        sidebar_css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        self.assertIn(
            'body.desktop-chapter-sidebar.desktop-chapter-sidebar-auto-hide #bookHomeFloating',
            sidebar_css,
        )
        self.assertIn(
            'transform: translateX(calc(-100% + var(--reader-edge-peek)));',
            sidebar_css,
        )
        self.assertIn('opacity: .58;', sidebar_css)
        self.assertIn('#bookHomeFloating:hover', sidebar_css)
        self.assertIn('#bookHomeFloating:focus-within', sidebar_css)

        theme_css = Path('epub_browser/assets/theme.css').read_text(encoding='utf-8')
        self.assertIn('--reader-edge-peek: 14px;', theme_css)

        annotation_css = Path('epub_browser/assets/annotation.css').read_text(encoding='utf-8')
        self.assertIn('.settings-info-tip', annotation_css)
        self.assertIn('.settings-info-tip:focus-visible', annotation_css)

        chapter_js = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        self.assertIn("querySelectorAll('[data-settings-tip]')", chapter_js)
        self.assertIn("addEventListener('focus'", chapter_js)
        self.assertIn("addEventListener('blur'", chapter_js)

    def test_ai_chat_reuses_shared_chapter_sidebar_edge_reveal(self):
        chapter_css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        ai_chat_css = Path('epub_browser/assets/ai-chat.css').read_text(encoding='utf-8')
        shared_rule = re.search(
            r'body\.desktop-chapter-sidebar\.desktop-chapter-sidebar-auto-hide #bookHomeFloating,\s*'
            r'body\.ai-chat-open\.desktop-chapter-sidebar #bookHomeFloating\s*'
            r'\{([^}]*)\}',
            chapter_css,
            re.S,
        )

        self.assertIsNotNone(shared_rule)
        declarations = shared_rule.group(1)
        self.assertIn('opacity: .58;', declarations)
        self.assertIn(
            'transform: translateX(calc(-100% + var(--reader-edge-peek)));',
            declarations,
        )
        self.assertIn('transition-delay: 320ms;', declarations)
        self.assertNotIn(':not(.ai-chat-fullscreen)', shared_rule.group(0))
        self.assertNotRegex(
            ai_chat_css,
            r'body\.ai-chat-open\.desktop-chapter-sidebar[^\{]*#bookHomeFloating',
        )

    def test_reader_settings_use_the_same_glass_slide_in_drawer_language(self):
        chapter = self._chapter_html()
        chapter_css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        chapter_js = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        modal = re.search(
            r'<div\b(?=[^>]*\bid=(?:["\'])?settingsModal(?:["\' >]))[^>]*>',
            chapter,
        ).group(0)

        self.assertRegex(modal, r'\brole=(?:["\'])?dialog(?:["\' >])')
        self.assertRegex(modal, r'\baria-modal=(?:["\'])?true(?:["\' >])')
        self.assertRegex(modal, r'\baria-hidden=(?:["\'])?true(?:["\' >])')
        for control_id in ('settingsControlBtn', 'mobileSettingsBtn'):
            control = re.search(
                rf'<button\b(?=[^>]*\bid=(?:["\'])?{control_id}(?:["\' >]))[^>]*>',
                chapter,
            ).group(0)
            self.assertRegex(control, r'\baria-controls=(?:["\'])?settingsModal')
            self.assertRegex(control, r'\baria-expanded=(?:["\'])?false')

        settings_rules = chapter_css[
            chapter_css.index('.settings-modal {'):
            chapter_css.index('}', chapter_css.index('.settings-modal {'))
        ]
        self.assertIn('top: 84px;', settings_rules)
        self.assertIn('right: 18px;', settings_rules)
        self.assertIn('bottom: 18px;', settings_rules)
        self.assertIn('transform: translateX(calc(100% + 42px));', settings_rules)
        self.assertIn('backdrop-filter: blur(18px) saturate(130%);', settings_rules)
        self.assertNotIn('translate(-50%, -50%)', settings_rules)
        self.assertIn("settingsModal.setAttribute('aria-hidden', 'false')", chapter_js)
        self.assertIn('settingsOpener.focus()', chapter_js)

    def test_scroll_reader_uses_toolbar_chapter_navigation_without_a_bottom_bar(self):
        chapter = self._chapter_html()
        chapter_css = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')

        toolbar_start = chapter.index('reader-toolbar top-controls chapter-tools')
        toolbar_end = chapter.index('<div class="eb-content-container"', toolbar_start)
        toolbar = chapter[toolbar_start:toolbar_end]
        self.assertIn('class="control-btn prev-chapter"', toolbar)
        self.assertIn('class="control-btn next-chapter"', toolbar)
        self.assertNotIn('data-id="navigation"', chapter)
        self.assertNotIn('navigationHomeBtn', chapter)
        self.assertNotIn('.navigation {', chapter_css)

    def test_theme_action_is_a_compact_icon_control(self):
        css = Path('epub_browser/assets/breadcrumb.css').read_text(encoding='utf-8')
        theme_rules = css[css.index('.app-nav .app-nav-theme {'):css.index('}', css.index('.app-nav .app-nav-theme {'))]
        self.assertIn('width: 44px;', theme_rules)
        self.assertIn('height: 44px;', theme_rules)
        self.assertIn('padding: 0;', theme_rules)
        self.assertIn('flex-direction: row;', theme_rules)
        self.assertIn('.app-nav .app-nav-theme .app-nav-action-label', css)

    def test_shared_navigation_keeps_touch_targets_at_least_44_pixels(self):
        css = Path('epub_browser/assets/breadcrumb.css').read_text(encoding='utf-8')
        action_rules = css[
            css.index('.app-nav-link,\n.app-nav-action {'):
            css.index('}', css.index('.app-nav-link,\n.app-nav-action {'))
        ]
        brand_rules = css[
            css.index('.app-nav-brand {'):
            css.index('}', css.index('.app-nav-brand {'))
        ]
        locale_rules = css[
            css.index('.app-nav .app-nav-locale-toggle {'):
            css.index('}', css.index('.app-nav .app-nav-locale-toggle {'))
        ]
        compact_rules = css.split('@media (max-width: 940px)', 1)[1]
        compact_rules = compact_rules.split('@media (max-width: 768px)', 1)[0]
        self.assertIn('min-height: 44px;', brand_rules)
        self.assertIn('min-height: 44px;', action_rules)
        self.assertIn('min-height: 44px;', locale_rules)
        self.assertRegex(
            compact_rules,
            r'\.app-nav-action,[^}]*width:\s*44px;',
        )
        # The base minimum height also applies on mobile; verify the cascade
        # rather than requiring a duplicate declaration in a media query.
        chromium = os.environ.get('EPUB_BROWSER_CHROMIUM') or shutil.which('chromium')
        if not chromium:
            candidate = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
            chromium = candidate if Path(candidate).exists() else None
        if not chromium:
            self.skipTest('Chromium is needed for navigation touch-target geometry')
        fixture = ('<style>*{box-sizing:border-box}body{margin:0}' + css + '</style>'
                   '<nav class="app-nav">'
                   '<a class="app-nav-brand" href="#"><img class="app-nav-brand-mark" '
                   'alt="" width="30" height="30"><span>EPUB Browser</span></a>'
                   '<div class="app-nav-links"><a class="app-nav-link" href="#">Library</a></div>'
                   '<div class="app-nav-actions"><button class="app-nav-action">Settings</button>'
                   '<button class="app-nav-action app-nav-locale-toggle">English</button></div>'
                   '</nav>')
        script = """
            Promise.all([941, 940, 769, 768, 431, 430, 390, 320].map(width =>
                new Promise(resolve => {
                    const frame = document.createElement('iframe');
                    frame.style.cssText = `width:${width}px;height:200px;border:0`;
                    frame.onload = () => {
                        const doc = frame.contentDocument;
                        const targets = [...doc.querySelectorAll('a,button')];
                        resolve({width, targets: targets.map(target => ({
                            name: target.className,
                            height: target.getBoundingClientRect().height
                        }))});
                    };
                    frame.srcdoc = FIXTURE;
                    document.body.appendChild(frame);
                })
            )).then(results => {
                document.body.textContent = JSON.stringify(results);
            });
        """.replace('FIXTURE', json.dumps(fixture))
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory, 'touch-targets.html')
            page.write_text('<body><script>' + script + '</script>', encoding='utf-8')
            result = subprocess.run([
                chromium, '--headless', '--no-sandbox', '--disable-gpu',
                '--user-data-dir=' + str(Path(directory, 'profile')),
                '--virtual-time-budget=1000', '--dump-dom', page.as_uri(),
            ], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            body = re.search(r'<body>(.*?)</body>', result.stdout, re.S)
            self.assertIsNotNone(body, result.stdout)
            measurements = json.loads(body.group(1))
            self.assertEqual(len(measurements), 8)
            for measurement in measurements:
                self.assertEqual(len(measurement['targets']), 4)
                for target in measurement['targets']:
                    with self.subTest(width=measurement['width'], target=target['name']):
                        self.assertGreaterEqual(target['height'], 44)


    def test_scroll_to_top_visibility_is_driven_by_scroll_state(self):
        css = Path('epub_browser/assets/breadcrumb.css').read_text(encoding='utf-8')
        self.assertIn('opacity: 0;', css)
        self.assertIn('#scrollToTopBtn.is-visible', css)
        self.assertIn('#bookHomeShortcut.is-visible', css)
        self.assertIn(
            'transform: translateY(10px);',
            css[css.index('#bookHomeShortcut {'):],
        )
        for asset in ('library.js', 'book.js', 'chapter.js'):
            script = Path('epub_browser/assets', asset).read_text(encoding='utf-8')
            self.assertIn('function updateScrollToTopVisibility()', script)
            self.assertIn("classList.add('is-visible')", script)
            self.assertIn("classList.remove('is-visible')", script)

    def test_ssg_install_action_is_part_of_navigation_not_floating_controls(self):
        html = self._library_html()
        nav = html[html.index('<nav'):html.index('</nav>')]
        self.assertIn('id="pwa-install-btn"', nav)
        script = Path('epub_browser/assets/app-nav.js').read_text(encoding='utf-8')
        self.assertIn("getElementById('pwa-install-btn')", script)
        self.assertNotIn('readingControls.appendChild(installBtn)', script)

    def test_library_book_and_chapter_open_annotation_center_as_a_modal(self):
        library_html = self._library_html()
        book_html = self._book_html()
        chapter_html = self._chapter_html()

        self.assertRegex(library_html, r'\bid=(?:["\'])?annotationsBtn')
        self.assertRegex(library_html, r'\bdata-annotation-hub')
        self.assertNotRegex(library_html, r'\bdata-ai-reading-hub')
        self.assertIn('aria-haspopup="dialog"', library_html)
        self.assertIn('window.EpubBrowserLibraryFeatureAssets=', library_html)
        self.assertRegex(library_html, r'<script\b[^>]+/assets/immutable/library-feature-loader\.[0-9a-f]{12}\.js[^>]*>')
        self.assertNotRegex(library_html, r'<script\b[^>]+/assets/immutable/(?:annotation|annotation-hub|bookshelf|sortable|pinyin-pro\.min)\.[0-9a-f]{12}\.js[^>]*>')
        self.assertRegex(library_html, r'<link\b[^>]+/assets/immutable/bookshelf\.[0-9a-f]{12}\.css[^>]*>')
        self.assertNotRegex(library_html, r'<link\b[^>]+/assets/immutable/annotation-hub\.[0-9a-f]{12}\.css[^>]*>')
        self.assertNotRegex(library_html, r'ai-reading-hub\.[0-9a-f]{12}\.(?:css|js)')
        self.assertNotIn('/annotations/index.html', library_html)
        self.assertRegex(book_html, r'\bid=(?:["\'])?bookAnnotationsBtn')
        self.assertRegex(book_html, r'\bdata-book-hash=')
        self.assertIn('aria-haspopup="dialog"', book_html)
        self.assertRegex(book_html, r'annotation-hub\.[0-9a-f]{12}\.css')
        self.assertRegex(chapter_html, r'\bid=(?:["\'])?chapterAnnotationsBtn')
        self.assertRegex(chapter_html, r'\bdata-book-hash=')
        self.assertRegex(chapter_html, r'/assets/immutable/annotation-hub\.[0-9a-f]{12}\.css')
        self.assertRegex(chapter_html, r'/assets/immutable/annotation-hub\.[0-9a-f]{12}\.js')
        self.assertRegex(chapter_html, r'<article[^>]+id="eb-content"[^>]+data-chapter-title=')

        server_html = self._server_html()
        self.assertRegex(server_html, r'\bdata-ai-reading-hub')
        self.assertRegex(server_html, r'/assets/immutable/ai-reading-hub\.[0-9a-f]{12}\.css')
        self.assertRegex(server_html, r'/assets/immutable/ai-reading-hub\.[0-9a-f]{12}\.js')

    def test_book_optional_interactions_are_deferred(self):
        for book_html in (self._book_html(), self._server_book_html()):
            self.assertIn('window.EpubBrowserBookFeatureAssets=', book_html)
            self.assertRegex(
                book_html,
                r'<script\b[^>]+/assets/immutable/book-feature-loader\.[0-9a-f]{12}\.js[^>]*>',
            )
            self.assertNotRegex(
                book_html,
                r'<script\b[^>]+/assets/immutable/(?:bookshelf|annotation|annotation-hub|sortable)\.[0-9a-f]{12}\.js[^>]*>',
            )
            self.assertRegex(
                book_html,
                r'<link\b[^>]+/assets/immutable/bookshelf\.[0-9a-f]{12}\.css[^>]*>',
            )
        self.assertNotRegex(
            self._book_html(),
            r'<link\b[^>]+/assets/immutable/annotation-hub\.[0-9a-f]{12}\.css[^>]*>',
        )
        book_script = Path('epub_browser/assets/book.js').read_text(encoding='utf-8')
        self.assertIn("deferBookFeature('bookshelfBtn', 'bookshelf'", book_script)
        self.assertIn("deferBookFeature('toggleShelfBtn', 'bookshelf'", book_script)
        self.assertIn("hydrateBookShelfMembership(book_hash)", book_script)
        self.assertIn("'api/bookshelf/' + encodeURIComponent(bookHash) + '/membership'", book_script)
        self.assertIn("deferBookFeature('bookAnnotationsBtn', 'annotations', null, 'annotations.loading')", book_script)
        self.assertIn("setDeferredBookFeatureLoading(button, true, loadingKey)", book_script)
        self.assertNotIn("loadBookFeature('sortable')", book_script)
        self.assertNotIn('Sortable.create(', book_script)
        chapter_script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        self.assertNotIn('Sortable.create(', chapter_script)

    def test_drag_sorting_is_limited_to_library_books_tags_and_bookshelf_contents(self):
        library_script = Path('epub_browser/assets/library.js').read_text(encoding='utf-8')
        bookshelf_script = Path('epub_browser/assets/bookshelf.js').read_text(encoding='utf-8')

        self.assertIn("document.querySelector('.book-grid')", library_script)
        self.assertIn('storageKeySortableTag', library_script)
        self.assertNotIn('storageKeySortableContainer', library_script)
        self.assertIn("document.querySelector('.tag-cloud')", library_script)
        self.assertNotIn("document.querySelector('.tag-cloud'),", library_script)
        self.assertIn('new Sortable(bookshelfBody, {', bookshelf_script)
        self.assertIn('new Sortable(groupBody, {', bookshelf_script)

    def test_library_covers_keep_a_book_like_ratio_on_small_screens(self):
        css = Path('epub_browser/assets/library.css').read_text(encoding='utf-8')
        cover_start = css.index('.book-cover {')
        cover_rule = css[cover_start:css.index('}', cover_start)]

        self.assertIn('aspect-ratio: 4 / 5;', cover_rule)
        self.assertIn('height: auto;', cover_rule)
        self.assertNotRegex(css, r'\.book-cover\s*\{[^}]*height:\s*\d+px')

    def test_library_cover_fills_the_card_and_stacks_pdf_format_badges(self):
        css = Path('epub_browser/assets/library.css').read_text(encoding='utf-8')
        cover_start = css.index('.book-cover {')
        cover_rule = css[cover_start:css.index('}', cover_start)]

        self.assertIn('object-fit: cover;', cover_rule)
        self.assertNotIn('background: #fff;', cover_rule)
        self.assertIn('.book-format-badge', css)
        self.assertIn('.pdf-cover-frame .book-rating-badge', css)

    def test_book_detail_cover_uses_the_same_full_bleed_crop_as_the_library(self):
        css = Path('epub_browser/assets/book.css').read_text(encoding='utf-8')
        cover_start = css.index('.book-info-cover img {')
        cover_rule = css[cover_start:css.index('}', cover_start)]

        self.assertIn('object-fit: cover;', cover_rule)
        self.assertNotIn('background: #fff;', cover_rule)

    def test_pdf_reader_stage_follows_the_active_reader_theme(self):
        css = Path('epub_browser/assets/pdf-chapter.css').read_text(encoding='utf-8')
        body_start = css.index('body.pdf-source {')
        body_rule = css[body_start:css.index('}', body_start)]
        stage_start = css.index('body.pdf-source .eb-content-container {')
        stage_rule = css[stage_start:css.index('}', stage_start)]

        self.assertIn('padding-inline: 0;', body_rule)
        self.assertIn('margin-top: 0;', stage_rule)
        self.assertIn('var(--background)', stage_rule)
        self.assertNotIn('var(--text) 88%', stage_rule)
        self.assertIn('body.pdf-source:not(.continuous-scroll-mode) .eb-content-container', css)
        self.assertIn('body.pdf-source:not(.continuous-scroll-mode) #eb-content', css)

    def test_server_book_ai_assets_stay_off_critical_path(self):
        book_html = self._server_book_html()

        self.assertIn('window.EpubBrowserFeatureAssets=', book_html)
        self.assertIn('"katex":', book_html)
        self.assertIn('"mermaid":', book_html)
        self.assertNotRegex(book_html, r'<script\b[^>]+vendor/(?:katex|mermaid)/')
        self.assertNotRegex(book_html, r'<link\b[^>]+vendor/katex/')

    def test_annotation_modal_assets_are_immutable_and_not_a_separate_page(self):
        with tempfile.TemporaryDirectory() as directory:
            library = EPUBLibrary(directory)
            library.create_library_home()
            html = Path(directory, 'index.html').read_text(encoding='utf-8')
            self.assertFalse(Path(directory, 'annotations', 'index.html').exists())

        self.assertRegex(html, r'/assets/immutable/annotation-hub\.[0-9a-f]{12}\.js')
        self.assertRegex(html, r'/assets/immutable/annotation-hub\.[0-9a-f]{12}\.css')

    def test_annotation_modal_keeps_keyboard_and_scroll_return_paths(self):
        script = Path("epub_browser/assets/annotation-hub.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/annotation-hub.css").read_text(encoding="utf-8")

        self.assertIn("modal.setAttribute('role', 'dialog')", script)
        self.assertIn("modal.setAttribute('aria-modal', 'true')", script)
        self.assertIn("if (event.key === 'Escape')", script)
        self.assertIn("document.body.classList.add('annotation-hub-open')", script)
        self.assertIn("modalState.opener.focus({ preventScroll: true })", script)
        self.assertIn('.annotation-hub-header-button[hidden] { display: none; }', css)
        self.assertIn('grid-column: 3;', css)

    def test_font_awesome_uses_non_blocking_font_display(self):
        stylesheet = Path('epub_browser/assets/theme.css').read_text(
            encoding='utf-8'
        )

        self.assertIn('font-display: swap;', stylesheet)
        self.assertIn(
            'url("./vendor/fontawesome/webfonts/fa-solid-900.woff2")',
            stylesheet,
        )

    def test_annotation_modal_announces_loading_while_data_is_requested(self):
        script = Path("epub_browser/assets/annotation-hub.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/annotation-hub.css").read_text(encoding="utf-8")

        self.assertIn('function renderLoading()', script)
        self.assertIn("container.setAttribute('aria-busy', 'true');", script)
        self.assertIn("loading.setAttribute('role', 'status');", script)
        self.assertIn('renderLoading();', script)
        self.assertIn('.annotation-hub-spinner', css)
        self.assertIn('@keyframes annotation-hub-spin', css)
        self.assertIn('.annotation-hub-spinner { animation: none;', css)

    def test_annotation_hub_routes_state_copy_through_i18n(self):
        script = Path("epub_browser/assets/annotation-hub.js").read_text(encoding="utf-8")

        self.assertIn("function tr(key, params)", script)
        self.assertIn("tr('loading')", script)
        self.assertIn("tr('loadHubFailed')", script)
        self.assertIn("tr('noAnnotationsTitle')", script)
        self.assertIn("tr('noBookAnnotationsTitle')", script)
        self.assertIn('function translateChrome()', script)
        self.assertIn('function renderCurrentView()', script)
        self.assertIn('i18n().onLocaleChange(function()', script)
        self.assertNotIn("'Unable to load annotations'", script)
        self.assertNotIn("'Please try again.'", script)
        self.assertNotIn("'No annotations yet'", script)
        self.assertNotIn("'No annotations in this book'", script)

    def test_annotation_hub_offers_accessible_confirmed_deletion(self):
        script = Path("epub_browser/assets/annotation-hub.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/annotation-hub.css").read_text(encoding="utf-8")

        self.assertIn("element('button', 'annotation-card-action annotation-card-delete'", script)
        self.assertIn("deleteButton.setAttribute('aria-label', tr('deleteAnnotation'))", script)
        self.assertIn("root.EpubDialog.confirm({", script)
        self.assertIn("destructive: true", script)
        self.assertIn("root.AnnotationStorage.delete(annotation.id)", script)
        self.assertIn("notify('deleted', 'success')", script)
        self.assertIn('.annotation-card-action:focus-visible', css)
        self.assertIn('.annotation-card-row:hover .annotation-card-actions', css)
        self.assertIn('@media (hover: none), (pointer: coarse)', css)
        self.assertIn('@media (max-width: 600px)', css)

    def test_annotation_hub_copies_each_entry_and_exports_standard_markdown(self):
        script = Path("epub_browser/assets/annotation-hub.js").read_text(encoding="utf-8")
        css = Path("epub_browser/assets/annotation-hub.css").read_text(encoding="utf-8")

        self.assertIn('function buildAnnotationShare(annotation, context)', script)
        self.assertIn("element('button', 'annotation-card-action annotation-card-copy'", script)
        self.assertIn("copyShareText(buildAnnotationShare(annotation, context))", script)
        self.assertIn("notify('annotationCopied', 'success')", script)
        self.assertIn("'# ' + markdownLine(book.title", script)
        self.assertIn("'## ' + markdownLine(group.title)", script)
        self.assertIn("type: 'text/markdown;charset=utf-8'", script)
        self.assertIn("+ '-annotations.md'", script)
        self.assertIn('.annotation-card-copy:hover', css)

    def test_chapter_groups_width_and_custom_css_under_appearance_only(self):
        html = self._chapter_html()

        appearance_tab_start = html.index('id="font-tab"')
        reading_tab_start = html.index('id="reading-tab"')
        width_start = html.index('id="pageWidthSlider"')
        editor_start = html.index('id="customCssInput"')
        self.assertGreater(width_start, appearance_tab_start)
        self.assertLess(width_start, reading_tab_start)
        self.assertGreater(editor_start, appearance_tab_start)
        self.assertLess(editor_start, reading_tab_start)
        self.assertEqual(html.count('id="pageWidthSlider"'), 1)
        self.assertEqual(html.count('id="customCssInput"'), 1)
        self.assertIn('Custom styles', html)
        self.assertIn('Optional', html)
        self.assertNotIn('Reading appearance (advanced)', html)
        self.assertNotIn('id="cssPanelToggle"', html)

    def test_chapter_reading_tab_has_accessible_navigation_behavior_radios(self):
        html = self._chapter_html()
        reading = html[html.index('id="reading-tab"'):html.index('</div>\n        </div>\n    </div>', html.index('id="reading-tab"'))]

        self.assertRegex(reading, r'<fieldset\b[^>]*class="[^"]*navigation-behavior')
        self.assertIn('data-i18n="settings.navigationBehavior"', reading)
        self.assertIn('data-i18n="settings.navigationBehaviorHelp"', reading)
        for value in ('normal', 'sticky', 'auto-hide'):
            self.assertRegex(
                reading,
                rf'<input\b(?=[^>]*type="radio")(?=[^>]*name="navigationBehavior")(?=[^>]*value="{value}")',
            )
        self.assertRegex(reading, r'value="normal"[^>]*checked')

        stylesheet = Path('epub_browser/assets/chapter.css').read_text(
            encoding='utf-8'
        )
        options_start = stylesheet.index('.navigation-behavior-options {')
        options_rule = stylesheet[
            options_start:stylesheet.index('}', options_start)
        ]
        option_start = stylesheet.index('.navigation-behavior-option {')
        option_rule = stylesheet[
            option_start:stylesheet.index('}', option_start)
        ]
        self.assertIn('grid-template-columns: repeat(3, minmax(0, 1fr));', options_rule)
        self.assertIn('min-height: 72px;', option_rule)
        self.assertIn('padding: 10px 12px;', option_rule)
        self.assertIn('box-sizing: border-box;', option_rule)
        self.assertRegex(
            stylesheet,
            r'@media \(max-width: 520px\)[\s\S]*?'
            r'\.navigation-behavior-options\s*\{[^}]*grid-template-columns:\s*1fr;',
        )

    def test_chapter_reading_tab_has_default_on_keyboard_navigation_preferences(self):
        html = self._chapter_html()
        reading = html[
            html.index('id="reading-tab"'):
            html.index('</div>\n        </div>\n    </div>', html.index('id="reading-tab"'))
        ]

        self.assertRegex(reading, r'<fieldset\b[^>]*class="[^"]*keyboard-navigation')
        self.assertIn('data-i18n="settings.keyboardNavigation"', reading)
        for control_id, key in (
            ('arrowKeyNavigationToggle', 'settings.arrowKeyNavigation'),
            ('spaceKeyNavigationToggle', 'settings.spaceKeyNavigation'),
        ):
            self.assertRegex(
                reading,
                rf'<input\b(?=[^>]*type="checkbox")'
                rf'(?=[^>]*id="{control_id}")(?=[^>]*checked)',
            )
            self.assertIn(f'data-i18n="{key}"', reading)
        self.assertEqual(reading.count('class="settings-switch keyboard-navigation-option"'), 2)
        self.assertNotIn('id="showChapterOutlineToggle"', reading)

        chapter_script = Path('epub_browser/assets/chapter.js').read_text(
            encoding='utf-8'
        )
        self.assertIn("getReadingPreference('arrowKeyNavigation')", chapter_script)
        self.assertIn("getReadingPreference('spaceKeyNavigation')", chapter_script)
        self.assertIn("setReadingPreference('arrowKeyNavigation'", chapter_script)
        self.assertIn("setReadingPreference('spaceKeyNavigation'", chapter_script)

    def test_book_and_chapter_load_shared_navigation_behavior_without_server_apis(self):
        for html in (self._book_html(), self._chapter_html()):
            self.assertRegex(html, r'/assets/immutable/reader-layout\.[0-9a-f]{12}\.js')
            self.assertNotIn('/api/', html)
            for server_only in (
                'accountMenu', 'accountPanel', 'adminMenu', 'adminPanel',
                'auth.js', 'account.css',
            ):
                self.assertNotIn(server_only, html)

        css = Path('epub_browser/assets/breadcrumb.css').read_text(encoding='utf-8')
        self.assertIn('[data-navigation-behavior="auto-hide"] .app-header', css)
        self.assertIn('transform 220ms', css)
        self.assertIn('opacity 220ms', css)
        self.assertIn('@media (prefers-reduced-motion: reduce)', css)
        self.assertIn('scroll-padding-top: var(--reader-navigation-offset, 0px);', css)

    def test_reader_template_marks_static_ui_and_preserves_chapter_content(self):
        html = self._chapter_html()

        for key in (
            'bookmarks.outline', 'reader.previous', 'reader.next',
            'settings.appearance', 'settings.readingMode', 'settings.paginationMode',
            'settings.customStyles',
        ):
            self.assertIn('data-i18n="' + key + '"', html)
        article = html[html.index('<article'):html.index('</article>')]
        self.assertIn('<p>Text</p>', article)
        self.assertNotIn('data-i18n', article)

    def test_reader_mobile_controls_use_translatable_accessible_labels(self):
        html = self._chapter_html()

        self.assertIn('data-i18n="reader.theme"', html)
        self.assertIn('data-i18n-aria-label="reader.openBookHome"', html)

    def test_ai_reading_controls_use_the_native_canvas_without_extra_book_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor(
                "book.epub", directory, deployment_mode="server"
            )
            processor.book_title = "A Book"
            processor.chapters = [{"title": "One"}]
            chapter = processor.create_chapter_template("<p>Text</p>", "", 0, "One")
        script = Path('epub_browser/assets/ai-canvas.js').read_text(encoding='utf-8')
        stylesheet = Path('epub_browser/assets/ai-canvas.css').read_text(encoding='utf-8')
        chat_script = Path('epub_browser/assets/ai-chat.js').read_text(encoding='utf-8')
        chat_stylesheet = Path('epub_browser/assets/ai-chat.css').read_text(encoding='utf-8')

        self.assertIn('data-ai-learning-canvas', chapter)
        self.assertIn('aria-label="AI reading"', chapter)
        self.assertIn('aria-pressed="false"', chapter)
        self.assertIn('data-i18n-aria-label="ai.chapterRead"', chapter)
        self.assertIn('data-ai-followup-drawer', chapter)
        self.assertIn('data-i18n-aria-label="ai.askChapter"', chapter)
        self.assertIn('data-ai-reading-hub', chapter)
        self.assertRegex(chapter, r'/assets/immutable/ai-reading-hub\.[0-9a-f]{12}\.css')
        self.assertRegex(chapter, r'/assets/immutable/ai-reading-hub\.[0-9a-f]{12}\.js')
        self.assertRegex(chapter, r'/assets/immutable/ai-chat\.[0-9a-f]{12}\.css')
        self.assertRegex(chapter, r'/assets/immutable/ai-chat\.[0-9a-f]{12}\.js')
        self.assertIn("content.annotations", script)
        self.assertIn("range.surroundContents(mark)", script)
        self.assertIn("job.progress_current || 0", script)
        self.assertIn("chapter: context.chapterIndex", script)
        self.assertNotIn("chapter: context.chapterIndex + 1", script)
        self.assertIn("new root.EventSource('/api/ai/events?job_id='", script)
        self.assertIn('function generationStatus(job, context)', script)
        self.assertIn("preparing_source: 'ai.stage.preparingSource'", script)
        self.assertIn("generating_core: 'ai.stage.generatingCore'", script)
        self.assertIn("grounding_source: 'ai.stage.groundingSource'", script)
        self.assertIn('.ai-canvas-mark', stylesheet)
        self.assertIn('ai-chapter-guide', script)
        self.assertIn('placeParagraphNote', script)
        self.assertIn('ai-paragraph-note-trigger', script)
        self.assertIn('ai-paragraph-popover-close', script)
        self.assertIn('ai-guide-map-modal', script)
        self.assertIn('ai-guide-map-dialog', script)
        self.assertIn('ai.chapterOverview', script)
        self.assertNotIn("t('ai.chapterSummary')", script)
        self.assertNotIn('ai-guide-map-heading', script)
        self.assertNotIn('ai-chapter-overview-book-title', script)
        self.assertIn('ai-chapter-overview-layout', script)
        self.assertIn('ai-chapter-summary-beats', script)
        self.assertIn('syncReaderTypography', script)
        self.assertIn('function applyMapTheme(', script)
        self.assertIn('function enableMapViewport(', script)
        self.assertIn("transform = 'translate('", script)
        panel_script = Path('epub_browser/assets/ai-reading.js').read_text(encoding='utf-8')
        self.assertIn('function generationStatus(job, context)', panel_script)
        self.assertIn("preparing_source: 'ai.stage.preparingSource'", panel_script)
        self.assertIn("generating_core: 'ai.stage.generatingCore'", panel_script)
        self.assertIn("grounding_source: 'ai.stage.groundingSource'", panel_script)
        self.assertIn('content.chapter_summary', panel_script)
        self.assertIn('key_elements', panel_script)
        chapter_script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        self.assertIn("epub:reader-typography-change", chapter_script)
        self.assertIn('ai-guide-map-close', script)
        self.assertIn("panel.setAttribute('role', 'dialog')", script)
        self.assertIn("panel.setAttribute('aria-modal', 'true')", script)
        self.assertIn('ai-guide-map-trigger', script)
        self.assertIn('ai-chapter-reflection', script)
        self.assertIn("data-ai-canvas-color', mark.getAttribute", script)
        self.assertIn('diagram_mermaid', script)
        self.assertIn("['mindmap'", script)
        self.assertIn('requestedResultId()', script)
        self.assertIn('item.book_id !== context.bookId', script)
        self.assertIn('current_template_version', script)
        self.assertIn('.ai-paragraph-note-trigger', stylesheet)
        self.assertIn('.ai-paragraph-popover-close', stylesheet)
        self.assertIn('.dark-mode .ai-paragraph-popover .ai-native-sticky', stylesheet)
        self.assertIn('--ai-canvas-note-wash: var(--card-bg', stylesheet)
        self.assertIn('.ai-guide-map-modal', stylesheet)
        self.assertIn('.ai-guide-map-dialog', stylesheet)
        self.assertIn('--ai-map-node-fill', stylesheet)
        self.assertIn('.section-root', stylesheet)
        self.assertIn('.dark-mode .ai-map-viewport svg.ai-map-themed .mindmap-node:not(.section-root)', stylesheet)
        self.assertIn('foreignObject *', stylesheet)
        self.assertIn('.ai-chapter-reflection', stylesheet)
        self.assertIn('.ai-canvas-status { position: fixed;', stylesheet)
        self.assertIn("classList.toggle('is-active'", script)
        self.assertIn("setAttribute('aria-pressed'", script)
        self.assertIn("document.body.classList.contains('pagination-mode')", script)
        self.assertIn("ai.unavailableInPagination", script)
        self.assertIn("appendKicker(", script)
        self.assertNotIn("trigger.addEventListener('mouseenter', open)", script)
        self.assertNotIn("mapTrigger.addEventListener('mouseenter', openMap)", script)
        self.assertIn('[data-ai-learning-canvas].is-active', stylesheet)
        self.assertIn('linear-gradient(105deg', stylesheet)
        self.assertNotIn('ai-reading-artifact-surface', script)
        self.assertIn("'/api/ai/books/'", chat_script)
        self.assertIn("{ number: Number(turn.chapter_index) }", chat_script)
        self.assertNotIn("turn.chapter_index) + 1", chat_script)
        self.assertIn("[data-ai-book-chat]", chat_script)
        self.assertIn("'book_overview'", chat_script)
        self.assertIn("new root.EventSource('/api/ai/events?chat_id='", chat_script)
        self.assertIn("context_mode", chat_script)
        self.assertIn("chapterContext(button)", chat_script)
        self.assertIn("function chapterScope(value)", chat_script)
        self.assertIn("function drawerScope(value)", chat_script)
        self.assertIn("ai.askScope", chat_script)
        self.assertIn("ai.chatScope", chat_script)
        self.assertIn("ai_reading_required", chat_script)
        self.assertIn('root.EpubBrowserAIRich.render', chat_script)
        self.assertIn('root.EpubBrowserAIRich.renderMarkdown', chat_script)
        self.assertNotIn('function renderMarkdown(parent, source)', chat_script)
        self.assertIn('ai.chatNoReadingTitle', chat_script)
        self.assertIn("'/api/ai/status'", chat_script)
        self.assertIn("ai_disabled", chat_script)
        self.assertIn('.ai-chat-panel', chat_stylesheet)
        self.assertIn('var(--card-bg', chat_stylesheet)
        self.assertIn('var(--button-bg', chat_stylesheet)
        self.assertIn('body.ai-chat-open:not(.pagination-mode) .container', chat_stylesheet)

        Path(processor.web_dir).mkdir(parents=True, exist_ok=True)
        processor.create_index_page()
        book_page = Path(processor.web_dir, 'index.html').read_text(encoding='utf-8')
        self.assertIn('data-ai-reading-hub', book_page)
        self.assertIn('data-ai-book-chat', book_page)
        self.assertIn('data-ai-reading-indicators', book_page)
        self.assertRegex(book_page, r'data-chapter-index(?:="|=)0')
        self.assertRegex(book_page, r'/assets/immutable/ai-reading-hub\.[0-9a-f]{12}\.js')
        book_script = Path('epub_browser/assets/book.js').read_text(encoding='utf-8')
        self.assertIn("/api/books/" + "' + encodeURIComponent(book_hash) + '/metadata", book_script)
        self.assertIn('renderEffectiveBookTags', book_script)
        self.assertIn("titleWithSync.insertBefore(syncTag, aiBadge.nextSibling)", book_script)
        self.assertIn("titleWithSync.insertBefore(syncTag, outlineLabels || null)", book_script)
        reading_hub_script = Path('epub_browser/assets/ai-reading-hub.js').read_text(encoding='utf-8')
        self.assertIn("function resultGroups(book)", reading_hub_script)
        self.assertIn("function resultTimestamp(result)", reading_hub_script)
        self.assertIn("group.results.sort(function(left, right)", reading_hub_script)
        self.assertIn("Number(left.result.chapter_index) - Number(right.result.chapter_index)", reading_hub_script)
        self.assertIn("{ number: index }", reading_hub_script)
        self.assertNotIn("{ number: index + 1 }", reading_hub_script)
        self.assertIn("function refreshChapterIndicators(node)", reading_hub_script)
        self.assertIn("epub-browser:chapter-toc-loaded", reading_hub_script)
        self.assertIn("method: 'DELETE'", reading_hub_script)
        self.assertIn("titleGroup.insertBefore(badge, syncTag || null)", reading_hub_script)
        self.assertIn("state.back.hidden = !Boolean(state.bookId);", reading_hub_script)
        self.assertIn("?ai_result=' + encodeURIComponent(result.id)", reading_hub_script)
        self.assertIn("ai.libraryGeneratedAt", reading_hub_script)
        chapter_stylesheet = Path('epub_browser/assets/chapter.css').read_text(encoding='utf-8')
        self.assertIn("#bookHomeTocList .toc-item > a > .chapter-title-with-sync > .chapter-title", chapter_stylesheet)
        self.assertIn("requestedResultId()", script)
        self.assertIn("'/api/ai/results/' + encodeURIComponent(requested)", script)
        self.assertNotIn('ai-learning-hub', book_page)
        self.assertNotIn('ai-chat.html', book_page)
        self.assertFalse(Path(processor.web_dir, 'ai-chat.html').exists())

    def test_ai_reading_entry_points_hidden_when_disabled(self):
        # When AI reading is disabled, no AI entry point should appear anywhere in
        # the reader chrome: desktop toolbar (AI reading / Ask AI), mobile toolbar
        # buttons, the floating TOC "AI readings" nav, and reading indicators.
        # Guards issue #24.
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor(
                "book.epub", directory, deployment_mode="server"
            )
            processor.book_title = "A Book"
            processor.chapters = [{"title": "One"}]
            processor.toc = []
            processor.ai_reading_enabled = False
            chapter = processor.create_chapter_template("<p>Text</p>", "", 0, "One")
        ai_markers = [
            'data-ai-reading-hub',
            'data-ai-learning-canvas',
            'data-ai-followup-drawer',
            'data-ai-reading-indicators',
        ]
        for marker in ai_markers:
            self.assertNotIn(marker, chapter)
        # Non-AI content must remain intact.
        self.assertIn('<p>Text</p>', chapter)

    def test_library_shell_hides_ai_navigation_when_disabled(self):
        # The library home (global nav bar) is a different renderer from the
        # per-book processor above. It must not show the AI readings entry point
        # (or load the AI feature script) when AI reading is disabled.
        # Guards issue #24.
        from epub_browser.branding import Branding
        from epub_browser.urls import SiteURLs
        import types
        assets = types.SimpleNamespace(
            url_for=lambda name: "/assets/" + name,
            assets={},
            branding=Branding(),
        )
        enabled = render_library_shell(
            [], assets, SiteURLs(), deployment_mode="server", ai_reading_enabled=True
        )
        self.assertIn("data-ai-reading-hub", enabled)
        self.assertIn("ai-feature-loader.js", enabled)
        self.assertIn("data-reading-insights", enabled)
        disabled = render_library_shell(
            [], assets, SiteURLs(), deployment_mode="server", ai_reading_enabled=False
        )
        self.assertNotIn("data-ai-reading-hub", disabled)
        self.assertNotIn("ai-feature-loader.js", disabled)
        self.assertNotIn('data-i18n="ai.library"', disabled)
        # Reading insights is independent of AI reading and must stay visible.
        self.assertIn("data-reading-insights", disabled)

    def test_server_reader_defers_rich_renderer_assets_until_they_are_needed(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor('book.epub', directory, deployment_mode='server')
            processor.book_title = 'A Book'
            processor.chapters = [{'title': 'One'}]
            chapter = processor.create_chapter_template('<p>Text</p>', '', 0, 'One')

        self.assertIn('window.EpubBrowserFeatureAssets=', chapter)
        self.assertNotIn('src="/assets/vendor/katex/katex.min.js"', chapter)
        self.assertNotIn('src="/assets/vendor/mermaid/mermaid.min.js"', chapter)
        self.assertNotIn('href="/assets/vendor/katex/katex.min.css"', chapter)
        self.assertNotIn('src="/assets/ai-canvas.js"', chapter)
        self.assertNotIn('src="/assets/ai-chat.js"', chapter)
        self.assertNotIn('src="/assets/ai-reading-hub.js"', chapter)
        self.assertIn('"aiCanvas":', chapter)
        self.assertIn('"aiChat":', chapter)
        self.assertIn('"aiReadingHub":', chapter)
        self.assertIn('"markdownIt":', chapter)
        self.assertIn('/assets/immutable/ai-feature-loader.', chapter)
        self.assertIn('function ensureRenderer(language)', Path('epub_browser/assets/ai-rich-text.js').read_text(encoding='utf-8'))
        self.assertIn("return load('markdownIt').then", Path('epub_browser/assets/ai-feature-loader.js').read_text(encoding='utf-8'))

    def test_ai_chat_uses_one_context_badge_across_book_and_chapter_pages(self):
        script = Path('epub_browser/assets/ai-chat.js').read_text(encoding='utf-8')
        stylesheet = Path('epub_browser/assets/ai-chat.css').read_text(encoding='utf-8')

        self.assertIn("buttons = document.querySelectorAll('[data-ai-followup-drawer]')", script)
        self.assertIn("bookButtons = document.querySelectorAll('[data-ai-book-chat]')", script)
        self.assertIn('function turnScopeLabel(turn)', script)
        self.assertIn("if (context.bookContext) return turnUsesBook ? '' : chapterLabel(turn);", script)
        self.assertIn("Number(turn.chapter_index) === Number(context.chapterIndex) ? ''", script)
        self.assertIn('scope.textContent = chapterScope(context)', script)
        self.assertIn("empty.setAttribute('data-ai-chat-empty', '')", script)
        self.assertIn("thread.querySelector('[data-ai-chat-empty]')", script)
        self.assertIn("return title ? t('ai.chapterScope'", script)
        self.assertNotIn('hasMeaningfulTitle', script)
        self.assertIn('function renderEmptyState()', script)
        self.assertIn("'ai.chatSuggestionExplain'", script)
        self.assertIn("'ai.chatSuggestionChallenge'", script)
        self.assertIn("'ai.chatSuggestionConnect'", script)
        self.assertIn("'ai.chatSuggestionSummarize'", script)
        self.assertIn("'ai.chatSuggestionNotice'", script)
        self.assertIn('input.value = suggestion.textContent', script)
        self.assertNotIn("empty.appendChild(el('h3'", script)
        self.assertIn('input.rows = 1', script)
        self.assertNotIn("composerMain.appendChild(scope)", script)
        self.assertNotIn("body.appendChild(el('p', 'ai-chat-description'", script)
        self.assertIn('.ai-chat-private-badge, .ai-chat-scope', stylesheet)
        self.assertIn('.ai-chat-message-assistant { margin-right: 0;', stylesheet)
        self.assertIn('body.ai-chat-open:not(.ai-chat-fullscreen) .app-nav', stylesheet)
        self.assertIn('@media (min-width: 1280px)', stylesheet)
        self.assertIn('.ai-chat-header { min-height: 68px;', stylesheet)
        self.assertIn('body.ai-chat-fullscreen .ai-chat-panel { width: 100vw; height: 100dvh;', stylesheet)
        self.assertIn('.ai-chat-icon-button { width: 44px; height: 44px; padding: 0; border: 0; border-radius: 10px;', stylesheet)
        self.assertIn('.ai-chat-composer textarea { display: block; width: 100%; height: 48px;', stylesheet)
        self.assertIn('.ai-chat-send { min-width: 74px; height: 48px;', stylesheet)
        self.assertIn('.ai-chat-suggestions { margin-top: 16px; display: grid; grid-template-columns: minmax(0, 1fr);', stylesheet)
        self.assertIn('.ai-chat-suggestion { width: 100%; min-height: 38px;', stylesheet)
        self.assertIn('function syncQuestionNavigator()', script)
        self.assertIn("questionNav = el('nav', 'ai-chat-question-nav')", script)
        self.assertIn("conversation.classList.toggle('ai-chat-conversation-has-nav', turns.length >= 2)", script)
        self.assertIn("thread.addEventListener('scroll', scheduleActiveQuestion, { passive: true })", script)
        self.assertIn('.ai-chat-conversation.ai-chat-conversation-has-nav { grid-template-columns: 20px minmax(0, 1fr);', stylesheet)
        self.assertIn('.ai-chat-conversation { min-height: 0; flex: 1; display: grid; grid-template-columns: minmax(0, 1fr); direction: ltr;', stylesheet)
        self.assertIn('[dir="rtl"] .ai-chat-thread { direction: rtl; }', stylesheet)
        self.assertIn('.ai-chat-question-nav::-webkit-scrollbar, .ai-chat-thread::-webkit-scrollbar', stylesheet)
        self.assertIn('scrollbar-width: none;', stylesheet)
        self.assertNotIn('scrollbar-gutter: stable;', stylesheet)

    def test_chapter_optional_scripts_do_not_block_html_parsing(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor('book.epub', directory)
            processor.book_title = 'A Book'
            processor.chapters = [{'title': 'One'}]
            chapter = processor.create_chapter_template('<p>Text</p>', '', 0, 'One')

        for logical_path in (
            'vendor/glightbox/glightbox.min.js',
            'lightbox-adapter.js',
            'vendor/web-highlighter/web-highlighter.min.js',
            'vendor/sortablejs/sortable.min.js',
        ):
            directory, _, filename = logical_path.rpartition('/')
            stem = filename.rsplit('.', 1)[0]
            immutable_stem = (directory + '/' if directory else '') + stem
            self.assertRegex(
                chapter,
                r'<script src="/assets/immutable/'
                + re.escape(immutable_stem)
                + r'\.[0-9a-f]{12}\.js" defer></script>',
            )

    def test_chapter_exposes_highlight_assets_without_loading_them(self):
        for chapter in (self._chapter_html(), self._server_chapter_html()):
            self.assertRegex(chapter, r'data-highlight-script="[^"]+/highlight\.min\.[0-9a-f]{12}\.js"')
            self.assertNotRegex(chapter, r'(?:src|href)="[^"]*/vendor/highlight/')

    def test_reader_scroll_visual_updates_are_coalesced_per_animation_frame(self):
        script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')

        self.assertIn('function scheduleProgressUpdate()', script)
        self.assertIn('function scheduleScrollToTopVisibility()', script)
        self.assertIn('function scheduleMobileControlsVisibility()', script)
        self.assertIn("window.addEventListener('scroll', scheduleProgressUpdate, { passive: true });", script)
        self.assertIn("window.addEventListener('scroll', scheduleScrollToTopVisibility, { passive: true });", script)
        self.assertIn("window.addEventListener('scroll', scheduleMobileControlsVisibility, { passive: true });", script)

    def test_solid_icon_font_swaps_instead_of_blocking_reader_text(self):
        theme = Path('epub_browser/assets/theme.css').read_text(encoding='utf-8')

        self.assertIn('font-family: "EPUB Browser Icons"', theme)
        self.assertIn('font-display: swap', theme)
        self.assertIn('.fas, .fa-solid', theme)

        chapter_script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        annotation_script = Path('epub_browser/assets/annotation-hub.js').read_text(encoding='utf-8')
        self.assertNotIn('nextIdx + 1', chapter_script)
        self.assertNotIn('prevIdx + 1', chapter_script)
        self.assertNotIn('{ number: index + 1 }', annotation_script)
        self.assertIn('epub-browser:chapter-toc-loaded', chapter_script)
        self.assertIn("item.kind === 'section'", chapter_script)
        self.assertIn('var currentVisibleChapter = visibleChapterIndex;', chapter_script)

    def test_ssg_reader_surfaces_do_not_ship_server_only_ai_reading(self):
        forbidden = (
            'data-ai-reading-hub', 'data-ai-learning-canvas',
            'data-ai-followup-drawer', 'data-ai-reading-indicators',
            'ai-canvas', 'ai-chat', 'ai-reading-hub', 'ai-rich-text',
            'katex', 'mermaid',
        )
        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            for marker in forbidden:
                self.assertNotIn(marker, html)

        with tempfile.TemporaryDirectory() as directory:
            library = EPUBLibrary(directory)
            self.assertFalse(any(
                logical_path.startswith((
                    'ai-', 'vendor/katex/', 'vendor/markdown-it/', 'vendor/mermaid/',
                ))
                for logical_path in library.asset_manifest.assets
            ))

    def test_server_book_home_contains_review_hook_but_ssg_book_home_does_not(self):
        server_index = self._server_book_html()
        ssg_index = self._book_html()

        self.assertIn('data-book-reviews', server_index)
        self.assertIn('/assets/immutable/book-reviews.', server_index)
        self.assertNotIn('data-book-reviews', ssg_index)
        self.assertNotIn('book-reviews.', ssg_index)

    def test_private_review_surface_has_accessible_feedback_and_mobile_reflow(self):
        server_index = self._server_book_html()
        review_script = Path('epub_browser/assets/book-reviews.js').read_text(encoding='utf-8')
        review_styles = Path('epub_browser/assets/book-reviews.css').read_text(encoding='utf-8')
        self.assertRegex(server_index, r'<section\b[^>]*\bdata-book-reviews\b[^>]*\bdata-book-id=')
        self.assertIn('data-book-review-display', server_index)
        self.assertRegex(server_index, r'data-i18n=(?:["\'])?bookReviews\.write')
        self.assertRegex(server_index, r'data-i18n-aria-label=(?:["\'])?bookReviews\.write')
        self.assertNotIn('aria-labelledby=book-review-dialog-title', server_index)
        self.assertNotIn("var heading = documentTarget.createElement('h2')", review_script)
        self.assertIn("dialog.setAttribute('aria-label', translate('bookReviews.write'))", review_script)
        self.assertIn("translate('bookReviews.ratingRequired')", review_script)
        self.assertIn("ratingField.setAttribute('aria-describedby'", review_script)
        self.assertIn("ratingError.setAttribute('role', 'alert')", review_script)
        self.assertIn("legend.className = 'book-review-visually-hidden'", review_script)
        self.assertIn("reviewLabel.className = 'book-review-visually-hidden'", review_script)
        self.assertIn('.concat(view.ratingOptions || [])', review_script)
        self.assertIn('--book-review-danger-foreground', review_styles)
        self.assertIn('--book-review-star: #9a6700', review_styles)
        self.assertIn('.book-info-card:has(~ .book-review-display:not([hidden]))', review_styles)
        self.assertNotIn('placeDisplayAfterBookInfo', review_script)
        self.assertIn('.book-review-display-rating > [aria-hidden="true"]', review_styles)
        self.assertIn('.book-review-header { position: absolute;', review_styles)
        self.assertIn('.book-review-form { display: grid; gap: 12px; margin-top: 0; }', review_styles)
        self.assertNotIn('book-review-status[data-state="success"]', review_styles)
        self.assertIn('.book-review-star-option[aria-checked="true"] { color: var(--book-review-star); }', review_styles)
        self.assertIn('.dark-mode .book-reviews', review_styles)
        self.assertIn('box-sizing: border-box;', review_styles)
        self.assertIn('max-width: 100%;', review_styles)
        self.assertIn("option.type = 'button'", review_script)
        self.assertIn("setAttribute('aria-checked'", review_script)
        self.assertIn('book-review-display-copy.is-collapsed', review_styles)
        self.assertIn('book-review-display', review_styles)
        self.assertIn('.book-review-visually-hidden', review_styles)
        self.assertRegex(review_styles, r'@media \(max-width: 768px\)\s*\{\s*\.book-review-display\s*\{\s*margin: 0;')

    def test_server_review_initial_data_is_runtime_only_and_escaped(self):
        with tempfile.TemporaryDirectory() as directory:
            processor = EPUBProcessor('book.epub', directory, deployment_mode='server')
            processor.book_title = 'A Book'
            processor.chapters = [{'title': 'One'}]
            AssetPublisher(Path('epub_browser/assets'), directory).publish()
            server_index = processor.create_index_page(
                write=False,
                initial_book_review={'rating': 4, 'review_text': '<private review>'},
            )
            ssg_processor = EPUBProcessor('book.epub', directory, deployment_mode='ssg')
            ssg_processor.book_title = 'A Book'
            ssg_processor.chapters = [{'title': 'One'}]
            ssg_index = ssg_processor.create_index_page(
                write=False,
                initial_book_review={'rating': 4, 'review_text': '<private review>'},
            )

        self.assertIn('data-book-review-initial', server_index)
        self.assertIn('&lt;private review&gt;', server_index)
        self.assertIn('\\u003cprivate review\\u003e', server_index)
        self.assertNotIn('book-review-display-private', server_index)
        self.assertNotIn('Only visible to your account', server_index)
        self.assertNotIn('data-book-review-initial', ssg_index)
        self.assertNotIn('private review', ssg_index)

    def test_server_chapter_contains_reading_session_context_but_ssg_does_not(self):
        server_chapter = self._server_chapter_html()
        ssg_chapter = self._chapter_html()

        self.assertIn('data-reading-session', server_chapter)
        self.assertIn('/assets/immutable/reading-sessions.', server_chapter)
        self.assertNotIn('data-reading-session', ssg_chapter)
        self.assertNotIn('reading-sessions.', ssg_chapter)

        chapter_script = Path('epub_browser/assets/chapter.js').read_text(encoding='utf-8')
        self.assertIn("new CustomEvent('epub-browser:chapter-change'", chapter_script)
        self.assertGreaterEqual(chapter_script.count('announceReadingSessionChapter('), 4)

    def test_vocabulary_navigation_is_between_annotations_and_insights_in_server_mode(self):
        for html in (self._server_html(), self._server_book_html(), self._server_chapter_html()):
            self.assertRegex(html, r"(?s)data-annotation-hub.*data-vocabulary.*data-reading-insights")
            self.assertRegex(html, r"vocabulary\.[0-9a-f]{12}\.js")
        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            self.assertNotIn("data-vocabulary", html)
            self.assertNotRegex(html, r"/vocabulary\.[0-9a-f]{12}\.(?:css|js)")

    def test_reading_insights_is_a_server_only_modal_feature(self):
        server_library = self._server_html()
        server_book = self._server_book_html()
        server_chapter = self._server_chapter_html()
        for html in (server_library, server_book, server_chapter):
            self.assertIn('data-reading-insights', html)
            self.assertRegex(html, r'aria-haspopup=(?:["\'])?dialog')
            self.assertIn('fa-chart-column', html)
            self.assertNotIn('href="/reading-insights"', html)
        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            self.assertNotIn('data-reading-insights', html)
            self.assertNotIn('reading-insights.', html)

        insights_script = Path('epub_browser/assets/reading-insights.js').read_text(encoding='utf-8')
        insights_styles = Path('epub_browser/assets/reading-insights.css').read_text(encoding='utf-8')
        self.assertIn("setAttribute('aria-modal', 'true')", insights_script)
        self.assertIn("event.key === 'Escape'", insights_script)
        self.assertIn('reading-insights-modal', insights_styles)
        self.assertIn('background: var(--button-bg);', insights_styles)
        self.assertIn('color: var(--button-text);', insights_styles)
        self.assertIn('.reading-insights-day-button[aria-pressed="true"] .reading-insights-day-name', insights_styles)
        self.assertNotIn('#3148b7', insights_styles)
        self.assertNotIn('.dark-mode .reading-insights-periods button[aria-pressed="true"]', insights_styles)

    def test_library_and_chapter_link_the_shared_loading_stylesheet(self):
        self.assertRegex(self._library_html(), r'/assets/immutable/loading\.[0-9a-f]{12}\.css')
        self.assertRegex(self._chapter_html(), r'/assets/immutable/loading\.[0-9a-f]{12}\.css')

    def test_bookshelf_templates_localize_labels_without_translating_business_values(self):
        for html in (self._library_html(), self._book_html(), self._chapter_html()):
            self.assertRegex(html, r'data-i18n=(?:["\'])?bookshelf\.addGroup')
            self.assertRegex(html, r'data-i18n=(?:["\'])?bookshelf\.addBook')
            self.assertRegex(html, r'data-i18n=(?:["\'])?bookshelf\.export')
            self.assertRegex(html, r'data-i18n=(?:["\'])?bookshelf\.import')
            self.assertNotIn('id="syncShelfBtn"', html)
            self.assertNotIn('bookshelfTagFilter', html)
            self.assertNotIn('groupTagFilter', html)

    def test_bookshelf_script_routes_user_messages_through_i18n(self):
        script = Path('epub_browser/assets/bookshelf.js').read_text(encoding='utf-8')

        self.assertNotRegex(script, r"showNotification\(\s*['\"]")
        self.assertNotRegex(script, r"confirm\(\s*['\"]")
        self.assertIn("i18n.t('bookshelf.currentStats'", script)

    def test_bookshelf_renders_adversarial_group_and_book_metadata_as_text(self):
        script = Path('epub_browser/assets/bookshelf.js').read_text(encoding='utf-8')

        self.assertIn('titleElement.textContent = group.name;', script)
        self.assertIn('titleElement.textContent = bookInfo.title;', script)
        self.assertIn('authorElement.textContent = bookInfo.author;', script)
        self.assertIn('name.textContent = book.title;', script)
        self.assertIn('pathItem.textContent = name;', script)
        self.assertNotRegex(
            script,
            r'innerHTML\s*=\s*[\s\S]{0,300}(?:group\.name|bookInfo\.(?:title|author))',
        )
