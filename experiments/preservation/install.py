"""Copy a verified run into the local archive without rewriting the corpus."""
import argparse
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3

TABLES = ("run","pages","scores","changes","cards","agreement")


def install(source,archive):
    if not __debug__ or source.resolve()==archive.resolve():
        raise ValueError("Check input and destination")
    uri = source.resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(archive.resolve().as_uri()+"?mode=rw",uri=True)) as db, db:
        db.execute("ATTACH DATABASE ? AS stage",(uri,))
        db.execute("BEGIN IMMEDIATE")
        assert db.execute("PRAGMA stage.integrity_check").fetchone()==("ok",)
        assert db.execute("SELECT id FROM stage.preservation_run").fetchall()==[("dar-preservation-1",)]
        assert db.execute("SELECT count(*) FROM stage.preservation_pages").fetchone()==(22118,)
        assert db.execute("SELECT count(*) FROM stage.preservation_scores").fetchone()==(930,)
        assert db.execute("SELECT count(*) FROM stage.preservation_cards").fetchone()==(360,)
        q="""SELECT p.page_id,p.pdf_sha,p.tess_sha,p.pp_sha,p.dar_sha,
             i.pdf_sha256,i.tesseract_text,i.pp_text,i.corpus_text
             FROM stage.preservation_pages p JOIN main.corpus_index i USING(page_id)"""
        n=0
        for pid,h,a,b,c,h0,*texts in db.execute(q):
            assert h==h0 and [a,b,c]==[hashlib.sha256((t or "").encode()).hexdigest() for t in texts],pid
            n+=1
        assert n==db.execute("SELECT count(*) FROM main.corpus_index").fetchone()[0]==22118
        # The destination schema is fixed, never executed from an attached database.
        from .run import schema
        with closing(sqlite3.connect(":memory:")) as clean:
            schema(clean)
            for suffix in TABLES:
                name="preservation_"+suffix
                sql=clean.execute("SELECT sql FROM sqlite_master WHERE name=?",(name,)).fetchone()[0]
                assert db.execute("SELECT sql FROM stage.sqlite_master WHERE name=?",(name,)).fetchone()==(sql,)
                if db.execute("SELECT 1 FROM main.sqlite_master WHERE name=?",(name,)).fetchone():
                    raise ValueError(f"{name} already installed")
                db.execute(sql)
                db.execute(f"INSERT INTO main.{name} SELECT * FROM stage.{name}")
                assert not db.execute(f"SELECT * FROM stage.{name} EXCEPT SELECT * FROM main.{name} LIMIT 1").fetchone()
        db.execute("CREATE INDEX preservation_by_page ON preservation_changes(page_id,cohort)")
        db.execute("CREATE INDEX preservation_review ON preservation_changes(cohort,feature)")
        print("Verified",n,"pages. Added",len(TABLES),"tables.")


if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("result",type=Path)
    cli.add_argument("archive",type=Path)
    args=cli.parse_args()
    install(args.result,args.archive)
