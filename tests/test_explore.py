"""Consistency and publication boundaries of the public DAR indexes."""

from collections import Counter
import json
import unittest

from catalog.build import SITE


def load(path):
    return json.loads((SITE / path).read_bytes())


class PublicIndexes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = load("data/page-index.json")["docs"]
        cls.reports = load("explore/reports.json")
        cls.people = load("explore/people.json")
        cls.relations = load("explore/relations.json")
        cls.places = load("explore/places.json")

    def page(self, serial, page):
        self.assertIn(str(serial), self.reports)
        self.assertTrue(1 <= page <= self.docs[str(serial)]["count"], (serial, page))

    def test_only_unique_reports_and_catalog_fields(self):
        self.assertEqual(set(self.reports), {k for k, v in self.docs.items() if v["count"]})
        for row in self.reports.values():
            self.assertEqual(set(row), {"code", "title", "year", "parent_serial", "pdf_url"})
            self.assertTrue(row["pdf_url"].startswith("https://archaeolog.ru/media/reports/"))
            if row["parent_serial"]:
                self.assertIn(str(row["parent_serial"]), self.reports)

    def test_mentions_and_unresolved_names(self):
        self.assertEqual(set(self.people), {"profiles", "mentions"})
        profiles = self.people["profiles"]
        rows = self.people["mentions"]
        self.assertEqual((len(profiles), len(rows)), (1759, 8573))
        self.assertEqual(sum(r[0] is None for r in rows), 2142)
        self.assertEqual(set(profiles), {row[0] for row in rows if row[0]})
        for pid, name, serial, page, level, roles in rows:
            self.page(serial, page)
            self.assertEqual(pid is None, level == "открыто")
            self.assertLessEqual(len(name), 80)
            self.assertIsInstance(roles, list)

    def test_directed_pairs_and_evidence(self):
        self.assertEqual(Counter(e["kind"] for e in self.relations),
                         {"Руководство": 326, "Передача находок": 14, "Сообщение сведений": 4})
        keys = set()
        events = []
        for e in self.relations:
            self.assertEqual(set(e), {"kind", "source_key", "target_key", "source_name",
                                      "target_name", "source_id", "target_id", "events", "evidence_count"})
            keys.add((e["kind"], e["source_key"], e["target_key"]))
            for end in ("source", "target"):
                pid = e[end + "_id"]
                if pid:
                    self.assertIn(pid, self.people["profiles"])
                    self.assertEqual(pid, e[end + "_key"])
                else:
                    self.assertNotIn(e[end + "_key"], self.people["profiles"])
            self.assertTrue(e["events"])
            self.assertEqual(len(e["events"]), e["evidence_count"])
            for serial, page, basis in e["events"]:
                self.page(serial, page)
                self.assertIn(basis, {"Именное свидетельство", "Состав и роли"})
                events.append(serial)
        self.assertEqual((len(keys), len(events), len(set(events))), (344, 385, 64))

    def test_map_sources_and_reference_points(self):
        self.assertEqual(set(self.places), {"frame", "objects"})
        objects = self.places["objects"]
        self.assertEqual(Counter(o["scope"] for o in objects), {"Указатель дел": 330, "Упоминания": 255})
        sites = [o for o in objects if o["site_type"] and o["scope"] == "Указатель дел"]
        self.assertEqual(Counter(o["position"] for o in sites), {
            "Памятник или комплекс": 37, "Расчётная точка": 8, "Внешний ориентир": 24, "Нет координат": 1})
        for o in objects:
            if o["position"] == "Внешний ориентир":
                self.assertIsNone(o["latitude"])
                self.assertIsNotNone(o["anchor_lat"])
            for r in o["reports"] + o["examples"]:
                self.assertIn(str(r["serial"]), self.reports)
                if r["pdf_page"] is not None:
                    self.page(r["serial"], r["pdf_page"])
        shapes = load("explore/boundaries.geojson")["features"]
        self.assertEqual(len(shapes), 344)
        ids = {o["canonical_id"] for o in objects}
        for feature in shapes:
            self.assertIn(feature["id"], ids)
            self.assertTrue(feature["properties"]["source_url"].startswith("https://"))

    def test_filtered_analytics_matches_public_indexes(self):
        data = load("data/entities.json")
        docs = data["docs"]
        self.assertEqual(set(docs), set(self.reports))
        linked = Counter(str(m[2]) for m in self.people["mentions"] if m[0])
        evidence = Counter((str(e[0]), p["kind"]) for p in self.relations for e in p["events"])
        actual = Counter()
        profiles, pairs, objects = set(), set(), set()
        for sid, doc in docs.items():
            self.assertEqual(set(doc), {"counts", "profiles", "linked", "pairs", "places"})
            self.assertEqual(doc["linked"], linked[sid])
            profiles.update(doc["profiles"])
            objects.update(doc["places"])
            for key, kind, n, named in doc["pairs"]:
                pairs.add(key)
                self.assertLessEqual(named, n)
                actual[sid, kind] += n
        self.assertEqual(actual, evidence)
        self.assertEqual(len(pairs), len(self.relations))
        self.assertEqual(len(profiles), len(self.people["profiles"]))
        self.assertEqual(len(objects), len(self.places["objects"]))
        counts = [v for doc in docs.values() for v in doc["counts"].values()]
        self.assertEqual((sum(n for n, _ in counts), sum(k for _, k in counts)), (174278, 87064))
        self.assertEqual(sum(sum(row.values()) for row in data["audit"].values()), 100)
        self.assertEqual(data["evaluation"]["scores"]["auto_v2"], [66, 9, 28])

    def test_no_private_layers(self):
        forbidden = {"body", "quote", "previous_body", "tesseract_text", "codex_text", "pp_text",
                     "preceding_text", "following_text", "local_context", "raw_after", "xml_record"}
        for path in (SITE / "explore").glob("*json"):
            keys = set()
            json.loads(path.read_bytes(), object_hook=lambda obj: keys.update(obj))
            self.assertFalse(forbidden & keys, path)
        for folder in ("map", "explore", "people", "relations"):
            for path in (SITE / folder).rglob("*"):
                self.assertNotIn(path.suffix, (".pdf", ".sqlite", ".db", ".zip"))
                self.assertNotEqual(path.name, "data.js")
        for path in ("index.html", "people/index.html", "relations/index.html", "map/index.html"):
            page = (SITE / path).read_text(encoding="utf-8")
            for route in ("map", "people", "relations"):
                self.assertIn(route + '/"', page)
