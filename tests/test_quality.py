import csv
import importlib.util
import json
import sqlite3
import unittest
from pathlib import Path

from experiments.quality import evaluate as q
from experiments.quality import render_chart


class MetricsTests(unittest.TestCase):
    def test_audit_prefers_frozen_text_when_available(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        self.assertEqual(q.audit_source(db), "corpus_index")
        db.execute("CREATE VIEW corpus_at_audit_v1 AS SELECT 1")
        self.assertEqual(q.audit_source(db), "corpus_at_audit_v1")

    def test_case_135_public_counts(self):
        site = Path(__file__).resolve().parents[1] / "dar-site"
        with (site / "data/case-135.csv").open(encoding="utf-8-sig", newline="") as stream:
            data = list(csv.DictReader(stream, delimiter=";"))
        self.assertEqual(len(data), 120)
        expected = {(str(p), method, kind)
                    for p in (6, 9, 19, 33, 41, 46, 56, 61, 68, 79)
                    for method in ("old_body", "new_body", "tesseract_text", "pp_text")
                    for kind in ("char", "word", "number")}
        page = (site / "ocr/index.html").read_text(encoding="utf-8")
        self.assertIn('href="../data/case-135.csv"', page)
        for r in data:
            self.assertEqual(set(r), {"pdf_page", "version", "unit", "reference_count",
                                      "substitutions", "insertions", "deletions", "edits"})
            expected.remove((r["pdf_page"], r["version"], r["unit"]))
            self.assertGreater(int(r["reference_count"]), 0)
            self.assertEqual(int(r["edits"]), sum(int(r[k]) for k in
                             ("substitutions", "insertions", "deletions")))
        self.assertFalse(expected)
        for version in ("old_body", "new_body"):
            for unit in ("char", "word", "number"):
                subset = [r for r in data if r["version"] == version and r["unit"] == unit]
                edits = sum(int(r["edits"]) for r in subset)
                total = sum(int(r["reference_count"]) for r in subset)
                label = f"{100 * edits / total:.2f}".replace(".", ",")
                counts = f"{edits:,} / {total:,}".replace(",", " ")
                self.assertIn(f"{label} %<small>{counts}</small>", page)

    def test_normalization(self):
        self.assertEqual(q.normalized("Ёж. Го-\r\n род № 12Б, 1,02"),
                         ["еж", "город", "12", "б", "1", "02"])

    @unittest.skipUnless(importlib.util.find_spec("rapidfuzz"), "full OCR evaluation needs RapidFuzz")
    def test_whole_page_and_abstention(self):
        out = q.measurements("лист 3", None)
        self.assertEqual(out["word"]["delete"], 2)
        self.assertEqual(out["char"]["delete"], 5)
        self.assertEqual(q.measurements("слово", "слово слово")["word"]["ins"], 1)
        self.assertEqual(q.measurements("12", "13")["number"]["sub"], 1)
        self.assertEqual(q.measurements("до-м", "дом")["char"]["delete"], 0)
        with self.assertRaises(ValueError):
            q.measurements("...", "abc")

    def test_pooled_denominator(self):
        a = {"n": 1, "sub": 1, "ins": 1, "delete": 0}
        b = dict(a, n=9, sub=0, ins=0)
        self.assertEqual(q.pooled([{"counts": {"word": x}} for x in (a, b)], "word")["rate"], .2)

    def test_missing_is_false_negative_only(self):
        t, b, i = q.LABELS
        res = q.labels_summary([(t, t), (b, b), (i, i), (t, None)])
        self.assertEqual(res["coverage"], .75)
        self.assertEqual(res["all"]["micro"]["precision"], 1)
        self.assertEqual(res["all"]["micro"]["recall"], .75)
        self.assertAlmostEqual(res["all"]["macro_f1"], (2/3 + 2)/3)
        self.assertEqual(res["kappa_paired"], 1)
        self.assertEqual(res["answered"]["micro"]["f1"], 1)
        empty = q.labels_summary([(x, None) for x in q.LABELS])
        self.assertIsNone(empty["answered"])
        self.assertEqual(empty["all"]["macro_f1"], 0)
        with self.assertRaises(ValueError):
            q.labels_summary([(t, "unknown")])

    def test_agreement(self):
        self.assertIsNone(q.kappa([("x", "x")]))
        self.assertIsNone(q.alpha_nominal([("x", "x")]))
        self.assertEqual(q.kappa([("a", "b"), ("b", "a")]), -1)
        self.assertEqual(q.alpha_nominal([("a", "b"), ("b", "a")]), -.5)
        units = [("a", "b", "a"), ("b", "b", None), (None, None, "c")]
        self.assertAlmostEqual(q.alpha_nominal(units), 1/3)

    def test_published_results(self):
        home = Path(q.__file__).parent
        data = json.loads((home / "counts.json").read_bytes())
        with (home.parent/"ocr_pages"/"strips.csv").open(encoding="utf-8-sig", newline="") as f:
            result = q.summarize(data, list(csv.DictReader(f)))
        self.assertEqual(json.loads(q.as_json(result)), json.loads((home/"summary.json").read_bytes()))
        self.assertEqual(result["types"]["all"]["matrix"], [[16, 0, 1, 3], [1, 2, 0, 0], [2, 0, 8, 7]])
        self.assertEqual(result["ocr"]["all"]["corpus_text"]["char"]["errors"], 739)
        self.assertEqual(result["earlier_pilot"]["complete"], 60)

    def test_site_chart_matches_published_results(self):
        page = render_chart.PAGE.read_text(encoding="utf-8")
        self.assertEqual(render_chart.updated_page(page), page)
        plot = page.split(render_chart.START)[1].split(render_chart.END)[0]
        self.assertEqual(plot.count('class="plot"'), 3)
        self.assertEqual(plot.count('--rate:'), 27)
        self.assertIn('739 правок</span> 6,17 %', plot)
        self.assertIn('49 правок</span> 21,68 %', plot)
        self.assertLess(page.index(render_chart.END), page.index('id="pilot"'))
        self.assertIn('id="group"', page.split('id="pilot"')[1])
