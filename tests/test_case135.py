import csv
import json
import unittest
from pathlib import Path


SITE = Path(__file__).resolve().parents[1] / "dar-site" / "case-135"


class Case135Test(unittest.TestCase):
    def test_burial95(self):
        js = (SITE / "b95-data.js").read_text(encoding="utf-8")
        data = json.loads(js.split("=", 1)[1].strip().removesuffix(";"))
        self.assertEqual([(r["album"], r["album_serial"]) for r in data["links"]],
                         [(147, 145), (136, 136)])
        rows = data["finds"]
        keys = {r["key"] for r in rows}
        self.assertEqual([r["item"] for r in rows], [""] + [str(k) for k in range(320, 346)])
        self.assertEqual({p for r in rows for p in r["paragraph"].split(",")},
                         {str(n) for n in range(1, 15)})
        self.assertEqual({r["key"] for r in rows if r["match"] == "Открыто"}, {"pot","337","338"})
        with (SITE / "b95-evidence.csv").open(encoding="utf-8-sig", newline="") as src:
            evidence = list(csv.DictReader(src, delimiter=";"))
        pages = {s["ref"]:s for s in data["sources"]}
        for r in evidence:
            self.assertEqual(pages[r["ref"]]["url"], r["url"])
        for ref in ("147-27", "147-38"):
            self.assertEqual({r["entry"] for r in evidence if r["scope"] == "find"
                              and r["ref"] == ref}, keys)
        with (SITE / "burials.csv").open(encoding="utf-8-sig", newline="") as src:
            burial = next(r for r in csv.DictReader(src, delimiter=";") if r["id"] == "95")
        self.assertEqual(set(burial["items"].split(",")), keys - {"pot"})

    def test_burial95_review(self):
        js = (SITE / "b95-data.js").read_text(encoding="utf-8")
        data = json.loads(js.split("=", 1)[1].strip().removesuffix(";"))
        for key in ("literature", "parallels", "assessment"):
            with (SITE / f"b95-{key}.csv").open(encoding="utf-8-sig", newline="") as src:
                self.assertEqual(list(csv.DictReader(src, delimiter=";")), data[key])
        contexts = {v["id"]:v["context"] for v in data["parallels"]}
        self.assertEqual(len(set(contexts.values()) - {"mal95", "malseries", "method"}), 5)
        outcomes = {v["id"]:v for v in data["assessment"]}
        self.assertNotIn("mal95", {contexts[k] for k in outcomes["date"]["parallels"].split(",")})
        self.assertEqual(contexts["early"], contexts["p57"])

    def test_zelentsova(self):
        js = (SITE / "z21-data.js").read_text(encoding="utf-8")
        data = json.loads(js.split("=", 1)[1].strip().removesuffix(";"))
        with (SITE / "z21-matrix.csv").open(encoding="utf-8-sig", newline="") as src:
            header, *rows = csv.reader(src, delimiter=";")
        self.assertEqual(data["rows"], rows)
        self.assertEqual(header[1:], [c["column_no"] for c in data["columns"]])
        values = [v for row in rows for v in row[1:]]
        self.assertEqual((len(values), values.count(""), values.count("х"), values.count("ж")),
                         (638, 419, 6, 1))
        trio = [r[0] for r in rows if all(r[i].isdecimal() for i in [2,3,18])]
        self.assertEqual(len(trio), 11)
        self.assertTrue({"Мал95","Гор 95"} <= set(trio))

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
