"""Small local fixtures. The OCR executable and archive downloads are not required."""

import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import run_pipeline as pipeline
from pipeline import run_ocr
from pipeline.layout import analyze_layout


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pdf = self.root / "field report.pdf"
        self.pdf.touch()
        self.out = self.root / "results"
        self.doc = self.out / "field_report"

    def test_binary_ink_and_white_background(self):
        path = self.root / "image.png"
        image = Image.new("L", (40, 40), 255)
        image.save(path)
        self.assertEqual(analyze_layout(path)["text_density"], 0)
        image.paste(0, (0, 0, 20, 40))
        image.save(path)
        layout = analyze_layout(path)
        self.assertEqual(layout["text_density"], 0.5)
        self.assertEqual(layout["page_type"], "dense_text")

    def test_collisions_rejected_before_render(self):
        for other in ("sub/field report.pdf", "field_report.pdf", "FIELD REPORT.pdf"):
            with self.subTest(other=other), self.assertRaises(ValueError):
                pipeline.document_paths([self.pdf, self.root / other], self.out)
        self.assertFalse(self.out.exists())

    def test_ocr_missing_output_is_an_error(self):
        with (
            patch.object(run_ocr, "TESSERACT_EXE", Path(sys.executable)),
            patch("pipeline.run_ocr.subprocess.run") as process,
        ):
            process.return_value.returncode = 0
            result = run_ocr.run_tesseract(self.pdf, self.root / "missing")
        self.assertFalse(result["ocr_available"])
        self.assertTrue(result["ocr_error"])

    def process(self, texts):
        def pages(*args):
            for page_id in range(1, len(texts) + 1):
                row = {
                    "source": str(self.pdf),
                    "page_id": page_id,
                    "image_path": "",
                    "render_dpi": 300,
                }
                yield row, Image.new("L", (40, 40), 255)

        def ocr(image, base):
            text = texts[int(base.stem.split("_")[1]) - 1]
            if text is None:
                return {"ocr_available": False, "ocr_error": "OCR failed"}
            path = base.with_suffix(".txt")
            path.write_text(text, encoding="utf-8")
            return {"ocr_available": True, "ocr_text": text, "text_path": str(path)}

        with (
            patch.object(pipeline, "iter_pdf_pages", pages),
            patch.object(pipeline, "run_tesseract", ocr),
        ):
            return pipeline.run_job(self.pdf, self.doc)

    def test_one_pdf_counts_as_one_document(self):
        result = self.process(["яма 1947", "1948"])
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["pages"], 2)
        stats = json.loads((self.doc / "corpus_stats.json").read_text(encoding="utf-8"))
        self.assertEqual(stats["num_documents"], 1)
        cached = pipeline.cached_result(self.doc)
        self.assertEqual(cached["entities"], 3)
        self.assertEqual(cached["ocr_pages"], 2)

    def test_empty_recognition_is_distinct_from_ocr_error(self):
        result = self.process([""])
        self.assertEqual(result["status"], "success")
        self.assertEqual(pipeline.cached_result(self.doc)["entities"], 0)
        (self.doc / "entities.csv").write_text("\n")
        self.assertEqual(pipeline.cached_result(self.doc)["entities"], 0)

    def test_missing_ocr_file_invalidates_cache(self):
        self.process(["1947"])
        (self.doc / "ocr_text" / "page_0001.txt").rename(self.doc / "missing.txt")
        self.assertIsNone(pipeline.cached_result(self.doc))

    def test_ocr_failures_are_never_cached_as_success(self):
        for texts, status in [([None], "failed"), (["1947", None], "partial")]:
            with self.subTest(status=status):
                self.assertEqual(self.process(texts)["status"], status)
                self.assertIsNone(pipeline.cached_result(self.doc))

    def test_batch_summary_and_errors_after_partial_ocr(self):
        result = self.process(["1947", None])
        args = [
            "run_pipeline.py",
            "--input",
            str(self.root),
            "--output",
            str(self.out),
            "--workers",
            "1",
            "--skip-existing",
        ]
        with (
            patch.object(sys, "argv", args),
            patch.object(pipeline, "check_poppler"),
            patch.object(pipeline, "TESSERACT_EXE", Path(sys.executable)),
            patch.object(pipeline, "run_job", return_value=result),
            patch.object(pipeline, "init_worker"),
            redirect_stdout(io.StringIO()),
            self.assertRaises(SystemExit) as exc,
        ):
            pipeline.main()
        self.assertEqual(exc.exception.code, 1)
        with (self.out / "batch_summary.csv").open(encoding="utf-8") as f:
            row = next(csv.DictReader(f))
            self.assertEqual((row["status"], row["ocr_pages"]), ("partial", "1"))
        with (self.out / "batch_errors.csv").open(encoding="utf-8") as f:
            self.assertIn("1 of 2", next(csv.DictReader(f))["error"])
