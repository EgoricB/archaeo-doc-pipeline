"""Read the same region from a higher-resolution PDF render with the local Cyrillic recognizer."""
from collections import defaultdict
from pathlib import Path
import hashlib
import json
import sqlite3

import cv2
import numpy as np
import onnxruntime as rt
import pypdfium2 as pdf
from .reconcile import align, connect, read_tsv, PENDING, SCHEMA
from rapidfuzz.distance import Levenshtein

REGIONS = """
CREATE TABLE IF NOT EXISTS region_reads (
 id INTEGER PRIMARY KEY, bounds TEXT, reading TEXT, score REAL, isolated TEXT,
 isolated_score REAL, region_hash TEXT, positioning TEXT
);
"""


class Recognizer:
    def __init__(self, path):
        opt = rt.SessionOptions()
        opt.intra_op_num_threads = 1
        opt.inter_op_num_threads = 1
        self.session = rt.InferenceSession(str(path), opt, providers=['CPUExecutionProvider'])
        self.name = self.session.get_inputs()[0].name
        self.keys = [''] + self.session.get_modelmeta().custom_metadata_map['character'].splitlines() + [' ']
        if len(self.keys) != self.session.get_outputs()[0].shape[-1]:
            raise ValueError('Unexpected OCR character set')

    def predict(self, im):
        if not im.size:
            return '',0.
        width = max(12, min(1600, int(48*im.shape[1]/im.shape[0])))
        resized = cv2.resize(im,(width,48),interpolation=cv2.INTER_LINEAR)
        x = np.tile(resized.astype('float32')/127.5-1, (1,3,1,1))
        pred = self.session.run(None,{self.name:x})[0][0]
        ids = pred.argmax(axis=1)
        keep = (ids!=0) & (ids!=np.roll(ids,1))
        keep[0] = ids[0]!=0
        if not keep.any():
            return '',0.
        return ''.join(self.keys[j] for j in ids[keep]),round(float(pred[keep].max(axis=1).mean()),4)


def positions(text, words, boxes):
    def letters(s):
        return ''.join(c for c in s.lower() if c.isalnum())
    raw = ''.join(map(letters, words))
    if not raw:
        return lambda _: None
    ids = [i for i,w in enumerate(words) for _ in letters(w)]
    offsets = [0]
    for ch in text:
        offsets.append(offsets[-1]+int(ch.isalnum()))
    mapping = {}
    for tag,a,b,c,d in Levenshtein.opcodes(letters(text),raw):
        if tag == 'equal':
            mapping.update(zip(range(a,b),range(c,d)))
    def locate(row):
        start,end = offsets[row['a']],offsets[row['b']]
        left = next((mapping[i]+1 for i in range(start-1,start-36,-1) if i in mapping),None)
        right = next((mapping[i] for i in range(end,end+35) if i in mapping),None)
        if left is None or right is None or right-left > 40:
            return None
        return ids[min(left,len(ids)-1)],ids[max(left,right-1)] if left<len(ids) else ids[-1]
    return locate


def region(image, row, result, words, boxes, locate, model):
    _,_,observed,support,_,l,r,box,line,quality = result
    factor = image.shape[1]/1216
    loc = 'token'
    if quality in ('approx','no_anchor'):
        match = locate(row)
        if not match:
            return row['id'],'','',0,'',0,'','unplaced'
        first,last = match
        line = boxes[first][4]
        group = [v for v in boxes[first:last+1] if v[4]==line]
        x,y,X,Y = min(v[0] for v in group),min(v[1] for v in group),max(v[2] for v in group),max(v[3] for v in group)
        loc = 'character'
    else:
        x,y,X,Y = map(int,box.split(','))
    lineboxes = [v for v in boxes if v[4]==line and v[3]-v[1]>=7 and v[2]-v[0]>=3]
    if not lineboxes or Y-y>110 or X-x>735:
        return row['id'],'','',0,'',0,'','bad_geometry'
    neighbors = [b for b in lineboxes if x-165 < b[2] and b[0] < X+165 and b[3]-b[1]<85]
    if not neighbors:
        return row['id'],'','',0,'',0,'','bad_geometry'
    y0 = min(y, int(np.median([v[1] for v in neighbors])))
    y1 = max(Y, int(np.median([v[3] for v in neighbors])))
    pad = max(3,round(.20*(y1-y0)))
    def area(x1,x2):
        return (max(0,round((x1-4)*factor)),max(0,round((y0-pad)*factor)),
                min(image.shape[1],round((x2+5)*factor)),min(image.shape[0],round((y1+pad)*factor)))
    a,b,c,d = area(max(x-265,min(v[0] for v in neighbors)),min(X+265,max(v[2] for v in neighbors)))
    aa,bb,cc,dd = area(x,X)
    crop = image[b:d,a:c]
    if crop.size < 40:
        return row['id'],'','',0,'',0,'','bad_geometry'
    reading, score = model.predict(crop)
    iso, confidence = model.predict(image[bb:dd,aa:cc])
    return (row['id'],json.dumps([a,b,c,d,aa,cc]),reading,score,iso,confidence,
            hashlib.sha256(crop.tobytes()).hexdigest(),loc)


def work(db, dest, files, model, follow=False):
    import time
    db.row_factory = sqlite3.Row
    dest.execute('PRAGMA journal_mode=WAL')
    dest.execute('PRAGMA synchronous=NORMAL')
    dest.executescript(SCHEMA+REGIONS)
    cv2.setNumThreads(1)
    pending = defaultdict(dict)
    for row in db.execute(PENDING+' ORDER BY x.page_id,x.id'):
        pending[row['page_id']][row['id']] = row
    raw = {pid:t for pid,t in db.execute('select page_id,corpus_text from corpus_at_science_v1') if pid in pending}
    locations = {pid:(sid,num) for pid,sid,num in db.execute('select page_id,serial,pdf_page from pages')}
    done = {r[0] for r in dest.execute('select distinct page_id from queue_reads join region_reads using(id)')}
    while True:
        pages = defaultdict(list)
        for pid in pending.keys()-done:
            if (files/(pid+'.tsv')).exists():
                sid, num = locations[pid]
                pages[sid].append((num,pid))
        for sid, items in pages.items():
            with pdf.PdfDocument(files/f'{sid}.pdf') as doc:
                for num,pid in sorted(items):
                    seq = pending[pid]
                    text = raw[pid]
                    tsv = (files/(pid+'.tsv')).read_text(encoding='utf8')
                    words, boxes = read_tsv(tsv)
                    locate = positions(text,words,boxes)
                    aligned = list(align(text,tsv,seq.values()))
                    page = doc[num-1]
                    bm = page.render(scale=1984/page.get_width(), grayscale=True)
                    im = bm.to_numpy().reshape(bm.height,bm.width)
                    data = [region(im,seq[r[0]],r,words,boxes,locate,model) for r in aligned]
                    bm.close()
                    page.close()
                    with dest:
                        dest.executemany('INSERT OR REPLACE INTO queue_reads VALUES(?,?,?,?,?,?,?,?,?,?)',aligned)
                        dest.executemany('INSERT INTO region_reads VALUES(?,?,?,?,?,?,?,?)',data)
                    done.add(pid)
                    if len(done)%500==0:
                        print('Read',len(done),flush=True)
        if not follow or len(done)==len(pending) or (files/'stop').exists():
            break
        time.sleep(8)
    print('Finished',len(done),len(pending))


if __name__ == '__main__':
    import sys
    root = Path(sys.argv[2])
    work(connect(sys.argv[1]),sqlite3.connect(root/'proof.sqlite',timeout=40),
         root,Recognizer(sys.argv[3]),'--follow' in sys.argv)
