"""Serial reproduction of the page and sparse passes, using local Tesseract 5."""
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import cv2
import pypdfium2 as pdf
from .reconcile import PENDING, align, connect, read_tsv
from .read_regions import positions, Recognizer, region, work


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(page, executable, folder, width, mode):
    bm = page.render(scale=width/page.get_width(), grayscale=True)
    try:
        ok, data = cv2.imencode('.png', bm.to_numpy())
        if not ok:
            raise ValueError('PNG encoding failed')
    finally:
        bm.close()
    result = subprocess.run([executable, 'stdin', 'stdout', '--tessdata-dir', str(folder),
                             '-l', 'rus', '--psm', str(mode), '-c', 'tessedit_create_tsv=1'],
                            input=data.tobytes(), stdout=subprocess.PIPE, check=True)
    lines = []
    for line in result.stdout.decode('utf8').splitlines():
        if line.startswith('5\t'):
            fields = line.split('\t', 11)
            for i in range(6, 10):
                fields[i] = str(round(int(fields[i])*1216/width))
            lines.append('\t'.join(fields))
    return '\n'.join(lines)


def run(db, folder, executable, model):
    db.row_factory = sqlite3.Row
    reports = defaultdict(dict)
    rows = {r['id']: r for r in db.execute(PENDING)}
    pages = {pid: (serial, num) for pid, serial, num in db.execute(
        'SELECT page_id,serial,pdf_page FROM pages')}
    for row in rows.values():
        pid = row['page_id']
        serial, num = pages[pid]
        reports[serial][pid] = num
    sources = []
    for serial, targets in sorted(reports.items()):
        path = folder / f'{serial}.pdf'
        expected, count = db.execute(
            'SELECT received_sha256,pdf_pages FROM reports WHERE serial=?', (serial,)).fetchone()
        with pdf.PdfDocument(path) as doc:
            if digest(path) != expected or len(doc) != count:
                raise ValueError(f'Check PDF {serial}')
            sources.append([serial, expected, count, datetime.now(timezone.utc).isoformat()])
            for pid, num in targets.items():
                dest = folder / (pid + '.tsv')
                if not dest.exists():
                    pg = doc[num-1]
                    tsv = read(pg, executable, folder, 1216, 6)
                    pg.close()
                    temp = dest.with_suffix('.tmp')
                    temp.write_text(tsv, encoding='utf8')
                    temp.replace(dest)
    hashes = dict(tesseract_fast=digest(folder/'rus.traineddata'), ppocr=digest(Path(model)))
    manifest = json.dumps(dict(sources=sources, models=hashes))
    dest = folder/'manifest.json'
    if dest.exists() and json.loads(dest.read_text())['models'] != hashes:
        raise ValueError('Use a new folder for different models')
    dest.write_text(manifest)
    out = sqlite3.connect(folder/'proof.sqlite')
    reader = Recognizer(model)
    work(db, out, folder, reader, False)
    out.execute('CREATE TABLE IF NOT EXISTS queue_fallback (id INTEGER PRIMARY KEY, previous TEXT, outcome TEXT)')
    jobs = defaultdict(list)
    for k, pid, prior in out.execute("""SELECT id,page_id,positioning FROM region_reads
            JOIN queue_reads USING(id) WHERE bounds='' AND id NOT IN (SELECT id FROM queue_fallback)"""):
        jobs[pid].append((k, prior))
    for pid, seq in jobs.items():
        serial, num = pages[pid]
        text = db.execute('SELECT corpus_text FROM corpus_at_science_v1 WHERE page_id=?', (pid,)).fetchone()[0]
        with pdf.PdfDocument(folder/f'{serial}.pdf') as doc, out:
            pg = doc[num-1]
            tsv = read(pg, executable, folder, 1540, 11)
            words, boxes = read_tsv(tsv)
            loc = positions(text, words, boxes)
            bm = pg.render(scale=1984/pg.get_width(), grayscale=True)
            im = bm.to_numpy().reshape(bm.height, bm.width)
            aligned = align(text, tsv, [rows[i] for i, _ in seq])
            for (k, prior), a in zip(seq, aligned, strict=True):
                r = region(im, rows[k], a, words, boxes, loc, reader)
                out.execute('INSERT INTO queue_fallback VALUES (?,?,?)', (k, prior, r[-1]))
                if r[1]:
                    out.execute('INSERT OR REPLACE INTO queue_reads VALUES(?,?,?,?,?,?,?,?,?,?)', a)
                    out.execute('INSERT OR REPLACE INTO region_reads VALUES(?,?,?,?,?,?,?,?)', r)
            bm.close()
            pg.close()
    out.close()


if __name__ == '__main__':
    run(connect(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
