import csv
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments/ocr_pages"


def rows(name):
    with (EXP / name).open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src))


class ExperimentTests(unittest.TestCase):
    def test_strips(self):
        strips = rows("strips.csv")
        self.assertEqual(len({(r["document"], r["page"]) for r in strips}), 100)
        self.assertEqual(sum(r["arbitrated"] == "1" for r in strips), 13)
        for m in rows("metrics.csv"):
            values = [int(r[m["method"] + "_edits"]) for r in strips if r["subset"] == "readable"]
            self.assertEqual(len(values), int(m["n"]))
            self.assertEqual(sum(values), int(m["edits"]))
            self.assertEqual(values.count(0), int(m["exact"]))

    def test_full_pages(self):
        pages = rows("pages.csv")
        self.assertFalse(
            {r["pdf_sha256"] for r in pages} & {r["sha256"] for r in rows("sample.csv")}
        )
        self.assertEqual(len(pages), 27)
        for method, total in [("draft", 1212), ("direct", 90), ("hybrid", 112)]:
            group = [r for r in pages if r["method"] == method]
            self.assertEqual(len({(r["serial"], r["page"]) for r in group}), 9)
            self.assertEqual(sum(int(r["control_chars"]) for r in group), 5725)
            self.assertEqual(sum(int(r["edits"]) for r in group), total)

    def test_resume_and_repair(self):
        try:
            from pipeline import corpus_ocr as ocr
        except ModuleNotFoundError as e:
            if e.name in ("pypdfium2", "requests"):
                self.skipTest("optional corpus dependencies")
            raise
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf = root / "doc.pdf"
            pdf.write_bytes(b"test")
            record = dict(
                document="doc", sha256=ocr.sha(pdf), pages=2, url="https://example.org/a.pdf"
            )
            with (
                patch.object(ocr.pdfium, "PdfDocument") as fake,
                patch.object(ocr, "run_page") as run,
            ):
                fake.return_value.__enter__.return_value.__len__.return_value = 2
                run.side_effect = [("1947 г.", 300), ("", 300), ("1947 г.", 300)]
                self.assertEqual(ocr.work(root, root, record), (2, []))
                ocr.work(root, root, record)
                self.assertEqual(run.call_count, 2)
                (root / "doc/ocr_text/page_0001.txt").write_text("bad", encoding="utf8")
                ocr.work(root, root, record)
                self.assertEqual(run.call_count, 3)
                progress = json.loads((root / "doc/progress.json").read_text())
                self.assertEqual(progress["empty"], 1)
                self.assertEqual(progress["processed"], 2)
