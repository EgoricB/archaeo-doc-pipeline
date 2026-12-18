"""Reconcile outstanding local OCR differences with fresh page and line readings."""
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
import re
import sqlite3

from rapidfuzz.distance import Levenshtein
from .science import tokens

PENDING = """SELECT x.* FROM science_diffs x
             LEFT JOIN science_decisions d USING(id) WHERE d.id IS NULL"""
SCHEMA = """
CREATE TABLE IF NOT EXISTS queue_reads (
 id INTEGER PRIMARY KEY, page_id TEXT, observed TEXT, support TEXT, confidence REAL,
 l INTEGER, r INTEGER, box TEXT, line_no INTEGER, quality TEXT
);
CREATE INDEX IF NOT EXISTS queue_by_page ON queue_reads(page_id);
"""


def normalized(txt):
    return ' '.join(tokens(txt)[0])


def read_tsv(raw):
    words, coords, lines = [], [], {}
    for row in raw.splitlines():
        bits = row.split('\t', 11)
        if len(bits) != 12 or bits[0] != '5':
            continue
        x,y,w,h = map(int,bits[6:10])
        group = tuple(bits[1:5])
        line = lines.setdefault(group,len(lines)+1)
        for word in tokens(bits[11])[0]:
            words.append(word)
            coords.append((x,y,x+w,y+h,line,round(float(bits[10]),1)))
    return words, coords


def align(text, raw, rows):
    """Anchor a disputed span to the consecutive matching words on either side."""
    words, spans = tokens(text)
    starts = [m.start() for m in spans]
    scan, boxes = read_tsv(raw)
    matched = {}
    for tag,a,b,c,d in Levenshtein.opcodes(words,scan):
        if tag == 'equal':
            matched.update(zip(range(a,b),range(c,d)))
    for row in rows:
        x,y = bisect_left(starts,row['a']),bisect_left(starts,row['b'])
        left = next((x-i for i in range(1,11) if x-i in matched),None)
        right = next((y+i for i in range(10) if y+i in matched),None)
        if left is None or right is None:
            yield row['id'],row['page_id'],'','unknown',-1,0,0,'',0,'no_anchor'
            continue
        a,b = matched[left]+1,matched[right]
        l,r = 1,1
        while l<12 and matched.get(left-l)==a-1-l:
            l+=1
        while r<12 and matched.get(right+r)==b+r:
            r+=1
        direct = left == x-1 and right == y
        observed = ' '.join(scan[a:b])
        source = ' '.join(words[x:y])
        alt = normalized(row['alternate'])
        support = 'original' if observed==source else 'alternate' if observed==alt else 'other'
        if not direct:
            support = 'unknown'
        group = boxes[a:b] or [boxes[a-1],boxes[b]]
        line = group[len(group)//2][4]
        group = [v for v in group if v[4]==line]
        conf = min(v[5] for v in group)
        rect = min(v[0] for v in group),min(v[1] for v in group),max(v[2] for v in group),max(v[3] for v in group)
        quality = 'exact'
        if not direct or b-a>6:
            quality = 'approx'
        elif boxes[a-1][4] != boxes[b][4]:
            quality = 'wrap'
        elif l+r<4 or all(len(w)<2 for w in scan[a-l:a]+scan[b:b+r]):
            quality = 'weak'
        yield (row['id'],row['page_id'],observed[:96],support,conf,l,r,
               ','.join(map(str,rect)),line,quality)


def connect(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)


def collect(db, dest, files):
    db.row_factory = sqlite3.Row
    dest.executescript(SCHEMA)
    seen = {r[0] for r in dest.execute('SELECT DISTINCT page_id FROM queue_reads')}
    available = {f.stem for f in files.glob('*.tsv')} - seen
    pages = defaultdict(list)
    for r in db.execute(PENDING):
        if r['page_id'] in available:
            pages[r['page_id']].append(r)
    for pid,rows in pages.items():
        text = db.execute("SELECT corpus_text FROM corpus_at_science_v1 WHERE page_id=?",(pid,)).fetchone()[0]
        raw = (files/(pid+'.tsv')).read_text(encoding='utf8')
        dest.executemany("INSERT INTO queue_reads VALUES(?,?,?,?,?,?,?,?,?,?)",align(text,raw,rows))
    dest.commit()
    print(len(pages),dest.execute('select count(*) from queue_reads').fetchone()[0])


if __name__ == '__main__':
    import sys
    files = Path(sys.argv[2])
    collect(connect(sys.argv[1]),sqlite3.connect(files/'proof.sqlite'),files)
