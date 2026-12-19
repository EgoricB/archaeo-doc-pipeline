import csv
import json
import unittest
from collections import Counter
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "dar-site" / "ocr"


def read(part):
    with (SITE / ("preservation-" + part + ".csv")).open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src, delimiter=";"))


class Preservation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (SITE / "preservation-data.js").read_text(encoding="utf-8")
        cls.d = json.loads(raw.split(" = ", 1)[1].strip().removesuffix(";"))

    def test_scan_review(self):
        anchors = {r["page_id"] for r in read("signals") if r["anchor"] == "1"}
        rows = read("review")
        self.assertEqual({r["page_id"] for r in rows}, anchors)
        self.assertEqual(len({r["pdf_sha256"] for r in rows}), 16)
        self.assertEqual(Counter(r["verdict"] for r in rows),
                         dict(reverse=1, loss=2, damage=6, split=3, false=5))
        self.assertEqual(sum(int(r["revised"]) for r in rows), 16)
        html = (SITE / "review17.html").read_text(encoding="utf-8")
        for r in rows:
            self.assertIn(f'id="p{r["page_id"]}"', html)
            self.assertTrue(r["url"].endswith("#page=" + r["pdf_page"]))
            self.assertIn(r["url"], html)
            self.assertRegex(r["pdf_sha256"], "^[a-f0-9]{64}$")
            self.assertFalse({"old_body", "new_body", "corpus_text"} & r.keys())

    def test_queue(self):
        self.check_review("queue", (56085, 11893, 349))

    def test_followup(self):
        data = self.check_review("finish", (44673, 11206, 346))
        info, rows = data["info"], data["rows"]
        self.assertEqual((len(rows), info["changed"]), (5891, 1507))
        self.assertEqual(sum(info["counts"][key] for key in
                             ("unresolved", "unread", "unplaced", "single", "uncertain")), 35814)
        self.assertEqual({r[0] for r in rows if r[5] != r[6]} & {36460,43073,25055},
                         {36460,43073,25055})
        previous = json.loads((SITE / "queue-data.js").read_text(
            encoding="utf-8").split(" = ", 1)[1].strip().removesuffix(";"))
        changes = [r for r in previous["rows"] + rows if r[5] != r[6]]
        self.assertEqual((len(changes), len({r[1] for r in changes})), (4107, 2827))

    def check_review(self, name, totals):
        source = (SITE / (name + "-data.js")).read_text(encoding="utf-8")
        data = json.loads(source.split(" = ", 1)[1].strip().removesuffix(";"))
        info, rows = data["info"], data["rows"]
        counts = info["counts"]
        self.assertEqual(sum(counts.values()), info["total"])
        self.assertEqual((info["total"], info["pages"], info["sources"]), totals)
        self.assertEqual(Counter(row[4] for row in rows), info["types"])
        self.assertEqual(len({row[0] for row in rows}), len(rows))
        changed = [r for r in rows if r[5] != r[6]]
        self.assertEqual(len(changed), counts["fixed"])
        self.assertEqual(len({r[1] for r in changed}), info["changed"])
        public = read(name)
        self.assertEqual(len(rows), len(public))
        for row, item in zip(rows, public):
            self.assertEqual(row[0], int(item["id"]))
            expected = [("'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v)
                        for v in row[4:8]]
            self.assertEqual(expected, [item[k].replace("\r\n", "\n") for k in ("kind","old","new","reason")])
            self.assertLessEqual(max(map(len, row[5:7])), 140)
            self.assertEqual(row[5] == row[6], row[4] in ("U", "K", "L"))
            self.assertTrue(row[8].endswith("#page=" + item["pdf_page"]))
            self.assertRegex(item["pdf_sha256"], "^[a-f0-9]{64}$")
            self.assertFalse({"old_body", "new_body", "corpus_text"} & item.keys())

        return data

    def test_science_decisions(self):
        rows = read("science")
        self.assertEqual(len({r['id'] for r in rows}), 171)
        self.assertEqual(len({r['page_id'] for r in rows}), 166)
        self.assertEqual(len({r['pdf_sha256'] for r in rows}), 92)
        self.assertEqual(Counter(r['kind'] for r in rows),
                         dict(S=19, D=23, N=23, F=29, R=5, U=9, K=63))
        self.assertEqual(Counter(r['tier'] for r in rows), dict(rule=135, extra=36))
        data = (SITE / "science-data.js").read_text(encoding="utf-8")
        rendered = json.loads(data.split(" = ", 1)[1].strip().removesuffix(";"))
        self.assertEqual(len(rendered), len(rows))
        for r, item in zip(rows, rendered):
            self.assertEqual(r["old"] == r["new"], r["kind"] in ("U", "K"))
            self.assertTrue(r["url"].endswith("#page=" + r["pdf_page"]))
            self.assertEqual(item, [int(r["id"]),r["page_id"],r["code"],int(r["pdf_page"]),
                                    r["kind"],r["old"],r["new"],r["reason"],r["tier"],r["url"]])

    def test_counts(self):
        rows = read("pages")
        self.assertEqual(len(rows),930)
        self.assertEqual(len({r["page_id"] for r in rows if not r["page_id"].startswith("S")}),534)
        for k,agg in self.d["totals"].items():
            data = [r for r in rows if r["sample"]+"_"+r["method"] == k]
            if not data:
                continue
            self.assertEqual(len(data),self.d["counts"][k])
            for what in ("char","word","strict","sentence","digit","measure","neg","neg_ctx","modal_ctx"):
                for field,value in agg[what].items():
                    self.assertEqual(sum(int(r[what+"_"+field]) for r in data),value)
        a,b = self.d["totals"]["audit12_current"], self.d["totals"]["audit12_dar16"]
        self.assertEqual((a["measure"]["hit"],a["measure"]["n"]),(30,37))
        self.assertEqual(sum(b["char"][v] for v in ("ins","delete","sub")),739)
        self.assertEqual(self.d["totals"]["without135_dar16"],self.d["totals"]["without135_current"])

    def test_archive(self):
        coverage = self.d["coverage"]
        self.assertEqual(sum(c["pages"] for c in coverage),22118)
        self.assertEqual(sum(c["paired"] for c in coverage),14605)
        for r in read("pairs"):
            self.assertLessEqual(int(r["retained"]),int(r["overlap"]))
            self.assertLessEqual(int(r["overlap"]),min(int(r["left_n"]),int(r["right_n"])))
        signals=read("signals")
        self.assertEqual(len({r["page_id"] for r in signals}),898)
        self.assertEqual(len({r["page_id"] for r in signals if r["anchor"]=="1"}),17)
        self.assertEqual(set(signals[0]),{"page_id","code","kind","feature","delta","anchor"})

    def test_controlled(self):
        for style,groups in self.d["by_mode"].items():
            overall = self.d["totals"][style+"_tesseract"]["claim"]
            for field,value in overall.items():
                self.assertEqual(sum(r[field] for r in groups.values()),value)
            self.assertEqual(overall["fact"]+overall["wrong"]+overall["abstain"],120)
        self.assertEqual(self.d["totals"]["degraded_tesseract"]["claim"]["loose_false"],8)
        m=self.d["totals"]["medium_tesseract"]["claim"]
        self.assertEqual((m["complete"],m["flexible"]),(114,120))
