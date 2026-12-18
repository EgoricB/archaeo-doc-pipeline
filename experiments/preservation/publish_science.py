"""Export short scan decisions. Keep unchecked OCR fragments off the public site."""
import csv
import json
from pathlib import Path
import sqlite3
import sys


def publish(db, site):
    db.row_factory = sqlite3.Row
    records = [dict(r) for r in db.execute("""SELECT d.id,d.page_id,p.code,p.pdf_page,d.kind,
        d.old,d.new,d.reason,d.tier,d.url,d.pdf_sha256,d.recorded_at
        FROM science_decisions d JOIN page_index p USING(page_id)
        ORDER BY instr('SDNURFK',d.kind),d.page_id,d.id""")]
    if not records or any(len(r[k]) > 120 for r in records for k in ('old','new')):
        raise ValueError('Check public excerpts')
    with (site/'preservation-science.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer = csv.DictWriter(f, fieldnames=records[0].keys(),delimiter=';',lineterminator='\n')
        writer.writeheader()
        writer.writerows(records)
    data = [[r[k] for k in ('id','page_id','code','pdf_page','kind','old','new','reason','tier','url')]
            for r in records]
    (site/'science-data.js').write_text('const science = '+json.dumps(data,ensure_ascii=False,
                                     separators=(',',':'))+';\n',encoding='utf8')


if __name__ == '__main__':
    source = sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+'?mode=ro', uri=True)
    publish(source,Path(__file__).resolve().parents[2]/'dar-site'/'ocr')
