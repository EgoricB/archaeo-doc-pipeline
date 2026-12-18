"""Commit a checked queue and reversible scan decisions atomically."""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import sqlite3
import sys
from .decide_queue import decide
from .install_science import digest, require
from .reconcile import PENDING


def install(db, folder):
    stamp = datetime.now(timezone(timedelta(hours=3))).isoformat(timespec='seconds')
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA temp_store=MEMORY")
    db.create_function('digest',1,digest)
    evidence = (folder/'proof.sqlite').resolve().as_uri()+'?mode=ro'
    db.execute('ATTACH DATABASE ? AS work',(evidence,))
    visual = json.loads((folder/'visual.json').read_text(encoding='utf8'))
    manifest = json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    with db:
        db.execute('BEGIN IMMEDIATE')
        for table in ('queue_reads','region_reads','queue_fallback'):
            create = db.execute("SELECT sql FROM work.sqlite_master WHERE type='table' AND name=?",(table,)).fetchone()[0]
            db.execute(create)
            db.execute(f'INSERT INTO main.{table} SELECT * FROM work.{table}')
        db.execute("CREATE INDEX queue_by_page ON queue_reads(page_id)")
        n = db.execute('SELECT count(*) FROM ('+PENDING+')').fetchone()[0]
        require(n == 56085,'Unexpected queue')
        for table in ('queue_reads','region_reads'):
            require(db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]==n,'Partial evidence')
        db.execute("""CREATE TABLE queue_sources(serial INTEGER PRIMARY KEY, sha256 TEXT,
                      page_count INTEGER, observed_at TEXT)""")
        db.executemany("INSERT INTO queue_sources VALUES (?,?,?,?)",manifest['sources'])
        count = db.execute("""SELECT count(*) FROM queue_reads v JOIN pages p USING(page_id)
            JOIN reports t USING(serial) JOIN queue_sources s USING(serial)
            JOIN science_pages x USING(page_id) JOIN corpus_at_science_v1 c USING(page_id)
            WHERE t.received_sha256=s.sha256 AND t.pdf_pages=s.page_count
            AND x.body_hash=digest(c.corpus_text)""").fetchone()[0]
        require(count==n,'PDF or text snapshot mismatch')
        db.execute("""CREATE TABLE queue_result(id INTEGER PRIMARY KEY REFERENCES science_diffs(id),
            lead INTEGER, signal TEXT, priority INTEGER, selected INTEGER, decision TEXT)""")
        db.executemany('INSERT INTO queue_result VALUES(?,?,?,?,?,NULL)',
                       ((r['id'],lead,signal,score,int(chosen)) for r,lead,signal,score,chosen in decide(db)))
        require(db.execute("SELECT count(*) FROM queue_result").fetchone()[0]==n,'Missed records')
        db.execute("""CREATE TABLE queue_visual(id INTEGER PRIMARY KEY REFERENCES queue_result(id),
            page_id TEXT, start INTEGER, old TEXT, new TEXT, kind TEXT, reason TEXT, recorded_at TEXT,
            CHECK(kind IN ('D','N','S','F','R','U','K','L')),CHECK((old=new)=(kind IN ('K','U','L'))))""")
        db.execute("""CREATE TABLE dar_queue_review(page_id TEXT PRIMARY KEY, recorded_at TEXT,
             old_body TEXT, old_hash TEXT,old_chosen TEXT,old_review TEXT,old_mode TEXT,
             new_body TEXT, new_hash TEXT)""")
        def view(name):
            return db.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name=?",(name,)).fetchone()[0]
        oldview = view('dar_prescience_ocr')
        current = view('corpus_index')
        require('from corpus_ocr o' in oldview and 'join corpus_ocr o' in current,'Unknown views')
        db.execute(oldview.replace('dar_prescience_ocr','dar_prequeue_ocr')
                   .replace('dar_science_review','dar_queue_review'))
        db.execute(current.replace('corpus_index','corpus_at_queue_v1')
                   .replace('join corpus_ocr o','join dar_prequeue_ocr o'))
        db.execute('DROP VIEW dar_prescience_ocr')
        db.execute(oldview.replace('from corpus_ocr o','from dar_prequeue_ocr o'))
        # Materialize the historical view once. SQLite would rebuild the
        # entire OCR layer for every anchor behind this nested LEFT JOIN.
        original = dict(db.execute("SELECT page_id,corpus_text FROM corpus_at_science_v1"))
        row_ids = dict(db.execute("SELECT page_id,rowid FROM corpus_search"))
        edits = defaultdict(list)
        for v in visual:
            pid = v['page_id']
            row = db.execute("""SELECT a,b FROM science_diffs x JOIN queue_result USING(id)
                             WHERE x.id=? AND x.page_id=?""",
                             (v['id'],pid)).fetchone()
            begin = v['start']
            end = begin+len(v['old'])
            require(row and 0<=begin<=row[0]<=row[1]<=end and original[pid][begin:end]==v['old'],f'Anchor {pid}')
            db.execute("""INSERT INTO queue_visual VALUES
                          (:id,:page_id,:start,:old,:new,:kind,:reason,:stamp)""",dict(v,stamp=stamp))
            if v['new']==v['old']:
                continue
            shift=0
            for pos,before,after in db.execute("""SELECT start,old,new FROM science_decisions
                     WHERE page_id=? AND old<>new""",(pid,)):
                if pos+len(before)<=begin:
                    shift+=len(after)-len(before)
                else:
                    require(pos>=end,f'Previous edit at {pid}')
            edits[pid].append((begin+shift,v['old'],v['new']))
        missing = db.execute("""SELECT count(*) FROM queue_result LEFT JOIN queue_visual USING(id)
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
            db.execute('INSERT INTO dar_queue_review VALUES (?,?,?,?,?,?,?,?,?)',
                       (pid,stamp,body,digest(body),chosen,review,mode,new,digest(new)))
            db.execute('UPDATE corpus_ocr SET body=?,chosen=? WHERE page_id=?',
                       (new,chosen+' · проверка фрагмента по оригиналу (Codex)',pid))
            result = db.execute('UPDATE corpus_search SET body=? WHERE rowid=? AND page_id=? AND body=?',
                                (new,row_ids[pid],pid,body))
            require(result.rowcount==1,'FTS mismatch '+pid)
        db.execute("""UPDATE queue_result AS q SET decision=CASE
            WHEN EXISTS(SELECT 1 FROM queue_visual v WHERE v.id=q.id)
                THEN (SELECT CASE kind WHEN 'U' THEN 'uncertain' WHEN 'K' THEN 'kept' WHEN 'L' THEN 'related' ELSE 'fixed' END
                      FROM queue_visual v WHERE v.id=q.id)
            WHEN signal='before' THEN 'previous'
            WHEN signal='format' THEN 'format'
            WHEN signal='artifact' THEN 'artifact'
            WHEN signal IN ('supported','no_insert') THEN 'supported'
            WHEN signal IN ('one_reading','regional','regional_number') THEN 'single'
            WHEN signal='same_marks' THEN 'marks'
            WHEN signal='unplaced' THEN 'unplaced'
            ELSE 'unresolved' END""")
        db.execute("""CREATE INDEX queue_visual_page ON queue_visual(page_id,start)""")
        db.execute("""UPDATE queue_result AS q SET decision='related'
            WHERE decision NOT IN ('fixed','uncertain','previous') AND EXISTS (
              SELECT 1 FROM science_diffs x JOIN queue_visual v USING(page_id)
              WHERE x.id=q.id AND v.old<>v.new AND v.start<=x.a AND x.b<=v.start+length(v.old)
                AND x.b>x.a)""")
        count=db.execute("""SELECT count(*) FROM dar_queue_review d
            JOIN corpus_index c USING(page_id) JOIN corpus_search f USING(page_id)
            JOIN corpus_at_queue_v1 q USING(page_id) JOIN corpus_at_science_v1 h USING(page_id)
            JOIN science_pages p USING(page_id)
            WHERE c.corpus_text=d.new_body AND f.body=d.new_body AND q.corpus_text=d.old_body
            AND digest(h.corpus_text)=p.body_hash""").fetchone()[0]
        require(count==len(edits),'Verification failed')
        info=dict(created_at=stamp,reviewer='Codex',screened=n,visual=len(visual),revised=count,
                  models=manifest['models'],baseline='corpus_at_queue_v1')
        db.execute('INSERT INTO provenance VALUES(?,?)',('queue_v1',json.dumps(info)))
    return info


if __name__=='__main__':
    db=sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+'?mode=rw',uri=True)
    try:
        print(install(db,Path(sys.argv[2])))
    finally:
        db.close()
