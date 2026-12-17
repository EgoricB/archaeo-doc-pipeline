import hashlib
import json
import sqlite3
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from catalog import page_index
from catalog.build import CSV, SITE, read


class PublishedPages(unittest.TestCase):
    def test_numeric_snapshot_covers_catalog(self):
        index = json.loads((SITE / "data/page-index.json").read_text(encoding="utf-8"))
        self.assertEqual(set(index), {"docs", "snapshot"})
        docs = index["docs"]
        self.assertEqual(set(docs), {r["serial"] for r in read(CSV)})
        self.assertEqual(sum(d["count"] for d in docs.values()), 22118)
        for sid, doc in docs.items():
            with self.subTest(serial=sid):
                self.assertEqual(set(doc), {"count", "duplicate", "pages"})
                self.assertEqual(doc["count"], len(doc["pages"]))
                if doc["duplicate"]:
                    self.assertFalse(doc["count"])
                    self.assertGreater(docs[str(doc["duplicate"])]["count"], 0)
                for kind, length, flags in doc["pages"]:
                    self.assertIn(kind, range(4))
                    self.assertIsInstance(length, int)
                    self.assertGreaterEqual(length, 0)
                    self.assertIn(flags, range(8))

    def test_final_text_coverage_by_type(self):
        docs = json.loads((SITE / "data/page-index.json").read_text(encoding="utf-8"))["docs"]
        pages = [page for doc in docs.values() for page in doc["pages"]]
        self.assertEqual(sum(bool(d["count"]) for d in docs.values()), 370)
        self.assertEqual(
            Counter((kind, length > 0) for kind, length, _ in pages),
            {(0, False): 2, (1, True): 13030, (2, True): 2341,
             (3, True): 5319, (3, False): 1426},
        )
        self.assertEqual(sum(length for _, length, _ in pages), 20673252)
        self.assertEqual(len(docs["135"]["pages"]), 83)
        self.assertTrue(all(flags & 1 for _, _, flags in docs["135"]["pages"]))
        self.assertEqual(
            {sid: doc["duplicate"] for sid, doc in docs.items() if doc["duplicate"]},
            {"88": 87, "205": 204},
        )


class ExportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "dar.sqlite"
        self.out = self.db.with_suffix(".json")
        db = sqlite3.connect(self.db)
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE provenance(name, value);
            INSERT INTO provenance VALUES ('ner_v1', '{"created_at":"2026-12-16T12:10:57+03:00"}');
            CREATE TABLE reports(serial, document, pdf_pages, duplicate_of);
            INSERT INTO reports VALUES (1, 'sample', 1, NULL);
            CREATE TABLE page_index(page_id, serial, pdf_page, flags, codex_text, characters);
            INSERT INTO page_index VALUES (1, 1, 1, 'шум', 'Другое чтение', 105);
            CREATE TABLE corpus_ocr(page_id, body);
            INSERT INTO corpus_ocr VALUES (1, 'Текст');
            CREATE TABLE ner_pages(page_id, page_type, length_chars);
            INSERT INTO ner_pages VALUES (1, 'Текст', 5);
        """)
        self.connection = db
        catalog = patch.object(page_index, "read", return_value=[{"serial": 1, "document": "sample"}])
        catalog.start()
        self.addCleanup(catalog.stop)

    def test_only_final_lengths_and_flags_are_exported(self):
        page_index.export(self.db, self.out)
        self.assertEqual(json.loads(self.out.read_bytes()), {
            "snapshot": "2026-12-16T12:10:57+03:00",
            "docs": {"1": {"count": 1, "duplicate": None, "pages": [[1, 5, 3]]}},
        })

    def test_inconsistent_text_does_not_replace_index(self):
        self.connection.execute("UPDATE ner_pages SET length_chars = 7")
        self.connection.commit()
        self.out.write_bytes(b"previous")
        with self.assertRaisesRegex(ValueError, "length mismatch"):
            page_index.export(self.db, self.out)
        self.assertEqual(self.out.read_bytes(), b"previous")

    def test_revision_requires_a_matching_baseline_and_current_text(self):
        db = self.connection
        db.executescript("""
            ALTER TABLE ner_pages ADD COLUMN text_sha256;
            UPDATE page_index SET codex_text = NULL;
            UPDATE corpus_ocr SET body = 'Чтение';
            CREATE TABLE dar_visual_readings(page_id, recorded_at, old_body, old_hash, new_hash, new_body);
        """)
        old = hashlib.sha256("Текст".encode()).hexdigest()
        new = hashlib.sha256("Чтение".encode()).hexdigest()
        stamp = "2026-12-17T12:43:55+03:00"
        db.execute("UPDATE ner_pages SET text_sha256 = ?", (old,))
        db.execute("INSERT INTO dar_visual_readings VALUES (1, ?, 'Текст', ?, ?, 'Чтение')", (stamp, old, new))
        db.commit()
        page_index.export(self.db, self.out)
        index = json.loads(self.out.read_bytes())
        self.assertEqual(index["snapshot"], stamp)
        self.assertEqual(index["docs"]["1"]["pages"], [[1, 6, 3]])
        for query in ("UPDATE ner_pages SET text_sha256='wrong'",
                      "UPDATE ner_pages SET text_sha256=(SELECT old_hash FROM dar_visual_readings);"
                      "UPDATE corpus_ocr SET body='Чтениё'"):
            db.executescript(query)
            with self.assertRaisesRegex(ValueError, "Unverified"):
                page_index.export(self.db, self.out)
            self.assertEqual(json.loads(self.out.read_bytes()), index)

    def test_output_cannot_be_database(self):
        with self.assertRaisesRegex(ValueError, "overwrite"):
            page_index.export(self.db, self.db)
