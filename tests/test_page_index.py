import json
import unittest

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
                    self.assertGreaterEqual(length, -2)
                    self.assertIn(flags, range(8))
