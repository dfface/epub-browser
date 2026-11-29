import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from epub_browser.asset_publisher import AssetPublisher
from epub_browser.library import EPUBLibrary
from epub_browser.site import LibraryBook, publish_library_shell
from epub_browser.urls import SiteURLs


class SitePublicationTests(unittest.TestCase):
    def test_custom_brand_description_is_shared_by_ssg_server_and_manifests(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = AssetPublisher(Path("epub_browser/assets"), root).publish(site_name='My <Reader>')
            for mode in ('ssg', 'server'):
                publish_library_shell(root, (), assets, SiteURLs(), deployment_mode=mode)
                html = (root / 'index.html').read_text(encoding='utf-8')
                self.assertIn('My &lt;Reader&gt; - A web-based personal reader', html)
                self.assertNotIn('library-overview-kicker', html)
            manifest = json.loads((root / 'assets/manifest.zh-CN.json').read_text(encoding='utf-8'))
            self.assertEqual(manifest['description'], 'My <Reader> - 基于网页的私人阅读器')

    def test_publish_library_shell_writes_sorted_metadata_and_base_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            urls = SiteURLs("/reader/")
            assets = AssetPublisher(
                Path("epub_browser/assets"),
                root,
                urls=urls,
            ).publish()
            books = [
                LibraryBook(
                    "b",
                    "Beta",
                    ("B",),
                    (),
                    "/book/b/resources/cover.jpg",
                ),
                LibraryBook("a", "Alpha", ("A",), ("tag",), None),
            ]

            publish_library_shell(root, books, assets, urls)

            payload = json.loads(
                (root / "book-metadata.json").read_text(encoding="utf-8")
            )
            html = (root / "index.html").read_text(encoding="utf-8")

        self.assertEqual([item["hash"] for item in payload], ["a", "b"])
        self.assertEqual(payload[1]["cover"], "/reader/book/b/resources/cover.jpg")
        self.assertRegex(html, r"/reader/assets/immutable/library\.[0-9a-f]{12}\.js")
        self.assertNotIn("function addBasePath", html)
        self.assertIn("window.initScriptLibrary()", html)
        self.assertIn('id="libraryBookCount\"', html)
        self.assertIn('id="libraryTagCount\"', html)
        self.assertIn('id="librarySearch"', html)
        self.assertRegex(
            html,
            r"window\.EpubBrowserBasePath=(?:[\"'`])/reader/(?:[\"'`])",
        )
        self.assertRegex(html, r"window\.EpubBrowserMode=(?:[\"'`])ssg(?:[\"'`])")

    def test_server_library_shell_bootstraps_server_data_clients(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = AssetPublisher(Path("epub_browser/assets"), root).publish()

            publish_library_shell(
                root,
                (),
                assets,
                SiteURLs(),
                deployment_mode="server",
            )

            html = (root / "index.html").read_text(encoding="utf-8")

        self.assertRegex(html, r"window\.EpubBrowserMode=(?:[\"'`])server(?:[\"'`])")
        self.assertIn('id="libraryBookCount\"', html)
        self.assertIn('id="libraryTagCount\"', html)
        self.assertIn('id="libraryProgress\"', html)
        self.assertIn('library-progress', html)
        self.assertIn('data-progress-close', html)
        self.assertRegex(html, r'data-progress-close[^>]*disabled')
        self.assertRegex(html, r'data-progress-close[^>]*hidden')
        self.assertIn('window.EpubLibraryProgress.start(window)', html)
        self.assertIn('id="recentReading"', html)
        self.assertIn('data-recent-reading-list', html)
        self.assertIn('window.EpubRecentReading.start(window)', html)
        self.assertRegex(html, r'/assets/immutable/recent-reading\.[0-9a-f]{12}\.css')
        self.assertRegex(html, r'/assets/immutable/recent-reading\.[0-9a-f]{12}\.js')
        # The rail is persistent content, so it sits above the transient
        # library-update banner and its position never moves when the banner
        # appears or is dismissed.
        self.assertLess(html.index('id="libraryHeading"'), html.index('id="recentReading"'))
        self.assertLess(html.index('id="recentReading"'), html.index('id="libraryProgress"'))
        self.assertLess(
            html.index('window.EpubRecentReading.start(window)'),
            html.index('window.initScriptLibrary()'),
        )
        self.assertIn(
            'window.EpubBrowserCacheBoundary.start(startLibraryClients)',
            html,
        )
        self.assertIn('id="accountMenu\"', html)
        self.assertIn('id="accountPanel\"', html)
        self.assertIn('id="adminMenu\"', html)
        self.assertIn('id="adminPanel\"', html)
        self.assertIn('id="adminSectionNav\"', html)
        self.assertIn('data-admin-section="overview"', html)
        self.assertIn('data-admin-section="users"', html)
        self.assertIn('data-admin-section="ai-configuration"', html)
        self.assertIn('data-admin-section="ai-permissions"', html)
        self.assertIn('data-admin-section="ai-jobs"', html)
        self.assertIn('data-admin-section="tags"', html)
        self.assertIn('data-admin-section="books"', html)
        self.assertIn('id="adminOverviewSection\"', html)
        account_surface = html[
            html.index('id="accountPanel"'):html.index('id="adminPanel"')
        ]
        self.assertNotIn('id="adminUserForm\"', account_surface)
        self.assertNotIn('id="loginCard\"', html)
        self.assertNotIn('id="exportShelfBtn\"', html)
        self.assertNotIn('id="importShelfBtn\"', html)
        self.assertNotIn('id="syncShelfBtn\"', html)
        self.assertRegex(html, r'/assets/immutable/auth\.[0-9a-f]{12}\.js')
        self.assertRegex(html, r'/assets/immutable/account\.[0-9a-f]{12}\.css')
        self.assertRegex(html, r'/assets/immutable/notification\.[0-9a-f]{12}\.js')
        self.assertRegex(html, r'/assets/immutable/notification\.[0-9a-f]{12}\.css')
        self.assertNotIn('id="associationCard\"', html)
        self.assertNotIn('id="adminIdentitiesSection\"', html)
        self.assertIn('id="adminAiJobsStatus\"', html)
        self.assertIn('id="adminAiJobsPageSize\"', html)
        self.assertIn('id="adminAiJobsRefresh\"', html)
        self.assertIn('id="adminAiJobsBody\"', html)
        self.assertIn('id="adminAiJobsPagination\"', html)
        self.assertIn('id="adminAiJobsLive\"', html)
        self.assertIn('id="adminAiConnectionStatus\"', html)
        self.assertIn('data-i18n="admin.ai.connection"', html)
        self.assertIn('data-i18n="admin.ai.execution"', html)
        self.assertIn('data-i18n="admin.ai.memberDefaults"', html)
        self.assertIn('data-i18n="admin.ai.dailyLimit"', html)
        self.assertIn(
            'AI reading tasks each authorized member may start per day', html,
        )
        self.assertIn('id="adminUserSubmit\"', html)
        self.assertIn('id="adminAiSettingsSubmit\"', html)
        self.assertIn('id="adminAiTagSubmit\"', html)
        self.assertIn('id="adminBookSearch\"', html)
        self.assertIn('id="adminBookVisibilityFilter\"', html)
        self.assertIn('id="adminBookTagFilter\"', html)
        self.assertIn('id="adminBookSort\"', html)
        self.assertIn('id="adminBookPageSize\"', html)
        self.assertIn('id="adminBookRefresh\"', html)
        self.assertIn('id="adminBookList\"', html)
        self.assertIn('id="adminBookLegacyList\"', html)
        self.assertIn('id="adminBookPagination\"', html)
        self.assertIn('id="adminBookLive\"', html)
        self.assertIn('id="adminBookClearFilters\"', html)
        self.assertIn('id="adminBookBulkActions\"', html)
        self.assertIn('id="adminBookSelectPage\"', html)
        self.assertIn('id="adminBookBulkRestrict\"', html)
        self.assertIn('id="adminBookBulkMembers\"', html)
        self.assertIn('id="adminBookBulkGrant\"', html)
        self.assertRegex(html, r'<table\b[^>]*class=(?:["\'])?account-admin-table')
        self.assertIn('<thead>', html)
        self.assertRegex(html, r'<tbody\b[^>]*id=(?:["\'])?adminAiJobsBody')
        self.assertRegex(
            html,
            r'<p\b(?=[^>]*id=(?:["\'])?adminAiJobsLive)(?=[^>]*aria-live=(?:["\'])?polite)',
        )
        self.assertRegex(html, r'<input\b(?=[^>]*id=(?:["\'])?adminBookSearch)(?=[^>]*type=(?:["\'])?search)')
        self.assertRegex(html, r'<div\b(?=[^>]*id=(?:["\'])?adminBookTableSurface)(?=[^>]*hidden)')
        self.assertRegex(html, r'<tbody\b[^>]*id=(?:["\'])?adminBookList')
        self.assertRegex(html, r'<ul\b[^>]*id=(?:["\'])?adminBookLegacyList')
        self.assertRegex(html, r'<nav\b[^>]*id=(?:["\'])?adminBookPagination')
        self.assertRegex(
            html,
            r'<p\b(?=[^>]*id=(?:["\'])?adminBookLive)(?=[^>]*aria-live=(?:["\'])?polite)',
        )

    def test_static_library_shell_omits_server_progress_panel_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = AssetPublisher(Path("epub_browser/assets"), root).publish()
            publish_library_shell(root, (), assets, SiteURLs())
            html = (root / "index.html").read_text(encoding="utf-8")

        self.assertNotIn('id="libraryProgress\"', html)
        self.assertNotIn('library-progress', html)
        self.assertNotIn('id="recentReading\"', html)
        self.assertNotIn('recent-reading', html)
        self.assertNotIn('EpubRecentReading', html)
        self.assertNotIn('id="loginCard\"', html)
        self.assertNotIn('adminAiJobsStatus', html)
        self.assertNotIn('adminAiJobsPageSize', html)
        self.assertNotIn('adminAiJobsRefresh', html)
        self.assertNotIn('adminAiJobsBody', html)
        self.assertNotIn('adminAiJobsPagination', html)
        self.assertNotIn('adminAiJobsLive', html)
        self.assertNotIn('adminBookSearch', html)
        self.assertNotIn('adminBookVisibilityFilter', html)
        self.assertNotIn('adminBookTagFilter', html)
        self.assertNotIn('adminBookSort', html)
        self.assertNotIn('adminBookPageSize', html)
        self.assertNotIn('adminBookRefresh', html)
        self.assertNotIn('adminBookList', html)
        self.assertNotIn('adminBookLegacyList', html)
        self.assertNotIn('adminBookPagination', html)
        self.assertNotIn('adminBookLive', html)
        self.assertNotRegex(html, r'/assets/immutable/account\.[0-9a-f]{12}\.css')
        self.assertRegex(html, r'/assets/immutable/notification\.[0-9a-f]{12}\.js')
        self.assertIn('id="exportShelfBtn\"', html)
        self.assertIn('id="importShelfBtn\"', html)
        self.assertNotIn('id="syncShelfBtn\"', html)

    def test_publish_library_shell_atomically_replaces_both_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = AssetPublisher(Path("epub_browser/assets"), root).publish()
            (root / "index.html").write_text("old", encoding="utf-8")
            (root / "book-metadata.json").write_text("old", encoding="utf-8")

            publish_library_shell(root, (), assets, SiteURLs())

            self.assertNotEqual((root / "index.html").read_text(encoding="utf-8"), "old")
            self.assertEqual(
                json.loads((root / "book-metadata.json").read_text(encoding="utf-8")),
                [],
            )
            self.assertEqual(list(root.glob("*.tmp")), [])

    def test_compatibility_library_is_quiet_by_default(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                EPUBLibrary(directory)

        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")

    def test_failed_compatibility_conversion_is_quiet_without_log(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "invalid.epub"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("mimetype", "application/epub+zip")
            library = EPUBLibrary(root / "output")

            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                converted, _ = library.add_book(str(source))

        self.assertFalse(converted)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
