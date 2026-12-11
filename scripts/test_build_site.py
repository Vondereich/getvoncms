"""Regression checks for the static Pages builder; no third-party packages needed."""
import json
from html.parser import HTMLParser
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from urllib.parse import urljoin, urlsplit
import xml.etree.ElementTree as ET

from build_site import ASSETS, PAGES, build, canonical_home_links, inline_bootstraps, inline_stylesheets, release_sitemap


class BuildSiteTests(unittest.TestCase):
    def test_roadmap_privacy_and_comparison_are_in_public_manifest(self):
        self.assertIn("roadmap.html", PAGES)
        self.assertIn("privacy.html", PAGES)
        self.assertIn("compare.html", PAGES)
        self.assertEqual(len(PAGES), len(set(PAGES)))

    def test_error_page_is_noindex_and_uses_safe_recovery_links(self):
        self.assertIn("404.html", ASSETS)
        self.assertNotIn("404.html", PAGES)
        source = Path(__file__).resolve().parent.parent

        class ErrorPage(HTMLParser):
            def __init__(self):
                super().__init__()
                self.links = []
                self.robots = ""

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag in ("a", "link") and attrs.get("href"):
                    self.links.append(attrs["href"])
                if tag == "meta" and attrs.get("name") == "robots":
                    self.robots = attrs.get("content", "")

        page = ErrorPage()
        page.feed((source / "404.html").read_text(encoding="utf-8"))
        self.assertIn("noindex", page.robots)
        self.assertGreaterEqual(len(page.links), 3)
        for href in page.links:
            for base in ("file:///C:/preview/404.html", "https://getvoncms.com/missing/nested/page"):
                with self.subTest(href=href, base=base):
                    resolved = urlsplit(urljoin(base, href))
                    self.assertEqual(resolved.scheme, "https")
                    self.assertEqual(resolved.netloc, "getvoncms.com")

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name).resolve()
        (self.root / "css").mkdir()
        (self.root / "upload/fonts").mkdir(parents=True)
        (self.root / "upload/fonts/test.woff2").write_bytes(b"wOF2")
        (self.root / "css/test.css").write_text(
            '@font-face { src: url("../upload/fonts/test.woff2"); }\nh1 { color: gold; }',
            encoding="utf-8",
        )

    def test_inline_preserves_markup_and_scripts(self):
        source = ('<!doctype html>\n<head><title>A &amp; B</title>\n'
                  '<link rel="stylesheet" href="css/test.css?v=1" />\n</head>'
                  '<body><h1>A &amp; B</h1><script>const sample = "<link>";</script></body>')
        result = inline_stylesheets(source, self.root)
        self.assertIn('url("upload/fonts/test.woff2")', result)
        self.assertIn('data-inline-source="css/test.css?v=1"', result)
        self.assertIn('<title>A &amp; B</title>', result)
        self.assertEqual(result[result.index("<body>"):], source[source.index("<body>"):])
        self.assertNotIn('rel="stylesheet"', result)

    def test_stylesheet_order_and_media_are_preserved(self):
        (self.root / "css/second.css").write_text("h1 { color: blue; }", encoding="utf-8")
        result = inline_stylesheets(
            '<link rel="stylesheet" href="css/test.css"><link rel="stylesheet" href="css/second.css" media="print">',
            self.root,
        )
        self.assertLess(result.index("color: gold"), result.index("color: blue"))
        self.assertIn('media="print"', result)

    def test_comments_are_not_treated_as_stylesheets(self):
        comment = '<!-- <link rel="stylesheet" href="missing.css"> -->'
        result = inline_stylesheets(comment + '<link rel="stylesheet" href="css/test.css">', self.root)
        self.assertTrue(result.startswith(comment))

    def test_only_opt_in_local_bootstraps_are_inlined_in_place(self):
        (self.root / "bootstrap.js").write_text('window.ready = "A & B";', encoding="utf-8")
        source = ('<!-- <script src="missing.js" data-inline></script> -->'
                  '<script src="bootstrap.js?v=1" data-inline></script>'
                  '<script src="deferred.js" defer></script><script>mount();</script>')
        result = inline_bootstraps(source, self.root)
        self.assertIn('<script data-inline-source="bootstrap.js?v=1">\nwindow.ready = "A & B";\n</script>', result)
        self.assertTrue(result.startswith('<!-- <script src="missing.js" data-inline></script> -->'))
        self.assertTrue(result.endswith('<script src="deferred.js" defer></script><script>mount();</script>'))
        self.assertEqual(inline_bootstraps(result, self.root), result)

    def test_inline_bootstraps_reject_unsafe_paths_attributes_and_content(self):
        for href in ("https://example.com/a.js", "//example.com/a.js", "/a.js", "../a.js", "missing.js"):
            with self.subTest(href=href), self.assertRaises(ValueError):
                inline_bootstraps(f'<script src="{href}" data-inline></script>', self.root)
        (self.root / "bootstrap.js").write_text('const bad = "</ScRiPt>";', encoding="utf-8")
        for attributes in ('src="bootstrap.js" data-inline', 'src="bootstrap.js" data-inline defer',
                           'src="bootstrap.js" data-inline onload="run()"', 'data-inline'):
            with self.subTest(attributes=attributes), self.assertRaises(ValueError):
                inline_bootstraps(f'<script {attributes}></script>', self.root)
        (self.root / "bootstrap.js").write_text('window.ready = true;', encoding="utf-8")
        with self.assertRaises(ValueError):
            inline_bootstraps('<script src="bootstrap.js" data-inline>run();</script>', self.root)
        with self.assertRaises(ValueError):
            inline_bootstraps('<script src="bootstrap.js" data-inline>', self.root)

    def test_hero_time_selection_and_lifecycle(self):
        workspace = Path(__file__).resolve().parent.parent
        checked = subprocess.run(["node", str(workspace / "scripts/test-hero-time.cjs")],
                                 capture_output=True, text=True, timeout=20)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertIn("Hero time checks passed", checked.stdout)

    def test_product_tab_panels_use_generic_wrappers_and_semantic_figures(self):
        class ProductMarkup(HTMLParser):
            def __init__(self):
                super().__init__()
                self.panels = []
                self.current = None
                self.tabs = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "a" and attrs.get("id", "").startswith("tab-"):
                    self.tabs.append((attrs["id"], attrs.get("href")))
                if "product-panel" in attrs.get("class", "").split():
                    self.current = {"tag": tag, "attrs": attrs, "figures": 0, "captions": 0, "images": 0}
                    self.panels.append(self.current)
                if self.current is not None:
                    for name, element in (("figures", "figure"), ("captions", "figcaption"), ("images", "img")):
                        self.current[name] += tag == element

            def handle_endtag(self, tag):
                if self.current is not None and tag == self.current["tag"]:
                    self.current = None

        page = ProductMarkup()
        page.feed((Path(__file__).resolve().parent.parent / "index.html").read_text(encoding="utf-8"))
        views = ("dashboard", "editor", "ai", "public")
        self.assertEqual(page.tabs, [(f"tab-{view}", f"#view-{view}") for view in views])
        self.assertEqual(len(page.panels), len(views))
        for panel, view in zip(page.panels, views):
            with self.subTest(view=view):
                self.assertEqual(panel["tag"], "div", "tabpanel requires a compatible generic wrapper")
                self.assertEqual(panel["attrs"]["id"], f"view-{view}")
                self.assertEqual(panel["attrs"]["data-view"], view)
                self.assertEqual((panel["figures"], panel["captions"], panel["images"]), (1, 1, 1))

    def test_home_links_keep_fragments_queries_and_attributes(self):
        source = ('<a href="index.html" class="brand">Home</a>'
                  '<a href="./index.html?from=nav&amp;view=all#product" aria-current="page">Product</a>')
        result = canonical_home_links(source)
        self.assertEqual(result, '<a href="/" class="brand">Home</a>'
                         '<a href="/?from=nav&amp;view=all#product" aria-current="page">Product</a>')
        self.assertEqual(canonical_home_links(result), result)

    def test_home_links_leave_other_urls_comments_and_scripts_unchanged(self):
        source = ('<a href="https://example.com/index.html">External</a>'
                  '<a href="//example.com/index.html">External</a>'
                  '<a href="docs.html#upgrade">Docs</a><a href="#faq">FAQ</a>'
                  '<a href="/">Home</a><a href="folder/index.html">Other directory</a>'
                  '<!-- <a href="index.html">Comment</a> -->'
                  '<script>const sample = \'<a href="index.html">\';</script>')
        self.assertEqual(canonical_home_links(source), source)

    def test_home_links_escape_attribute_values(self):
        source = '<a href="index.html" title="A &amp; &quot;B&quot;" download>Home</a>'
        self.assertEqual(canonical_home_links(source), '<a href="/" title="A &amp; &quot;B&quot;" download>Home</a>')

    def test_release_sitemap_uses_release_timestamp_without_backdating(self):
        sitemap = ('<?xml version="1.0"?>'
                   '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                   '<url><loc>https://getvoncms.com/</loc><lastmod>2026-11-16</lastmod></url>'
                   '<url><loc>https://getvoncms.com/whats-new.html</loc><lastmod>2026-11-06</lastmod></url>'
                   '</urlset>')
        def release_html(modified):
            return '<script type="application/ld+json">' + json.dumps({
                "@type": "WebPage", "url": "https://getvoncms.com/whats-new.html", "dateModified": modified,
            }) + '</script>'
        updated = release_sitemap(sitemap, release_html("2026-11-14T10:04:49Z"))
        entries = ET.fromstring(updated).findall("{*}url")
        self.assertEqual(entries[0].find("{*}lastmod").text, "2026-11-16")
        self.assertEqual(entries[1].find("{*}lastmod").text, "2026-11-14")
        self.assertEqual(release_sitemap(updated, release_html("2026-11-14T10:04:49Z")), updated)
        self.assertEqual(release_sitemap(updated, release_html("2026-11-08T10:00:00Z")), updated)

    def test_release_sitemap_preserves_existing_dates_without_metadata(self):
        sitemap = '<urlset><url><lastmod>2026-11-14</lastmod></url></urlset>'
        self.assertEqual(release_sitemap(sitemap, '<p>Checked-in release fallback</p>'), sitemap)

    def test_release_sitemap_updates_home_and_release_but_not_other_pages(self):
        sitemap = ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                   '<url><loc>https://getvoncms.com/</loc><lastmod>2026-11-16</lastmod></url>'
                   '<url><loc>https://getvoncms.com/whats-new.html</loc><lastmod>2026-11-14</lastmod></url>'
                   '<url><loc>https://getvoncms.com/docs.html</loc><lastmod>2026-11-10</lastmod></url>'
                   '</urlset>')
        html = '<script type="application/ld+json">' + json.dumps({
            "@type": "WebPage", "url": "https://getvoncms.com/whats-new.html",
            "dateModified": "2026-11-29T10:00:00Z",
        }) + '</script>'
        updated = ET.fromstring(release_sitemap(sitemap, html)).findall("{*}url")
        self.assertEqual([entry.find("{*}lastmod").text for entry in updated],
                         ["2026-11-29", "2026-11-29", "2026-11-10"])

    def test_release_sitemap_rejects_invalid_date_or_missing_entry(self):
        for modified in ("2026-02-30", "2026-11-14"):
            html = '<script type="application/ld+json">' + json.dumps({
                "@type": "WebPage", "url": "https://getvoncms.com/whats-new.html", "dateModified": modified,
            }) + '</script>'
            with self.subTest(modified=modified), self.assertRaises(ValueError):
                release_sitemap('<urlset />', html)

    def test_invalid_stylesheet_references_fail_closed(self):
        for href in ("https://example.com/style.css", "//example.com/style.css", "/css/test.css", "../outside.css", "missing.css"):
            with self.subTest(href=href), self.assertRaises(ValueError):
                inline_stylesheets(f'<link rel="stylesheet" href="{href}">', self.root)

    def test_missing_font_fails_closed(self):
        (self.root / "css/test.css").write_text('a { background: url("../upload/missing.png"); }')
        with self.assertRaises(ValueError):
            inline_stylesheets('<link rel="stylesheet" href="css/test.css">', self.root)

    def test_unsupported_css_fails_closed(self):
        for css in ('@import "other.css";', '</style><script>alert(1)</script>', 'a { background: url(image.png); }'):
            with self.subTest(css=css):
                (self.root / "css/test.css").write_text(css)
                with self.assertRaises(ValueError):
                    inline_stylesheets('<link rel="stylesheet" href="css/test.css">', self.root)

    def test_unsupported_attributes_fail_closed(self):
        with self.assertRaises(ValueError):
            inline_stylesheets('<link rel="stylesheet" href="css/test.css" onload="run()">', self.root)

    def test_build_copies_only_the_public_manifest(self):
        for name in PAGES:
            (self.root / name).write_text('<link rel="stylesheet" href="css/test.css"><body><a href="index.html#product">Publication</a></body>')
        for name in ASSETS:
            if name == "js":
                (self.root / name).mkdir()
                (self.root / name / "main.js").write_text("// Example")
            elif not (self.root / name).exists():
                (self.root / name).write_text("Example")
        (self.root / "js/hero.js").write_text("window.heroReady = true;", encoding="utf-8")
        with (self.root / "index.html").open("a", encoding="utf-8") as homepage:
            homepage.write('<script src="js/hero.js" data-inline></script>')
        (self.root / ".git").mkdir()
        (self.root / ".git/config").write_text("Not public")
        (self.root / "private.txt").write_text("Not public")
        output = self.root / "_site"
        build(self.root, output)
        self.assertEqual({p.name for p in output.iterdir()}, set(PAGES + ASSETS))
        self.assertTrue((output / "upload/fonts/test.woff2").is_file())
        self.assertNotIn('rel="stylesheet"', (output / "index.html").read_text())
        self.assertIn('data-inline-source="js/hero.js"', (output / "index.html").read_text())
        self.assertIn('window.heroReady = true;', (output / "index.html").read_text())
        self.assertIn('href="/#product"', (output / "docs.html").read_text())
        self.assertIn('href="index.html#product"', (self.root / "docs.html").read_text())
        with self.assertRaises(ValueError):
            build(self.root, output)

    def test_cannot_overwrite_source_or_assets(self):
        for output in (self.root, self.root.parent, self.root / "css/output", self.root / "upload/output"):
            with self.subTest(output=output), self.assertRaises(ValueError):
                build(self.root, output)


class ReleaseSyncTests(unittest.TestCase):
    def test_sync_renders_bold_download_links_using_published_assets(self):
        workspace = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            script = root / "scripts/sync-release-fallback.mjs"
            shutil.copy2(workspace / "scripts/sync-release-fallback.mjs", script)
            for name in ("index.html", "whats-new.html"):
                shutil.copy2(workspace / name, root / name)
            download = "https://github.com/Vondereich/VonCMS/releases/download/v.1.28.8/VonCMS_v1.28.8_Deploy.zip"
            release = {
                "tag_name": "v.1.28.8", "name": "VonCMS v1.28.8",
                "html_url": "https://github.com/Vondereich/VonCMS/releases/tag/v.1.28.8",
                "published_at": "2026-12-10T09:21:57Z",
                "body": "**[Deploy ZIP](" + download.replace("/v.1.28.8/", "/v1.28.8/") + ")**\n\n"
                        "**[Unsafe](javascript:alert)**\n\n**<script>alert</script>**",
                "assets": [{"name": "VonCMS_v1.28.8_Deploy.zip", "browser_download_url": download}],
            }
            loader = ('globalThis.fetch = async () => ({ok: true, json: async () => '
                      + json.dumps([release]) + '}); await import(' + json.dumps(script.as_uri()) + ');')
            synced = subprocess.run(["node", "--input-type=module", "-e", loader], capture_output=True, text=True, timeout=15)
            self.assertEqual(synced.returncode, 0, synced.stderr)
            self.assertIn("generated static release fallback for v1.28.8", synced.stdout)
            page = (root / "whats-new.html").read_text(encoding="utf-8")
            self.assertIn('<strong><a href="' + download + '" rel="noopener noreferrer">Deploy ZIP</a></strong>', page)
            self.assertNotIn("/download/v1.28.8/", page)
            self.assertNotIn('href="javascript:', page)
            self.assertIn("<strong>&lt;script&gt;alert&lt;/script&gt;</strong>", page)

    def test_sync_uses_release_dates_and_keeps_fallback_on_fetch_failure(self):
        workspace = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            script = root / "scripts/sync-release-fallback.mjs"
            shutil.copy2(workspace / "scripts/sync-release-fallback.mjs", script)
            for page in ("index.html", "whats-new.html"):
                shutil.copy2(workspace / page, root / page)
            release = {
                "draft": False, "prerelease": False, "tag_name": "v.1.28.3", "name": "VonCMS v1.28.3",
                "html_url": "https://github.com/Vondereich/VonCMS/releases/tag/v.1.28.3",
                "published_at": "2026-11-14T10:04:49Z", "updated_at": "2026-11-15T09:00:00Z",
                "body": "A publishing release with personal AI keys and targeted corrections.\n\n"
                        "## Updating\n\nAn up-to-date v1.28.2 installation needs no new migration.",
                "assets": [],
            }
            loader = ('globalThis.fetch = async () => ({ok: true, json: async () => '
                      + json.dumps([release]) + '}); await import(' + json.dumps(script.as_uri()) + ');')
            synced = subprocess.run(["node", "--input-type=module", "-e", loader], capture_output=True, text=True, timeout=15)
            self.assertEqual(synced.returncode, 0, synced.stderr)
            self.assertIn("generated static release fallback for v1.28.3", synced.stdout)
            page = (root / "whats-new.html").read_text(encoding="utf-8")
            self.assertIn('"dateModified": "2026-11-15T09:00:00.000Z"', page)
            self.assertIn('"softwareVersion": "1.28.3"', (root / "index.html").read_text(encoding="utf-8"))
            self.assertNotIn("data-release-summary", page)
            self.assertNotIn("The latest VonCMS release for publishers and journalists", page)
            self.assertEqual(page.count("A publishing release with personal AI keys and targeted corrections."), 1)
            self.assertEqual(page.count("An up-to-date v1.28.2 installation needs no new migration."), 1)
            self.assertLess(page.index("A publishing release with personal AI keys"), page.index("<h3>Updating</h3>"))
            failed_loader = ('globalThis.fetch = async () => { throw new Error("offline fixture"); }; await import('
                             + json.dumps(script.as_uri()) + ');')
            failed = subprocess.run(["node", "--input-type=module", "-e", failed_loader], capture_output=True, text=True, timeout=15)
            self.assertEqual(failed.returncode, 0, failed.stderr)
            self.assertIn("keeping checked-in release fallback", failed.stderr)
            self.assertEqual((root / "whats-new.html").read_text(encoding="utf-8"), page)


if __name__ == "__main__":
    unittest.main()
