"""Read DAR read-only and build a separate, versioned set of audit tables."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from .metrics import fields, score, literal_lines, probe, UNITS, normalized, Lev
from experiments.quality.evaluate import sha
from .cards import generate

HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1] / "dar-site" / "ocr"
TABLES = ["run","pages","scores","changes","cards","agreement"]
METHODS = ("tesseract","pp","dar16")
def pack(v):
    return json.dumps(v,ensure_ascii=False,separators=(",",":"))


def schema(out):
    out.executescript("""
    CREATE TABLE preservation_run(id TEXT PRIMARY KEY, metadata TEXT);
    CREATE TABLE preservation_pages(page_id TEXT PRIMARY KEY, code TEXT, kind TEXT, url TEXT,
        pdf_sha TEXT, tess_sha TEXT, pp_sha TEXT, dar_sha TEXT, available TEXT,
        char_distance INTEGER, char_max INTEGER, word_distance INTEGER, word_max INTEGER,
        field_conflicts INTEGER, epistemic_conflicts INTEGER);
    CREATE TABLE preservation_scores(cohort TEXT, page_id TEXT, method TEXT,
        ref_sha TEXT, reading_sha TEXT, metrics TEXT, PRIMARY KEY(cohort,page_id,method));
    CREATE TABLE preservation_changes(cohort TEXT, page_id TEXT, method TEXT, feature TEXT,
        token TEXT, before_n INTEGER, after_n INTEGER, PRIMARY KEY(cohort,page_id,method,feature,token));
    CREATE TABLE preservation_cards(id TEXT, style TEXT, mode TEXT, ref TEXT, reading TEXT, results TEXT,
        PRIMARY KEY(id,style));
    CREATE TABLE preservation_agreement(page_kind TEXT, feature TEXT, paired_pages INTEGER,
        left_n INTEGER, right_n INTEGER, overlap INTEGER, differing_pages INTEGER, retained INTEGER,
        PRIMARY KEY(page_kind,feature));
    """)


def record(out,cohort,pid,method,ref,test,lines=False,card=None):
    vals,a,b = score(ref,test)
    if lines:
        vals["line"] = literal_lines(ref,test)
    if card:
        verdict = probe(card)
        vals["claim"] = verdict
        out.execute("INSERT INTO preservation_cards VALUES(?,?,?,?,?,?)",
                    (pid,cohort,card["mode"],ref,test,pack(verdict)))
    out.execute("INSERT INTO preservation_scores VALUES(?,?,?,?,?,?)",
                (cohort,pid,method,sha(ref),sha(test),pack(vals)))
    for k in UNITS:
        diffs = [(cohort,pid,method,k,x,a[k][x],b[k][x]) for x in sorted(a[k].keys()|b[k].keys())
                 if a[k][x]!=b[k][x]]
        out.executemany("INSERT INTO preservation_changes VALUES(?,?,?,?,?,?,?)", diffs)
    return vals


def run(db,out,ref_file,card_file):
    schema(out)
    reviewed = db.execute("SELECT 1 FROM sqlite_master WHERE name='dar_anchor_review'").fetchone()
    corpus = "corpus_at_preservation_v1" if reviewed else "corpus_index"
    refs = json.loads(ref_file.read_text(encoding="utf-8-sig"))
    for ref in refs:
        pid = ref["id"]
        a = db.execute("SELECT tesseract_text,pp_text,corpus_text,pdf_sha256 FROM corpus_at_audit_v1 WHERE page_id=?", (pid,)).fetchone()
        assert a[-1]==ref["sha256"]
        for method,src,tag in zip(METHODS,a[:3],("tesseract_text","pp_text","corpus_text"),strict=True):
            vals = record(out,"audit12",pid,method,ref["text"],src or "")
            old = db.execute("""SELECT reference_sha256,output_sha256,char_errors,word_errors,number_errors
                FROM ocr_audit_v1 WHERE page_id=? AND method=?""",(pid,tag)).fetchone()
            assert old == (sha(ref["text"]),sha(src or ""),*(sum(vals[k][v] for v in ("sub","delete","ins"))
                         for k in ("char","word","digit"))),pid
        current = db.execute(f"select corpus_text from {corpus} where page_id=?",(pid,)).fetchone()[0]
        record(out,"audit12",pid,"current",ref["text"],current)
    cards = json.loads(card_file.read_text(encoding="utf-8"))
    expected = {key: (mode, body, author, obj) for key,mode,body,author,obj in generate()}
    assert len(cards["rows"])==360
    for r in cards["rows"]:
        assert (r["mode"],r["reference"],r["author"],r["obj"])==expected[r["id"]]
        assert r["style"] in ("clean","medium","degraded")
        record(out,r["style"],r["id"],"tesseract",r["reference"],r["reading"],card=r)
    print("Controls and cards ready", flush=True)
    by = defaultdict(Counter)
    started = time.monotonic()
    rows = db.execute(f"""SELECT i.page_id,i.code,i.page_type,i.url,i.pdf_sha256,i.tesseract_text,
        i.pp_text,i.corpus_text,i.line_text,l.method FROM {corpus} i LEFT JOIN line_pages l USING(page_id)
        ORDER BY i.page_id""")
    for pos,(pid,code,kind,url,digest,t,p,d,line,method) in enumerate(rows,1):
        t,p,d = t or "",p or "",d or ""
        if method:
            assert line and line==d and not t.strip() and pid not in {r["id"] for r in refs}
            cohort = "assisted74" if "с OCR" in method else "lines448"
            record(out,cohort,pid,"pp",line,p,lines=True)
        status = "".join(k for k,v in zip("TPD",(t,p,d)) if v.strip())
        scores = [None]*6
        if kind in ("Текст","Таблица") and "TP" in status:
            u,v = normalized(t),normalized(p)
            a,b = "".join(u),"".join(v)
            scores = [Lev.distance(a,b),max(len(a),len(b)),Lev.distance(u,v),max(len(u),len(v)),0,0]
            x,y = fields(t),fields(p)
            z = x if d==t else y if d==p else fields(d)
            tokens = None
            for k in UNITS:
                left,right = x[k],y[k]
                same = left & right
                lost = sum((same-z[k]).values())
                rec = by[kind,k]
                rec.update(dict(pages=1,left=sum(left.values()),right=sum(right.values()),
                           overlap=sum(same.values()),different=int(left!=right),lost=lost))
                if left!=right:
                    scores[5 if k.endswith("_ctx") else 4]+=1
                if lost:
                    out.executemany("INSERT INTO preservation_changes VALUES(?,?,?,?,?,?,?)",
                        [("archive",pid,"current",k,token,same[token],z[k][token]) for token in same-z[k]])
                    if k in ("neg_ctx","modal_ctx","basis_ctx","attribution_ctx"):
                        if tokens is None:
                            tokens = " "+" ".join(normalized(d))+" "
                        for token in same-z[k]:
                            marker,tail = token.split(" ",1)
                            if (not z[k][token] and " "+tail+" " in tokens and
                                    not z[k[:-4]][marker] and len(tail.replace(" ",""))>=6):
                                out.execute("INSERT INTO preservation_changes VALUES(?,?,?,?,?,?,?)",
                                            ("anchor",pid,"current",k,token,same[token],0))
        out.execute("INSERT INTO preservation_pages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (pid,code,kind,url,digest,sha(t),sha(p),sha(d),status,*scores))
        if pos%5000==0:
            print(pos,round(time.monotonic()-started,1),flush=True)
    for (kind,k),r in by.items():
        out.execute("INSERT INTO preservation_agreement VALUES(?,?,?,?,?,?,?,?)",
                    (kind,k,r["pages"],r["left"],r["right"],r["overlap"],r["different"],r["overlap"]-r["lost"]))
    import rapidfuzz
    meta = dict(date="2026-12-18",reference_sha=hashlib.sha256(ref_file.read_bytes()).hexdigest(),
                cards_sha=hashlib.sha256(card_file.read_bytes()).hexdigest(),rapidfuzz=rapidfuzz.__version__,
                rendering=cards["meta"],code={q.name:hashlib.sha256(q.read_bytes().replace(b"\r\n",b"\n")).hexdigest()
                              for q in (HERE/"metrics.py",HERE/"run.py",HERE/"cards.py")})
    out.execute("INSERT INTO preservation_run VALUES(?,?)",("dar-preservation-1",pack(meta)))
    assert pos==22118 and len(refs)==12
    assert out.execute("select count(*) from preservation_scores").fetchone()[0]==930
    out.commit()


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    for arg in ("archive","refs","cards","result"):
        cli.add_argument(arg,type=Path)
    opt=cli.parse_args()
    if not __debug__ or opt.result.exists() or opt.result.resolve().is_relative_to(HERE.parents[1]):
        raise ValueError("Choose a new private result path outside the repository")
    with closing(sqlite3.connect(opt.archive.resolve().as_uri()+"?mode=ro",uri=True)) as src, \
         closing(sqlite3.connect(opt.result)) as dst:
        run(src,dst,opt.refs,opt.cards)
