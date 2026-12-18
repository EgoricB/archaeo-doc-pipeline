"""Install the screen, the individual scan decisions and a reversible text revision."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys


def digest(body):
    return sha256((body or '').encode()).hexdigest()


def require(value, message):
    if not value:
        raise ValueError(message)


def install(db, scan, decisions):
    stamp = datetime.now(timezone(timedelta(hours=3))).isoformat(timespec='seconds')
    db.create_function('digest', 1, digest)
    db.execute('ATTACH DATABASE ? AS work', (scan.resolve().as_uri()+'?mode=ro',))
    with db:
        db.execute('BEGIN IMMEDIATE')
        for name in ('science_pages', 'science_diffs'):
            sql = db.execute("SELECT sql FROM work.sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()[0]
            db.execute(sql)
            db.execute(f'INSERT INTO main.{name} SELECT * FROM work.{name}')
        db.execute("CREATE INDEX science_by_page ON science_diffs(page_id)")
        n, matched = db.execute("""SELECT count(*),sum(body_hash=digest(i.corpus_text))
            FROM corpus_index i LEFT JOIN science_pages USING(page_id)""").fetchone()
        require(n == matched == db.execute('SELECT count(*) FROM science_pages').fetchone()[0],
                'Unexpected source corpus')
        db.execute("""CREATE TABLE science_decisions(
            id INTEGER PRIMARY KEY REFERENCES science_diffs(id),page_id TEXT NOT NULL,
            start INTEGER, old TEXT, new TEXT, kind TEXT CHECK(kind IN ('S','D','N','F','R','K','U')),
            reason TEXT, tier TEXT, recorded_at TEXT, pdf_sha256 TEXT, url TEXT,
            CHECK ((old=new)=(kind IN ('K','U'))))""")
        db.execute("""CREATE TABLE dar_science_review(
            page_id TEXT PRIMARY KEY REFERENCES pages(page_id), recorded_at TEXT NOT NULL,
            old_body TEXT, old_hash TEXT,old_chosen TEXT,old_review TEXT,old_mode TEXT,
            new_body TEXT, new_hash TEXT)""")

        def view(name):
            return db.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name=?", (name,)).fetchone()[0]

        history = view('dar_preanchor_ocr')
        current = view('corpus_index')
        require('from corpus_ocr o' in history and 'join corpus_ocr o' in current, 'Unexpected views')
        db.execute(history.replace('dar_preanchor_ocr','dar_prescience_ocr')
                   .replace('dar_anchor_review','dar_science_review'))
        db.execute(current.replace('corpus_index','corpus_at_science_v1')
                   .replace('join corpus_ocr o','join dar_prescience_ocr o'))
        db.execute('DROP VIEW dar_preanchor_ocr')
        db.execute(history.replace('from corpus_ocr o','from dar_prescience_ocr o'))
        by_page = {}
        for d in decisions:
            pid = d['page_id']
            row = db.execute("""SELECT p.pdf_sha256,p.url,p.corpus_text,x.a,x.b FROM corpus_index p JOIN science_diffs x USING(page_id)
                WHERE x.id=? AND x.page_id=?""", (d['id'],pid)).fetchone()
            start = d['start']
            end = start+len(d['old'])
            require(row and 0 <= start <= row[3] <= row[4] <= end
                    and row[2][start:end] == d['old'], f'Bad offsets for {pid}')
            db.execute("""INSERT INTO science_decisions VALUES
                (:id,:page_id,:start,:old,:new,:kind,:reason,:tier,:stamp,:pdf,:url)""",
                       dict(d,stamp=stamp,pdf=row[0],url=row[1]))
            if d['old'] != d['new']:
                by_page.setdefault(pid,[]).append(d)
        for pid, patches in by_page.items():
            body, chosen, review, mode = db.execute(
                'SELECT body,chosen,review,mode FROM corpus_ocr WHERE page_id=?',(pid,)).fetchone()
            new = body
            limit = len(body)
            for d in sorted(patches,key=lambda v:v['start'],reverse=True):
                x = d['start']
                y = x+len(d['old'])
                require(y <= limit and d['new'], f'Overlapping or empty edit at {pid}')
                new = new[:x]+d['new']+new[y:]
                limit = x
            db.execute('INSERT INTO dar_science_review VALUES (?,?,?,?,?,?,?,?,?)',
                       (pid,stamp,body,digest(body),chosen,review,mode,new,digest(new)))
            db.execute('UPDATE corpus_ocr SET body=?,chosen=? WHERE page_id=?',
                       (new,chosen+' · сверка научных данных по скану (Codex)',pid))
            result = db.execute('UPDATE corpus_search SET body=? WHERE page_id=? AND body=?',(new,pid,body))
            require(result.rowcount == 1, f'Search index mismatch at {pid}')
        check = db.execute("""SELECT count(*) FROM dar_science_review r
            JOIN corpus_index c USING(page_id) JOIN corpus_at_science_v1 b USING(page_id)
            JOIN corpus_search f USING(page_id) JOIN corpus_at_preservation_v1 h USING(page_id)
            JOIN ner_pages n USING(page_id) LEFT JOIN dar_visual_readings v USING(page_id)
            WHERE c.corpus_text=r.new_body AND b.corpus_text=r.old_body AND f.body=r.new_body
            AND digest(h.corpus_text)=coalesce(v.new_hash,n.text_sha256)""").fetchone()[0]
        require(check == len(by_page), 'History mismatch')
        info = dict(created_at=stamp,reviewer='Codex',screened=n,decisions=len(decisions),
                    revised=check,baseline='corpus_at_science_v1')
        db.execute('INSERT INTO provenance VALUES (?,?)', ('science_v1',json.dumps(info)))
    return info


if __name__ == '__main__':
    db = sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+'?mode=rw',uri=True)
    try:
        print(install(db,Path(sys.argv[2]),json.loads(Path(sys.argv[3]).read_text(encoding='utf8'))))
    finally:
        db.close()
