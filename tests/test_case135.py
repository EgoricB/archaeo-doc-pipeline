import csv
import json
import unittest
from pathlib import Path


SITE = Path(__file__).resolve().parents[1] / "dar-site" / "case-135"


class Case135Test(unittest.TestCase):
    def test_scientific_edition(self):
        js = (SITE / "atlas.js").read_text(encoding="utf-8")
        atlas = json.loads(js.split("=", 1)[1].strip().removesuffix(";"))
        with (SITE / "sources.csv").open(encoding="utf-8-sig", newline="") as src:
            sources = list(csv.DictReader(src, delimiter=";"))
        ids = {str(n) for n in range(72, 106)} | {"77-а"}
        self.assertEqual(len(atlas["rows"]), len(ids))
        self.assertEqual({r["id"] for r in atlas["rows"]}, ids)
        self.assertEqual({r["ref"] for r in sources if r["role"] == "описание"}, ids)
        self.assertEqual(len({r[0] for r in atlas["items"]}), 654)
        for ref in sources:
            self.assertIn(int(ref["page"]), range(1, 84))
            self.assertEqual(ref["url"], atlas["pdf"] + "#page=" + ref["page"])
        for row in atlas["rows"]:
            self.assertTrue(row["finds"] and row["reading"] and row["limit"])
        self.assertEqual([r["id"] for r in atlas["rows"] if r["coin"]],
                         ["72", "78", "80", "84", "86", "93", "100"])
        places = {item[0]: item[2:4] for item in atlas["items"]}
        self.assertEqual(places["92"], ["77", "номер"])
        self.assertEqual(places["519"], ["94", "над ямой"])
        self.assertEqual(places["72"], ["", "без привязки"])
        self.assertEqual(places["632"], ["98", "номер"])

    @classmethod
    def setUpClass(cls):
        js = (SITE / "register.js").read_text(encoding="utf-8")
        cls.data = json.loads(js.split("=", 1)[1].strip().removesuffix(";"))

    def test_public_release(self):
        self.assertIs(self.data["local"], False)
        self.assertEqual(set(self.data), {"local", "pages", "claims", "kinds", "scores", "labels"})
        for name, key in [("pages", "pages"), ("results", "scores"),
                          ("claims", "claims"), ("types", "kinds")]:
            with (SITE / f"{name}.csv").open(encoding="utf-8-sig", newline="") as src:
                self.assertEqual(list(csv.DictReader(src, delimiter=";")),
                                 [{k: str(v) for k, v in row.items()} for row in self.data[key]])

    def test_register(self):
        claims = self.data["claims"]
        ids = {row["id"] for row in claims}
        self.assertEqual(len(ids), len(claims))
        self.assertEqual(len(ids), 77)
        topics = {str(n) for n in range(72, 106)} | {"77-а"}
        self.assertTrue(topics <= {row["topic"] for row in claims})
        links = []
        for row in claims:
            self.assertEqual(set(row), {"id", "topic", "page", "mode", "summary", "compare"})
            self.assertIn(int(row["page"]), range(1, 84))
            links.extend(filter(None, row["compare"].split(",")))
        self.assertEqual(len(links), 58)
        self.assertTrue(set(links) <= ids)

    def test_totals(self):
        pages = self.data["pages"]
        self.assertEqual([p["page"] for p in pages], list(range(1, 84)))
        self.assertEqual(sum(p["inventory_rows"] for p in pages), 654)
        self.assertEqual(len(self.data["kinds"]), 17)
        self.assertEqual(len(self.data["scores"]), 4)
        for score in self.data["scores"]:
            layer = score["layer"]
            self.assertEqual(sum(p[layer + "_hits"] for p in pages), score["hits"])
            self.assertEqual(sum(k[layer] for k in self.data["kinds"]), score["hits"])
            self.assertEqual(sum(p[layer + "_person"] for p in pages), score["candidates"])
            self.assertEqual(sum(score[k] for k in "PDMUX"), score["candidates"])
