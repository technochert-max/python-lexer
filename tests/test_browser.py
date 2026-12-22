"""Регрессионные проверки HTML/CSS и визуализатора Qt Quick."""

import os
import random
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QApplication
from browser_ui import TextBrowserWindow
from css_parser import parse_css, tokenize_css
from css_styles import RuleIndex, compute_style, media_matches
from html_parser import parse_html, extract_text
from html_view import Layout, prepare_page

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted((ROOT / "test_html").glob("*.html")) + [
    ROOT / "example.html", ROOT / "test_page.html"
]


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_parser_and_cascade(self):
        tree = parse_html(
            '<!DOCTYPE html><html><body><div class="outer">'
            '<span data-k="one" style="color: green">A &amp; B</span>'
            '</div></body></html>'
        )
        self.assertIn("A & B", extract_text(tree))
        self.assertEqual(tree.children[0].kind, "doctype")
        html = tree.children[1]
        body = html.children[0]
        outer = body.children[0]
        span = outer.children[0]
        css = '.outer > span[data-k="one"] {color: red !important}'
        self.assertTrue(list(tokenize_css(css)))
        rules = RuleIndex(parse_css(css))
        style = compute_style((html, body, outer, span), {"font-size": 16}, rules)
        self.assertEqual(style["color"], "red")
        self.assertTrue(media_matches("(max-width: 700px)", 500, 650))
        self.assertFalse(media_matches("(max-width: 700px)", 900, 650))

    def test_layout_repeat_measurements(self):
        doc = parse_html('<html><body><div style="display:flex">'
                         '<div><span>Long text</span></div><div>second</div>'
                         '</div></body></html>')
        page, _ = prepare_page(doc, ROOT / "test_page.html")
        layout = Layout({}, (900, 650))
        width = 888
        minimum = layout.minimum(page, width)
        preferred = layout.preferred(page, width)
        self.assertEqual(minimum, layout.minimum(page, width))
        self.assertEqual(preferred, layout.preferred(page, width))
        self.assertGreater(layout.block(page, 0, 0, width), 0)

    def test_grid_auto_fit_minmax(self):
        doc = parse_html(
            '<html><body><div style="display:grid;'
            'grid-template-columns:repeat(auto-fit,minmax(100px,1fr))">'
            '<div>A</div><div>B</div><div>C</div></div></body></html>'
        )
        page, _ = prepare_page(doc, ROOT / "example.html")
        layout = Layout({}, (900, 650))
        self.assertGreater(layout.block(page, 0, 0, 888), 0)

    def test_open_examples_and_resize(self):
        window = TextBrowserWindow()
        try:
            window.show()
            self.app.processEvents()
            for file in PAGES:
                with self.subTest(file=file.name):
                    with patch("browser_ui.QFileDialog.getOpenFileName", return_value=(str(file), "")), \
                            patch("browser_ui._image", return_value=QImage()):
                        window.open_file()
                        window.page_view.pool.waitForDone()
                        self.app.processEvents()
                    self.assertEqual(window.file_label.text(), str(file))
                    for width in (500, 900):
                        window.resize(width, 650)
                        self.app.processEvents()
                        window.page_view.reflow()
                    window.page_view.timer.stop()
        finally:
            window.close()

    def test_local_image_and_inline_svg(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            image = QImage(20, 10, QImage.Format.Format_ARGB32)
            image.fill(0xff336699)
            self.assertTrue(image.save(str(base / "picture.png")))
            file = base / "page.html"
            file.write_text(
                '<html><body><img src="picture.png">'
                '<svg width="20" height="10" viewBox="0 0 20 10">'
                '<rect width="20" height="10" fill="red"/></svg></body></html>',
                encoding="utf-8"
            )
            window = TextBrowserWindow()
            try:
                window.show()
                self.app.processEvents()
                with patch("browser_ui.QFileDialog.getOpenFileName", return_value=(str(file), "")):
                    window.open_file()
                    window.page_view.pool.waitForDone()
                    self.app.processEvents()
                view = window.page_view
                self.assertIn((base / "picture.png").as_uri(), view.resources)
                self.assertTrue(any(key.startswith("inline-svg:") for key in view.resources))
                view.reflow()
                self.assertGreater(view.rootObject().property("pageHeight"), 0)
                view.timer.stop()
            finally:
                window.close()

    def test_scroll_index_matches_direct_scan(self):
        window = TextBrowserWindow()
        try:
            window.show()
            self.app.processEvents()
            root = window.page_view.rootObject()
            rng = random.Random(22)
            items = []
            for i in range(600):
                y = rng.randint(-900, 125000)
                h = 40000 if i % 29 == 0 else rng.randint(1, 400)
                item = dict(kind="box", x=i % 500, y=y, w=12, h=h,
                            color="#fff", stroke=0, edge="transparent", radius=0, index=i)
                if i % 113 == 0:
                    item["fixed"] = True
                if i % 97 == 0:
                    item.update(stick=0, anchor=y, stop=y + 500)
                items.append(item)
            root.setProperty("pageHeight", 180000.0)
            root.setProperty("items", items)
            for y in (0, 799, 800, 2300, 16000, 80000, 120000, 160000, 200, 0):
                with self.subTest(scroll=y):
                    root.setProperty("contentY", float(y))
                    self.app.processEvents()
                    band = root.property("band")
                    start = max(0, (band - 1) * 800)
                    end = (band + 2) * 800 + root.height()
                    expected = [item["index"] for item in items
                                if item.get("fixed") or "stick" in item
                                or (item["y"] < end and item["y"] + item["h"] >= start)]
                    actual = root.property("visibleItems").toVariant()
                    self.assertEqual([item["index"] for item in actual], expected)
            root.setProperty("items", items[:2])
            self.assertTrue(all(i["index"] < 2 for i in root.property("visibleItems").toVariant()))
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
