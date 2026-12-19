"""Commit a checked queue and reversible scan decisions atomically."""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import sqlite3
import sys
from .finish_rules import classify
from .install_science import digest, require



def install(db, folder):
    stamp = datetime.now(timezone(timedelta(hours=3))).isoformat(timespec='seconds')
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA temp_store=MEMORY")
    db.create_function('digest',1,digest)
    evidence = (folder/'evidence.sqlite').resolve().as_uri()+'?mode=ro'
    db.execute('ATTACH DATABASE ? AS work',(evidence,))
    visual = json.loads((folder/'visual.json').read_text(encoding='utf8'))
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("""CREATE TABLE finish_sources(serial INTEGER PRIMARY KEY, sha TEXT,
            signals INTEGER, seconds REAL)""")
        db.execute("INSERT INTO finish_sources SELECT * FROM work.finished")
        db.execute("""CREATE TABLE finish_reads(id INTEGER PRIMARY KEY REFERENCES queue_result(id),
            bounds TEXT, image_sha TEXT, line TEXT, focus TEXT, certainty REAL, method TEXT)""")
        db.execute("INSERT INTO finish_reads SELECT * FROM work.reruns")
        n = db.execute("SELECT count(*) FROM finish_reads").fetchone()[0]
        require(n == 44673,'Partial evidence')
        sources = db.execute("""SELECT count(*),sum(signals) FROM finish_sources f
            JOIN reports t USING(serial) WHERE t.received_sha256=f.sha""").fetchone()
        require(tuple(sources)==(346,n),'Source mismatch')
        db.execute("""CREATE TABLE finish_result(id INTEGER PRIMARY KEY REFERENCES finish_reads(id),
            signal TEXT, selected INTEGER, decision TEXT)""")
        db.executemany('INSERT INTO finish_result VALUES(?,?,?,NULL)',
                       ((r['id'],signal,int(chosen)) for r,signal,chosen in classify(db)))
        require(db.execute("SELECT count(*) FROM finish_result").fetchone()[0]==n,'Missed records')
        require(not db.execute("""SELECT 1 FROM finish_result JOIN science_diffs USING(id)
            JOIN pages USING(page_id) GROUP BY serial, page_id
            HAVING serial NOT IN (SELECT serial FROM finish_sources) LIMIT 1""").fetchone(),'Source missing')
        db.execute("""CREATE TABLE finish_visual(id INTEGER PRIMARY KEY REFERENCES finish_result(id),
            page_id TEXT, start INTEGER, old TEXT, new TEXT, kind TEXT, reason TEXT, recorded_at TEXT,
            CHECK(kind IN ('D','N','S','F','R','U','K','L')),CHECK((old=new)=(kind IN ('K','U','L'))))""")
        db.execute("""CREATE TABLE dar_finish_review(page_id TEXT PRIMARY KEY, recorded_at TEXT,
             old_body TEXT, old_hash TEXT,old_chosen TEXT,old_review TEXT,old_mode TEXT,
             new_body TEXT, new_hash TEXT)""")
        def view(name):
            return db.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name=?",(name,)).fetchone()[0]
        oldview = view('dar_prequeue_ocr')
        current = view('corpus_index')
        require('from corpus_ocr o' in oldview and 'join corpus_ocr o' in current,'Unknown views')
        db.execute(oldview.replace('dar_prequeue_ocr','dar_prefinish_ocr')
                   .replace('dar_queue_review','dar_finish_review'))
        db.execute(current.replace('corpus_index','corpus_at_finish_v1')
                   .replace('join corpus_ocr o','join dar_prefinish_ocr o'))
        db.execute('DROP VIEW dar_prequeue_ocr')
        db.execute(oldview.replace('from corpus_ocr o','from dar_prefinish_ocr o'))
        # Materialize the historical view once. SQLite would rebuild the
        # entire OCR layer for every anchor behind this nested LEFT JOIN.
        original = dict(db.execute("SELECT page_id,corpus_text FROM corpus_at_science_v1"))
        row_ids = dict(db.execute("SELECT page_id,rowid FROM corpus_search"))
        edits = defaultdict(list)
        past=defaultdict(list)
        for table in ('queue_visual','science_decisions'):
            for pid,pos,old,new in db.execute(f'SELECT page_id,start,old,new FROM {table} WHERE old<>new'):
                past[pid].append((pos,old,new))
        for key,(pid,start,old,new,kind,reason) in visual.items():
            v=dict(id=int(key),page_id=pid,start=start,old=old,new=new,kind=kind,reason=reason)
            pid = v['page_id']
            row = db.execute("""SELECT a,b FROM science_diffs x JOIN finish_result USING(id)
                             WHERE x.id=? AND x.page_id=?""",
                             (v['id'],pid)).fetchone()
            begin = v['start']
            end = begin+len(v['old'])
            require(row and 0<=begin<=row[0]<=row[1]<=end and original[pid][begin:end]==v['old'],f'Anchor {pid}')
            db.execute("""INSERT INTO finish_visual VALUES
                          (:id,:page_id,:start,:old,:new,:kind,:reason,:stamp)""",dict(v,stamp=stamp))
            if v['new']==v['old']:
                continue
            shift=0
            for pos,before,after in past[pid]:
                if pos+len(before)<=begin:
                    shift+=len(after)-len(before)
                else:
                    require(pos>=end,f'Previous edit at {pid}')
            edits[pid].append((begin+shift,v['old'],v['new']))
        missing = db.execute("""SELECT count(*) FROM finish_result LEFT JOIN finish_visual USING(id)
                               WHERE selected=1 AND kind IS NULL""").fetchone()[0]
        require(not missing,'Selected cases still await visual review')
        for pid,updates in edits.items():
            body,chosen,review,mode = db.execute(
                'SELECT body,chosen,review,mode FROM corpus_ocr WHERE page_id=?',(pid,)).fetchone()
            new=body
            limit=len(body)
            for x,before,after in sorted(updates,reverse=True):
                y=x+len(before)
                require(y<=limit and new[x:y]==before,f'Overlap at {pid}')
                new=new[:x]+after+new[y:]
                limit=x
            db.execute('INSERT INTO dar_finish_review VALUES (?,?,?,?,?,?,?,?,?)',
                       (pid,stamp,body,digest(body),chosen,review,mode,new,digest(new)))
            db.execute('UPDATE corpus_ocr SET body=?,chosen=? WHERE page_id=?',
                       (new,chosen+' · повторная сверка по скану (Codex)',pid))
            result = db.execute('UPDATE corpus_search SET body=? WHERE rowid=? AND page_id=? AND body=?',
                                (new,row_ids[pid],pid,body))
            require(result.rowcount==1,'FTS mismatch '+pid)
        db.execute("""UPDATE finish_result AS q SET decision=CASE
            WHEN EXISTS(SELECT 1 FROM finish_visual v WHERE v.id=q.id)
                THEN (SELECT CASE kind WHEN 'U' THEN 'uncertain' WHEN 'K' THEN 'kept' WHEN 'L' THEN 'related' ELSE 'fixed' END
                      FROM finish_visual v WHERE v.id=q.id)
            WHEN signal='earlier_edit' THEN 'previous'
            WHEN signal='normalized' THEN 'format'
            WHEN signal IN ('concordant','context') THEN 'supported'
            WHEN signal IN ('same_markers','same_numbers') THEN 'marks'
            WHEN signal='unsupported_insertion' THEN 'no_insert'
            WHEN signal='weak_support' THEN 'single'
            WHEN signal='no_location' THEN 'unplaced'
            WHEN signal='no_reading' THEN 'unread'
            ELSE 'unresolved' END""")
        db.execute("""CREATE INDEX finish_visual_page ON finish_visual(page_id,start)""")
        db.execute("""UPDATE finish_result AS q SET decision='related'
            WHERE decision NOT IN ('fixed','uncertain','previous') AND EXISTS (
              SELECT 1 FROM science_diffs x JOIN finish_visual v USING(page_id)
              WHERE x.id=q.id AND v.old<>v.new AND v.start<=x.a AND x.b<=v.start+length(v.old)
                AND x.b>x.a)""")
        checked = dict(db.execute('SELECT page_id,corpus_text FROM corpus_at_finish_v1'))
        for pid,old,new in db.execute("SELECT page_id,old_body,new_body FROM dar_finish_review"):
            require(checked[pid]==old and
                    db.execute('SELECT body FROM corpus_search WHERE rowid=?',(row_ids[pid],)).fetchone()[0]==new
                    and db.execute('SELECT body FROM corpus_ocr WHERE page_id=?',(pid,)).fetchone()[0]==new,
                    'Revision mismatch '+pid)
        hashes=dict(db.execute("SELECT page_id,body_hash FROM science_pages"))
        require(all(digest(body)==hashes[pid] for pid,body in db.execute(
            "SELECT page_id,corpus_text FROM corpus_at_science_v1") if pid in hashes),'Snapshot mismatch')
        count=len(edits)
        info=dict(created_at=stamp,reviewer='Codex',screened=n,visual=len(visual),revised=count,
                  rus_sha256='b617eb6830ffabaaa795dd87ea7fd251adfe9cf0efe05eb9a2e8128b7728d6b6',baseline='corpus_at_finish_v1')
        db.execute('INSERT INTO provenance VALUES(?,?)',('finish_v1',json.dumps(info)))
    return info


if __name__=='__main__':
    db=sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+'?mode=rw',uri=True)
    try:
        print(install(db,Path(sys.argv[2])))
    finally:
        db.close()
