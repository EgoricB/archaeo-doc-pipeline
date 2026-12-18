"""Versioned audit of the text actually available in DAR. No automatic corrections."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re
import sqlite3
import sys
from pathlib import Path
from rapidfuzz.distance import Levenshtein

TOKEN = re.compile(r'\d+(?:[.,]\d+)?|[а-яёa-zі]+|[-–—−]|№|[%°]', re.I)
ROMAN = re.compile(r'[ivxхі]{1,7}')
TIME = re.compile(r'в(?:в|ек[а-я]*)?|тыс|тысячелет[а-я]*|столет[а-я]*|гг?|год[а-я]*|лет')
UNIT = re.compile(r'(?:м[мт]?|см|км|дм|метр[а-я]*|сантиметр[а-я]*|килограмм[а-я]*|кг|гр|грамм[а-я]*|шт|%|°)')
LAYER = re.compile(r'(?:сло[йяюеив][а-я]*|просло[йе][а-я]*|пласт(?:а|у|е|ы|ов|ом|ами|ах)?|материк[а-я]*|горизонт[а-я]*|напластован[а-я]*|стратиграф[а-я]*)')
REL = re.compile(r'(?:не|нет|без|под|над|выше|ниже|верхн[а-я]*|нижн[а-я]*|средн[а-я]*|перв[а-я]*|втор[а-я]*|трет[а-я]*|четверт[а-я]*|перекры[а-я]*|залега[а-я]*|подстила[а-я]*|прореза[а-я]*|наруш[а-я]*|отсутств[а-я]*|смеша[а-я]*)')
DEPTH = re.compile(r'(?:глубин[а-я]*|глуб|толщин[а-я]*|мощност[а-я]*|глубин[а-я]*|глубже|мощн|глубиною)')
COUNT = re.compile(r'(?:погребени[а-я]*|курган[а-я]*|ям[а-я]*|облом[а-я]*|сосуд[а-я]*|костяк[а-я]*|могил[а-я]*|кв|квадрат[а-я]*|фрагмент[а-я]*|наход[а-я]*|черепк[а-я]*|бус[а-я]*|монет[а-я]*)')
KINDS = ('number', 'date', 'strata')
TRANS = str.maketrans('хі','xi')


def tokens(text):
    spans = list(TOKEN.finditer(text or ''))
    words = []
    for m in spans:
        v = m[0].lower().replace(',', '.').replace('ё', 'е')
        words.append('-' if v in '–—−' else v)
    return words, spans


def fields(t):
    # Categories may overlap. Dates include years of work and citations.
    found = defaultdict(list)
    for i, v in enumerate(t):
        digit = v[0].isdigit()
        roman = ROMAN.fullmatch(v)
        core = LAYER.fullmatch(v)
        if not (digit or roman or core or v in ('до', 'нашей', 'н')):
            continue
        if core:
            found[i].append(('strata', 'layer', v))
            for j in range(max(0, i-3), min(i+4, len(t))):
                if REL.fullmatch(t[j]) or t[j][0].isdigit() or ROMAN.fullmatch(t[j]):
                    found[j].append(('strata', 'relation', t[j].translate(TRANS)))
        if v in ('до', 'нашей', 'н') and ' '.join(t[i:i+4]).startswith(('до н э','до нашей эры','нашей эры','н э')):
            found[i].append(('date', 'era', v))
        if not (roman or digit):
            continue
        right = t[i+1:i+5]
        if len(right) >= 3 and right[0]=='-' and (right[1][0].isdigit() or ROMAN.fullmatch(right[1])):
            right = right[2:]
        unit = right[0] if right else ''
        if TIME.fullmatch(unit) and (digit or unit.startswith(('в','тыс','столет'))) or re.fullmatch('1[5-9][0-9]{2}|20[012][0-9]', v):
            found[i].append(('date', 'year' if len(v)==4 and digit else 'period', v.translate(TRANS)))
        if digit:
            around = t[max(0,i-5):i] + t[i+1:i+5]
            typ = 'unit' if UNIT.fullmatch(unit) else 'count' if any(COUNT.fullmatch(k) for k in around) else 'digit'
            found[i].append(('number', typ, v))
            if typ=='unit':
                found[i+len(t[i+1:i+5])-len(right)+1].append(('number','scale',unit))
            if any(DEPTH.fullmatch(k) for k in around):
                found[i].append(('strata','depth',v))
    return found


def examine(pid, text, versions):
    target, spans = tokens(text)
    primary = fields(target)
    counts = Counter(k for values in primary.values() for k,_,_ in values)
    gaps, votes = Counter(), defaultdict(list)
    for engine, raw in versions.items():
        if not raw:
            continue
        other, marks = tokens(raw)
        if target == other:
            continue
        secondary = fields(other)
        for k in KINDS:
            def bag(items):
                return Counter((ty,v) for entries in items.values() for cat,ty,v in entries if cat==k)
            a,b = bag(primary),bag(secondary)
            gaps[k] = max(gaps[k],sum((a-b).values()),sum((b-a).values()))
        if not other or not target or not (primary or secondary):
            continue
        ops = Levenshtein.opcodes(target,other)
        for j,(tag,x,y,u,v) in enumerate(ops):
            if tag=='equal' or max(y-x,v-u)>4 or j==0 or j+1==len(ops):
                continue
            left = ops[j-1]
            right = ops[j+1]
            if left.tag!='equal' or right.tag!='equal':
                continue
            l,r = left.src_end-left.src_start,right.src_end-right.src_start
            if min(l,r)<1 or l+r<4:
                continue
            sig = set((k,ty) for index,a,b in [(primary,x,y),(secondary,u,v)]
                      for z in range(a,b) for k,ty,_ in index.get(z,()))
            if not sig:
                continue
            start,end = spans[x].start(),spans[y-1].end() if x<y else spans[x].start()
            alt = raw[marks[u].start():marks[v-1].end()] if u<v else ''
            key=(start,end,' '.join(other[u:v]))
            votes[key].append((engine,min(l,10),min(r,10),alt,sorted(sig)))
    diffs=[]
    for (a,b,_), data in votes.items():
        sig = sorted(set(k for d in data for k in d[4]))
        diffs.append((pid,a,b,text[a:b],data[0][3],','.join(d[0] for d in data),
                      max(min(d[1],d[2]) for d in data),','.join(sorted({k for k,_ in sig})),
                      ','.join(sorted({ty for _,ty in sig}))))
    return json.dumps([counts,gaps],separators=(',',':')), diffs


def scan(db,out):
    out.execute("""CREATE TABLE science_pages(page_id TEXT PRIMARY KEY, body_hash TEXT,
                 page_type TEXT, engines TEXT, fields_json TEXT)""")
    out.execute("""CREATE TABLE science_diffs(id INTEGER PRIMARY KEY, page_id TEXT, a INTEGER,
                 b INTEGER, original TEXT, alternate TEXT, engines TEXT, flank INTEGER,
                 categories TEXT, types TEXT)""")
    source = 'corpus_at_science_v1' if db.execute("SELECT 1 FROM sqlite_master WHERE name='corpus_at_science_v1'").fetchone() else 'corpus_index'
    for pid,kind,text,pp,tess,alt in db.execute(f"""SELECT page_id,page_type,corpus_text,pp_text,
        tesseract_text,alt_text FROM {source} ORDER BY page_id"""):
        text = text or ''
        versions = {'p':pp,'t':tess,'a':alt}
        stats, rows = examine(pid,text,versions)
        engines = ''.join(k for k,v in versions.items() if v)
        out.execute('INSERT INTO science_pages VALUES(?,?,?,?,?)',
                    (pid,sha256(text.encode()).hexdigest(),kind,engines,stats))
        out.executemany('INSERT INTO science_diffs VALUES(NULL,?,?,?,?,?,?,?,?,?)',rows)
    out.execute("CREATE INDEX science_by_page ON science_diffs(page_id)")
    out.commit()


if __name__ == '__main__':
    source = sqlite3.connect(Path(sys.argv[1]).resolve().as_uri()+'?mode=ro', uri=True)
    dest = sqlite3.connect(sys.argv[2])
    scan(source,dest)
    print(dest.execute('select count(*),count(distinct page_id) from science_diffs').fetchone())
