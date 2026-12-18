"""Scientific edition of case 135. Reads the existing four-layer experiment."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import burial95
import zelentsova
from contextlib import closing

HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1] / 'dar-site' / 'case-135'
PDF = 'https://archaeolog.ru/media/reports/%D0%A0-1_%E2%84%96%20135.pdf'
SHA = 'ff3a9b8490d0570424c1141848ebd484b11d04afbcb4a510e4d185c97d6d06c8'
IDS = {str(n) for n in range(72, 106)} | {'77-а'}
# Vocabulary of index terms, not object identifications. Order breaks ties.
VOCAB = {
    'Монета': 'диргем=дирхем',
    'Останки': 'кость|кости|костей=кости;череп(?!о[кч]|к)=череп;челюст=челюсть;зуб=зубы;позвон=позвонки;фаланг=фаланги;ребро|р[её]бра=рёбра;ключиц=ключица',
    'Сосуды': 'горшо|горшк=горшок;сосуд=сосуд;кот[её]л=котёл;черепок|черепк=черепок;чаш[аи]=чаша;ковш=ковш',
    'Оружие и топоры': 'топор=топор;кельт=кельт;копь=копьё;дротик=дротик;стрел=стрелы;острог=острога',
    'Инструменты и утварь': 'нож=нож;огнив=огниво;кремен|кремн=кремень;пешн=пешня;шило=шило;серп=серп;пряслиц=пряслице;льяч=льячка;формоч=формочка;щипч=щипчики;брусок=брусок;коромысл=коромысло',
    'Пояс и застёжки': 'пояс=пояс;пряжк=пряжка;заст[её]ж=застёжка;ремн=ремень;кошел=кошелёк;обойм=обойма',
    'Украшения и костюм': 'привес=привеска;подвес=подвеска;бус=бусы;перст=перстень;браслет=браслет;венец|венчик=венец или венчик;гривн=гривна;височн=височное украшение;лунниц=лунница;бубен=бубенчик;кольц|колеч=кольцо;ожерел=ожерелье;блях=бляха;бляш=бляшка;жгут=жгут;убор=убор;колокольч=колокольчик;налобн=налобник;спирал=спираль;заколк=заколка;цепоч=цепочка',
    'Материалы и детали': 'кожи=кожа;дерева=дерево;стерж=стержень;пластинк=пластинка;крюч=крючок;цилиндр=цилиндр;проволок=проволока;обкладк=обкладка;ткани=ткань;доски=доска;воска=воск;рогож=рогожа',
}
PATTERNS = [(group, label, re.compile(expr)) for group, terms in VOCAB.items()
            for term in terms.split(';') for expr, label in [term.split('=')]]


def classify(text, previous):
    head = re.sub(r'^(?:[а-я]/|1/2)\s*', '', text.lower())
    title = re.split(r'[.,/(;]', head, maxsplit=1)[0].strip()
    if re.fullmatch(r'т\s*о\s*ж\s*е', title) and previous:
        return previous
    matches = [(m.start(), idx, tag, label) for idx, (tag, label, expr) in enumerate(PATTERNS)
               if (m := expr.search(title))]
    if not matches:
        return 'Без рубрики', '—'
    _, _, tag, label = min(matches)
    return tag, label


NUMBER = re.compile(r'погр\w*\.?\s*(?:коня\s*)?№?\s*(\d+)\b', re.I)
FILES = ('burials', 'arguments', 'items', 'sources')


def read_psv(name):
    with (HERE / (name + '.psv')).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f, delimiter='|'))


def parts(s):
    return s.split(',') if s else []


def catalogue(db):
    result = []
    owner, previous = '', ''
    for page, row, key, text, qty, place, note in db.execute(
            'SELECT * FROM inventory ORDER BY page, row_on_page'):
        if row == 1:
            owner, previous = '', ''
        place, note = (place or '').strip(), note or ''
        direct, extra = NUMBER.search(place), NUMBER.search(note)
        if direct:
            owner = direct[1]
            method = 'над ямой' if place.lower().startswith('над ') else 'номер'
        elif extra:
            owner, method = extra[1], 'примечание'
        elif place == '"' and owner:
            method = 'повтор'
        else:
            owner, method = '', 'без привязки'
        if owner and owner not in IDS:
            raise ValueError((key, owner))
        tag, term = previous = classify(text, previous)
        result.append(dict(item=key, page=page, line=row, burial=owner, method=method,
                           tag=tag, term=term, url=PDF + '#page=' + str(page)))
        if method in ('над ямой', 'примечание'):
            owner = ''
    return result


def assemble(db):
    assert db.execute("SELECT value FROM provenance WHERE name='pdf_sha256'").fetchone()[0] == SHA
    rows, args = read_psv('burials'), read_psv('arguments')
    items = catalogue(db)
    inv = {i['item']: i for i in items}
    assert len(items) == len(inv) == 654
    assert {r['id'] for r in rows} == IDS and len(rows) == 35
    texts = dict(db.execute("SELECT page,text FROM readings WHERE layer='visual'"))
    hashes = {n: hashlib.sha256(t.encode()).hexdigest() for n, t in texts.items()}
    refs = []

    def cite(group, key, role, pages):
        for n in pages:
            n = int(n)
            refs.append(dict(scope=group, ref=key, role=role, page=n,
                             url=PDF + '#page=' + str(n), reading_sha256=hashes[n]))

    for r in rows:
        key = r['id']
        assert set(parts(r['related'])) <= IDS
        desc = parts(r['pages'])
        assert all(9 <= int(p) <= 43 for p in desc)
        if key == '77-а':
            assert '№77-а' in texts[15]
        else:
            assert re.search(r'ПОГРЕБЕНИЕ №\s*' + key + r'\b', ''.join(texts[int(n)] for n in desc)), key
        for n in parts(r['coin']):
            assert n in desc and 'диргем' in texts[int(n)].lower()
        check = [inv[k] for k in parts(r['items'])]
        for i in check:
            assert i['burial'] == key or (key, i['item']) in {
                ('77-а', '77'), ('77-а', '92'), ('84', '72'), ('74', '290')}, i
        r['inventory_pages'] = ','.join(str(p) for p in sorted({i['page'] for i in check}))
        cite('burial', key, 'описание', desc)
        cite('burial', key, 'сопоставление', parts(r['synthesis']))
        cite('burial', key, 'опись', parts(r['inventory_pages']))
        r['source'] = PDF + '#page=' + desc[0]
    for a in args:
        assert set(parts(a['cases'])) <= IDS
        cite('argument', a['key'], 'основания', parts(a['pages']))
    assert [r['id'] for r in rows if r['coin']] == parts(next(a['cases'] for a in args if a['key'] == 'coins'))
    return dict(zip(FILES, (rows, args, items, refs)))


def save(db, data):
    # Existing historical tables are read-only for this step.
    for name in FILES:
        rows = data[name]
        columns = list(rows[0])
        fields = ','.join('"' + k + '" ' + ('INTEGER' if k in ('page','line') else 'TEXT')
                          + ' NOT NULL' for k in columns)
        pk = {'burials': 'id', 'items': 'item', 'arguments': 'key',
              'sources': 'scope,ref,role,page'}[name]
        table = 'dar135_' + name
        db.execute(f'CREATE TABLE IF NOT EXISTS {table} ({fields}, PRIMARY KEY ({pk}))')
        assert [x[1] for x in db.execute('PRAGMA table_info(' + table + ')')] == columns
        params = ','.join('?' for _ in columns)
        db.executemany(f'INSERT OR REPLACE INTO {table} VALUES ({params})',
                       [tuple(r[k] for k in columns) for r in rows])
        assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == len(rows)


def render(db, public, private):
    data = assemble(db)
    save(db, data)
    for name, rows in data.items():
        path = public / (name + '.csv')
        with path.open('w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=rows[0], delimiter=';', lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
        shutil.copyfile(path, private / path.name)
    compact = [[i[k] for k in ('item', 'page', 'burial', 'method', 'tag', 'term')] for i in data['items']]
    obj = dict(pdf=PDF, rows=data['burials'], args=data['arguments'], items=compact)
    blob = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    (public / 'atlas.js').write_text('const atlas135=' + blob + ';\n', encoding='utf-8', newline='\n')
    for f in ('atlas.js', 'field.js', 'field.css', 'style.css'):
        shutil.copyfile(public / f if f == 'atlas.js' else SITE / f, private / f)
    html = (SITE / 'index.html').read_text(encoding='utf-8')
    html = html.replace('lang="ru"', 'lang="ru" data-local="yes"')
    html = html.replace('href="../#pages/135"', 'href="LOCAL"')
    html = html.replace('href="../', 'href="https://egoricb.github.io/archaeo-doc-pipeline/')
    html = html.replace('href="LOCAL"', 'href="../index.html"')
    html = html.replace('<!--private-->', '<a download href="experiment.sqlite">SQLite</a>')
    (private / 'index.html').write_text(html, encoding='utf-8')
    burial95.export(db, public, private)
    zelentsova.export(db, public, private)
    print({name: len(v) for name, v in data.items()})


def install(archive, experiment):
    with closing(sqlite3.connect(experiment.resolve().as_uri() + '?mode=ro', uri=True)) as src:
        data = assemble(src)
        detail = burial95.assemble(src)
    with closing(sqlite3.connect(archive.resolve().as_uri() + '?mode=rw', uri=True)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        assert db.execute('SELECT received_sha256 FROM reports WHERE serial=135').fetchone()[0] == SHA
        same = db.execute("""SELECT p.pdf_page,i.row_on_page,i.item_key,i.description,i.quantity,i.found_at,i.note
            FROM dar_inventory135 i JOIN pages p USING(page_id) ORDER BY 1,2""").fetchall()
        with closing(sqlite3.connect(experiment.resolve().as_uri() + '?mode=ro', uri=True)) as src:
            assert same == src.execute('SELECT * FROM inventory ORDER BY page,row_on_page').fetchall()
        texts = dict(db.execute("""SELECT pdf_page,new_body FROM dar_visual_readings JOIN corpus_index
                                USING(page_id) WHERE serial=135"""))
        for ref in data['sources']:
            assert hashlib.sha256(texts[ref['page']].encode()).hexdigest() == ref['reading_sha256']
        save(db, data)
        burial95.save(db, detail, archive=True)
        zelentsova.save(db)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('experiment', type=Path)
    parser.add_argument('--install', type=Path)
    opt = parser.parse_args()
    if not __debug__ or opt.experiment.resolve().is_relative_to(HERE.parents[1]):
        parser.error('Use normal Python and an external case database')
    if opt.install:
        install(opt.install, opt.experiment)
    else:
        with closing(sqlite3.connect(opt.experiment.resolve().as_uri() + '?mode=rw', uri=True)) as db, db:
            db.execute('BEGIN')
            render(db, SITE, opt.experiment.parent)
