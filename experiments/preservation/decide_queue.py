"""Separate normalization and duplicate signals from scan evidence. Never auto-edit text."""
import re
from .science import tokens, UNIT, LAYER, REL as DIRECTION, DEPTH, COUNT, TIME

EQUIV = str.maketrans('хі','xi')
GLYPHS = str.maketrans('оoзбiіӏ','0036111')
ROMAN = re.compile(r'[ivxхі]{1,6}')
NUMBER = re.compile(r'\d+(?:[.]\d+)?')
MEAS = re.compile(r'(?:м|см|мм|дм|км|мт|г|гр|кг|шт|вв|в|гг)')
REL = re.compile(r'не|нет|над|под|выше|ниже|без|сло[яийеюв]|пласт[а-я]*|горизонт[а-я]*')


def compact(s):
    return ' '.join(tokens(s)[0])


def equivalent(a,b):
    if a==b:
        return True
    if ROMAN.fullmatch(a) and ROMAN.fullmatch(b):
        return a.translate(EQUIV)==b.translate(EQUIV)
    return False


def present(target, transcript):
    if not target:
        return False
    return ' '+target+' ' in ' '+transcript+' '


def evaluate(r):
    a,b = compact(r['original']),compact(r['alternate'])
    pp,iso = compact(r['reading']),compact(r['isolated'])
    hyp = r['support']
    good = r['quality'] in ('exact','wrap','weak')
    hit_a = present(a,pp)
    hit_b = present(b,pp)
    iso_a,iso_b = present(a,iso),present(b,iso)
    if equivalent(a,b):
        return 'format',0
    if not r['bounds']:
        return 'unplaced',0
    # Screen records only. A high score is a priority, never an accuracy estimate.
    if good and hyp=='original' and a and (iso_a or hit_a) and not (iso_b and b!=a):
        if (MEAS.fullmatch(a) and not MEAS.fullmatch(b) and not any(c.isdigit() for c in b)
                or NUMBER.fullmatch(a) and a==b.translate(GLYPHS)
                or REL.fullmatch(a) and b and not REL.fullmatch(b) and not any(c.isdigit() for c in b)):
            return 'artifact',0
        return 'supported',0
    if good and hyp=='original' and not a and b and not hit_b and not iso_b and r['quality']=='exact':
        return 'no_insert',0
    if good and hyp=='alternate' and b and (iso_b or hit_b) and not iso_a:
        vote = 2 if iso_b and hit_b else 1
        vote += int(r['confidence']>=55)+int(r['score']>=0.82)
        vote += int(r['quality']=='exact')
        return 'competing', vote
    if good and a and hyp=='original' and not hit_b:
        return 'one_reading',0
    if a and iso_a and not iso_b and hit_a:
        return 'regional',0
    if not b and hyp=='alternate' and r['quality']=='exact' and a and not hit_a:
        return 'deletion',0
    if good and iso_b and hit_b and not hit_a:
        return 'regional_alt',1
    return 'conflict' if good else 'alignment',0


def candidate(r,status,score):
    """Candidates for extra visual adjudication. Exclude no record from the machine screen."""
    a,b = compact(r['original']),compact(r['alternate'])
    # Polarity, era, and possible decimal shifts deserve a scan even without two votes.
    types=set(r['types'].split(','))
    if r['bounds'] and status not in ('format','before'):
        if 'relation' in types and {a,b} & {'не','нет','но','над','под','перед','ниже','выше'}:
            return True
        if 'era' in types and 'до' in (a,b):
            return True
        if ('depth' in types and NUMBER.fullmatch(a) and NUMBER.fullmatch(b)
                and ('.' in a) != ('.' in b) and status not in ('supported','regional')):
            return True
    if status in ('format','artifact','supported','no_insert','before'):
        return False
    if status not in ('competing','regional_alt','deletion'):
        return False
    if len(b)>16 or len(a)>25:
        return False
    scientific = bool(types & {'depth','period','era','relation','year','unit','scale','count','layer'})
    numeric = bool(NUMBER.fullmatch(b))
    malformed = numeric and not NUMBER.fullmatch(a)
    if status=='deletion':
        return (a in ('нет','не','без','над','под') and 'relation' in types)
    if status=='regional_alt':
        return r['engines'].startswith('p,t') and scientific and (numeric or MEAS.fullmatch(b) is not None)
    if REL.fullmatch(b) and ('relation' in types or 'layer' in types):
        return score>=3
    if 'period' in types and ROMAN.fullmatch(b) and a.translate(EQUIV)!=b.translate(EQUIV):
        return score>=3
    if r['engines'].startswith('p,t') and scientific and score>=2:
        return True
    if 'scale' in types and MEAS.fullmatch(b) and not MEAS.fullmatch(a):
        return score>=4
    if not numeric:
        return False
    if scientific and score>=3 and (not malformed or (a and a.translate(GLYPHS)!=b) or 'depth' in types):
        return True
    if r['page_type']=='Таблица' and not scientific:
        return score==5 and a and a.isdigit()
    return score>=4 and a and a.translate(GLYPHS)!=b


def payload(t):
    return [w.translate(EQUIV) if ROMAN.fullmatch(w) else w for w in t.split() if
            NUMBER.fullmatch(w) or ROMAN.fullmatch(w) or UNIT.fullmatch(w) or
            DIRECTION.fullmatch(w) or LAYER.fullmatch(w) or DEPTH.fullmatch(w) or
            COUNT.fullmatch(w) or TIME.fullmatch(w) or w in ('до','н','э','эры','нашей','№','-')]


def extra(row, status):
    if status in ('before','format','supported','artifact','no_insert','regional','one_reading','unplaced'):
        return ''
    a,b = compact(row['original']),compact(row['alternate'])
    if a and b and payload(a)==payload(b) and any(NUMBER.fullmatch(t) for t in payload(a)):
        return 'same_marks'
    types=set(row['types'].split(','))
    scientific = bool(types & {'depth','period','era','relation','year','unit','scale','count','layer'})
    line, word = compact(row['reading']),compact(row['isolated'])
    observed = row['observed']
    # Require unique contrast for strings containing numbers. Variants with
    # several different numbers on a single line can be neighbouring columns.
    na,nb=NUMBER.findall(a),NUMBER.findall(b)
    if na and nb and na!=nb and len(na)==len(nb)==1:
        x,y = na[0],nb[0]
        if present(x,word) and present(x,line) and not present(y,word) and not present(y,line):
            return 'regional_number'
        if present(y,word) and not present(x,word) and (present(y,line) or present(y,observed)):
            if scientific or (row['quality'] in ('exact','wrap') and row['score']>=0.75):
                return 'alternative_number'
        if (scientific and not present(x,line) and present(y,line) and
                row['quality'] in ('exact','wrap') and len(NUMBER.findall(line))<=3):
            return 'alternative_line'
        if NUMBER.fullmatch(a) and NUMBER.fullmatch(b) and types & {'year','depth','unit'}:
            return 'measurement'
    if (types & {'year','period','era','depth','relation'} and
            (NUMBER.fullmatch(b) or ROMAN.fullmatch(b) or DIRECTION.fullmatch(b))
            and present(b,word) and not present(a,word) and present(b,line) and a and not present(a,line)):
        return 'alternative_term'
    if (types & {'unit','depth','count','scale'} and
            (NUMBER.fullmatch(b) or UNIT.fullmatch(b)) and status=='competing' and a
            and not present(a,line) and present(b,word) and present(b,line)):
        return 'alternative_term'
    return ''


def safety_check(row, status):
    if status in ('before','format','supported','artifact','no_insert','regional','one_reading','unplaced','regional_number','same_marks'):
        return False
    types=set(row['types'].split(','))
    a,b = compact(row['original']),compact(row['alternate'])
    line=compact(row['reading'])
    if types & {'depth','period','era','relation','year','unit','layer'} and status in ('competing','regional_alt'):
        return True
    if not types & {'depth','year','period','relation','era','layer'}:
        return False
    if 'depth' in types:
        values=NUMBER.findall(a)
        if values and NUMBER.findall(line) and any(x not in NUMBER.findall(line) for x in values):
            return True
        if NUMBER.fullmatch(b) and not a and present(b,line):
            return True
    if 'year' in types:
        dates = re.findall(r'(?<!\d)[12]\d{3}(?!\d)',line)
        if len(dates)==1 and dates[0] not in a:
            return True
    if types & {'period','era'} and (ROMAN.fullmatch(b) and len(b)>1 and present(b,line) or ROMAN.fullmatch(a) and ROMAN.fullmatch(b) and len(a+b)>3 and a.translate(EQUIV)!=b.translate(EQUIV)):
        return True
    if 'relation' in types and (REL.fullmatch(a) or REL.fullmatch(b)):
        return True
    return False


def decide(db):
    query = """SELECT x.*,v.observed,v.support,v.confidence,v.quality,v.l,v.r,
        g.reading,g.score,g.isolated,g.bounds,g.positioning,p.page_type
        FROM science_diffs x JOIN queue_reads v USING(id,page_id)
        JOIN region_reads g USING(id) JOIN science_pages p USING(page_id)
        LEFT JOIN science_decisions d USING(id)
        WHERE d.id IS NULL ORDER BY x.page_id,x.a,x.b,x.id"""
    previous = {}
    for pid,start,size in db.execute('SELECT page_id,start,length(old) FROM science_decisions WHERE old<>new'):
        previous.setdefault(pid,[]).append((start,start+size))
    groups = {}
    for row in db.execute(query):
        status,score = evaluate(row)
        pid,a,b=row['page_id'],row['a'],row['b']
        key=(pid,a,b)
        lead=groups.setdefault(key,row['id'])
        if any(start<b and end>a or a==b and start<=a<end for start,end in previous.get(pid,())):
            status,score='before',0
        chosen = bool(candidate(row,status,score))
        if not chosen:
            more = extra(row,status)
            if more:
                status = more
                chosen = more.startswith('alternative') or more=='measurement'
        yield row,lead,status,score,bool(chosen or safety_check(row,status))
