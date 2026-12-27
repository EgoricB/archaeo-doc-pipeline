"""Regression checks for the local archive snapshot and its derived metadata."""

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

from catalog import build


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = build.records()

    def test_published_data_reproduces_the_source(self):
        raw = build.read(build.ROOT / "data/reports_catalog.csv")
        public = build.read(build.CSV)
        self.assertEqual(len(raw), 372)
        self.assertEqual([build.clean(r["code"]) for r in raw], [r["code"] for r in self.rows])
        self.assertEqual(len({r["document"] for r in self.rows}), len(raw))
        self.assertEqual(
            public, [{k: "" if v is None else str(v) for k, v in row.items()} for row in self.rows]
        )
        self.assertEqual(build.REPORT.read_text(encoding="utf-8"), build.analysis(self.rows))

    def test_links_use_filenames_and_download_order(self):
        urls = (build.ROOT / "data/report_urls.txt").read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(len(urls), len(self.rows))
        differences = 0
        for row in self.rows:
            link = urlsplit(row["pdf_url"])
            self.assertEqual(link.scheme, "https")
            self.assertEqual(link.hostname, "archaeolog.ru")
            self.assertEqual(unquote(Path(link.path).stem), row["filename"])
            prefix, name = row["document"].split("_", 1)
            differences += int(prefix) != row["serial"]
            self.assertEqual(name, row["filename"].replace(" ", "_"))
            self.assertEqual(unquote(urlsplit(urls[int(prefix) - 1]).path), unquote(link.path))
        self.assertEqual(differences, 19)

    def test_ambiguous_or_missing_links_fail(self):
        url = "https://archaeolog.ru/media/reports/file%202.pdf"
        with self.assertRaises(ValueError):
            build.by_filename([url, url.replace("%20", " ")])
        with patch.object(build, "by_filename", return_value={}):
            with self.assertRaisesRegex(ValueError, "Нет ссылки"):
                build.records()

    def test_distinguish_multiyear_and_missing_values(self):
        dates = Counter(r["year_group"] for r in self.rows)
        self.assertEqual(dates[build.MULTI], 19)
        self.assertEqual(dates[build.UNKNOWN], 1)
        self.assertEqual(build.date_group("1941, 1947"), build.MULTI)
        self.assertEqual(build.date_group("1948-1949"), build.MULTI)
        counted = [r["pagescount"] for r in self.rows if r["pagescount"] is not None]
        self.assertEqual((len(counted), sum(counted)), (370, 18543))
        self.assertGreater(min(counted), 0)
        self.assertEqual(sum(r["author_count"] for r in self.rows), 377)
        self.assertEqual(build.authors("А,  Б, А"), ["А", "Б"])

    def test_pilot_and_review_use_pdf_numbers(self):
        reviewed = [r for r in self.rows if r["review_pages"]]
        pilot = [r for r in self.rows if r["pilot_pdf_pages"] is not None]
        self.assertEqual((len(reviewed), len(pilot)), (30, 12))
        self.assertEqual(sum(r["pilot_pdf_pages"] for r in pilot), 404)
        self.assertEqual(sum(r["pagescount"] for r in pilot), 245)
        self.assertEqual(sum(r["pagescount"] >= 100 for r in reviewed), 1)

    def test_offline_version_embeds_all_rows_and_no_external_assets(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            offline = root / "site.html"
            with (
                patch.object(build, "CSV", root / "reports.csv"),
                patch.object(build, "REPORT", root / "catalog.md"),
            ):
                build.build(offline)
            html = offline.read_text(encoding="utf-8")
            rows, _ = json.JSONDecoder().raw_decode(html.split("window.offlineRows=", 1)[1])
            self.assertEqual(rows, self.rows)
            self.assertNotIn('"bibliography/index.html', html)
            self.assertIn("https://egoricb.github.io/archaeo-doc-pipeline/bibliography/", html)
            self.assertNotIn("<script src=", html)
            self.assertNotIn('href="ocr/', html)
            self.assertIn('href="https://egoricb.github.io/archaeo-doc-pipeline/ocr/"', html)
            self.assertNotIn('href="case-135/', html)
            for path in ("case-135/", "case-135/burial-95.html"):
                self.assertIn(f'href="https://egoricb.github.io/archaeo-doc-pipeline/{path}"', html)
            self.assertNotIn('<link rel="stylesheet"', html)
