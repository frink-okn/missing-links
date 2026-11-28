"""The views: index, clickable matrix, and one page per record (Issue #3)."""
from __future__ import annotations

import copy
import io
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from html.parser import HTMLParser
from pathlib import Path

from _util import RECORDS, ROOT, SNAP, load_record

import build_views as bv


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.hrefs.extend(v for k, v in attrs if k == "href")


def hrefs(path: Path) -> list[str]:
    p = Links()
    p.feed(path.read_text(encoding="utf-8"))
    return p.hrefs


class BuildViews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        with redirect_stdout(io.StringIO()):
            assert bv.main(["--out", str(cls.out)]) == 0
        cls.ids = [p.stem for p in RECORDS]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_one_page_per_record(self):
        pages = sorted(p.stem for p in (self.out / "records").glob("*.html"))
        self.assertEqual(pages, sorted(self.ids))

    def test_matrix_cells_link_to_record_pages(self):
        links = [h for h in hrefs(self.out / "matrix.html") if h.startswith("records/")]
        self.assertEqual({h[len("records/"):-len(".html")] for h in links}, set(self.ids))
        # Each two-graph record appears in two cells, (a, b) and (b, a).
        self.assertEqual(len(links), 2 * len(self.ids))

    def test_index_links_to_record_pages(self):
        links = {h for h in hrefs(self.out / "index.html") if h.startswith("records/")}
        self.assertEqual(links, {f"records/{i}.html" for i in self.ids})

    def test_every_local_link_resolves(self):
        for page in [self.out / "index.html", self.out / "matrix.html", *(self.out / "records").glob("*.html")]:
            for h in hrefs(page):
                if h.startswith(("http://", "https://")):
                    continue
                self.assertTrue((page.parent / h).resolve().is_file(), f"{page.name}: broken link {h}")

    def test_record_page_shows_the_crosswalk_evidence(self):
        html = (self.out / "records" / "states-geoconnex-sockg.html").read_text(encoding="utf-8")
        for text in ("What the crosswalks and the connection map say", "missing from catalog",
                     "known_non_join (single_graph_inherited)", "raw exact 0, canonical 18",
                     "state_FIPS:01: found+found", "https://geoconnex.us/ref/states/", "v0.0.10"):
            self.assertIn(text, html)
        # The cited query is shown inline.
        self.assertIn("gnis-ld.org/lod/gnis/ontology/state", html)

    def test_cataloged_page_shows_entry_details(self):
        html = (self.out / "records" / "states-geoconnex-spatialkg.html").read_text(encoding="utf-8")
        self.assertIn("L3-state-fips-geoconnex-spatialkg", html)
        self.assertIn("verified count 51", html)
        self.assertIn("geoconnex.us/ref/states/{FIPS2}", html)

    def test_matrix_shows_findings(self):
        html = (self.out / "matrix.html").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"missing from catalog", html)), 2 * 3)


class Escaping(unittest.TestCase):
    def test_record_text_is_escaped(self):
        r = copy.deepcopy(load_record("states-geoconnex-sockg"))
        r["title"] = "<script>alert(1)</script>"
        r["notes"] = "a & b <b>"
        r["_file"] = "records/x.yaml"
        html = bv.build_record(r, SNAP, ROOT, bv.REPO_URL)
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("a &amp; b &lt;b&gt;", html)
        m = bv.build_matrix([r])
        self.assertNotIn("<script>alert", m)


class StalePages(unittest.TestCase):
    def test_stale_record_page_is_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "records").mkdir()
            stale = out / "records" / "old-record.html"
            stale.write_text("old", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                bv.main(["--out", str(out)])
            self.assertFalse(stale.exists())


if __name__ == "__main__":
    unittest.main()
