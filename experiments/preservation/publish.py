"""Replay a private run, exporting only aggregate data and page counters."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
import json
from pathlib import Path
import sqlite3

HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1] / "dar-site" / "ocr"


def write(folder, name, rows):
    with (folder / name).open("w",encoding="utf-8-sig",newline="") as out:
        writer=csv.DictWriter(out,fieldnames=rows[0],delimiter=";",lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def publish(db,folder):
    sums = defaultdict(lambda:defaultdict(Counter))
    counts = Counter()
    individual, audit = [], []
    def add(key,ms):
        counts[key]+=1
        for metric,vals in ms.items():
            sums[key][metric].update(vals)
    for co,pid,m,raw,kind,code in db.execute("""SELECT cohort,page_id,method,metrics,kind,code
            FROM preservation_scores LEFT JOIN preservation_pages USING(page_id)
            ORDER BY cohort,page_id,method"""):
        vals = json.loads(raw)
        add(co+"_"+m,vals)
        if co=="lines448":
            add("table68" if kind=="Таблица" else "text380",vals)
        if co=="audit12" and pid!="0135-0038":
            add("without135_"+m,vals)
        row = dict(sample=co,page_id=pid,method=m)
        for k in ("char","strict","word","digit","sentence"):
            row.update({k+"_"+field:v for field,v in vals[k].items()})
        for k in ("measure","neg","neg_ctx","modal","modal_ctx","ref","id"):
            row.update({k+"_"+field:v for field,v in vals[k].items()})
        individual.append(row)
        if co=="audit12":
            audit.append(dict(id=pid,code=code,m=m,errors=sum(vals["char"][f] for f in ("sub","ins","delete")),
                              n=vals["char"]["n"],numbers=vals["measure"]["hit"],target=vals["measure"]["n"]))
    write(folder,"preservation-pages.csv",individual)
    groups=defaultdict(dict)
    for style,mode,raw in db.execute("SELECT style,mode,results FROM preservation_cards ORDER BY style,mode,id"):
        groups[style].setdefault(mode,Counter()).update(json.loads(raw))
    coverage=[dict(r) for r in db.execute("""SELECT coalesce(kind,'Без типа') kind,count(*) pages,
        sum(available LIKE '%D%') dar, sum(available LIKE '%T%') tess, sum(available LIKE '%P%') pp,
        count(char_distance) paired, sum(char_distance) c_edits,sum(char_max) c_max,
        sum(word_distance) w_edits,sum(word_max) w_max, sum(epistemic_conflicts>0) ctx
        FROM preservation_pages GROUP BY kind ORDER BY pages DESC""")]
    pairs=[dict(r) for r in db.execute("SELECT * FROM preservation_agreement ORDER BY page_kind,feature")]
    write(folder,"preservation-pairs.csv",pairs)
    queue=[]
    for pid,code,kind,feature,n,priority in db.execute("""SELECT page_id,code,kind,feature,
        sum(case when cohort='archive' then before_n-after_n else 0 end),max(cohort='anchor')
        FROM preservation_changes JOIN preservation_pages USING(page_id)
        WHERE cohort IN ('archive','anchor') GROUP BY page_id,feature ORDER BY 6 DESC,1,4"""):
        queue.append(dict(page_id=pid,code=code,kind=kind,feature=feature,delta=n,anchor=priority))
    write(folder,"preservation-signals.csv",queue)
    ids = {x["id"] for x in audit} | {v["page_id"] for v in queue if v["anchor"]}
    sources = {pid:url for pid,url in db.execute("SELECT page_id,url FROM preservation_pages") if pid in ids}
    assert all(url.startswith("https://archaeolog.ru/media/reports/") for url in sources.values())
    data=dict(totals=sums,counts=counts,coverage=coverage,by_mode=groups,pairs=pairs,audit=audit,sources=sources,
              signals=len({v["page_id"] for v in queue}),docs=len({v["code"] for v in queue}),
              raw=len({v["page_id"] for v in queue if not v["feature"].endswith("_ctx")}),
              anchors=[v for v in queue if v["anchor"]],
              meta=json.loads(db.execute("SELECT metadata FROM preservation_run").fetchone()[0]))
    js=json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    (folder/"preservation-data.js").write_text("const preservation = "+js+";\n",encoding="utf-8",newline="\n")
    print(dict(counts), "Signals:", data["signals"], "Anchors:",len(data["anchors"]))


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("result",type=Path)
    opt=cli.parse_args()
    with closing(sqlite3.connect(opt.result.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        publish(db,SITE)
