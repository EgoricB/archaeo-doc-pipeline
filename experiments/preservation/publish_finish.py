"""Public aggregate counts and short, visually checked readings only."""
from collections import Counter
import csv
import json
from pathlib import Path
import sqlite3
import sys


def publish(db, site):
    db.row_factory = sqlite3.Row
    stats = dict(db.execute('SELECT decision,count(*) FROM finish_result GROUP BY 1'))
    n, pages, sources, spans = db.execute("""SELECT count(*), count(distinct page_id),
        count(distinct serial),(SELECT count(*) FROM (SELECT DISTINCT x.page_id,x.a,x.b FROM finish_result JOIN science_diffs x USING(id))) FROM finish_result JOIN science_diffs USING(id)
        JOIN pages USING(page_id)""").fetchone()
    visual = [dict(r) for r in db.execute("""SELECT d.id,d.page_id,p.code,p.pdf_page,d.kind,
        d.old,d.new,d.reason,p.url,p.pdf_sha256,d.recorded_at
        FROM finish_visual d JOIN page_index p USING(page_id)
        ORDER BY instr('SDNURFKL',d.kind),d.page_id,d.id""")]
    if not visual or any(len(r[k])>140 for r in visual for k in ('old','new')):
        raise ValueError('Check excerpt lengths')
    for r in visual:
        for field in ('old', 'new'):
            r[field] = r[field].replace('\r\n', '\n').replace('\r','\n')
    rows=[[r[k] for k in ('id','page_id','code','pdf_page','kind','old','new','reason','url')] for r in visual]
    for r in visual:
        for k in ('old','new','reason'):
            if r[k].lstrip().startswith(('=','+','-','@')):
                r[k]="'"+r[k]
    with (site/'preservation-finish.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f, fieldnames=visual[0].keys(),delimiter=';',lineterminator='\n')
        writer.writeheader()
        writer.writerows(visual)
    info=dict(counts=stats,total=n,pages=pages,sources=sources,spans=spans,
              types=dict(Counter(r['kind'] for r in visual)),
              changed=db.execute('SELECT count(*) FROM dar_finish_review').fetchone()[0],
              checked_pages=len({r['page_id'] for r in visual}),
              checked_files=len({r['pdf_sha256'] for r in visual}),
              localized=db.execute("SELECT count(*) FROM finish_reads WHERE method IN ('reuse','new')").fetchone()[0],
              retry=db.execute("SELECT count(*) FROM finish_reads WHERE method='new'").fetchone()[0])
    data=json.dumps(dict(info=info,rows=rows),ensure_ascii=False,separators=(',',':'))
    (site/'finish-data.js').write_text('const finishData = '+data+';\n',encoding='utf8')
    print(json.dumps(info))


if __name__=='__main__':
    source=sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+'?mode=ro',uri=True)
    publish(source,Path(__file__).resolve().parents[2]/'dar-site'/'ocr')
