"""Classify disagreements against the frozen baseline. No majority-based edits."""
from collections import defaultdict
import re
from .finish_scan import BASE, OPEN
from .science import tokens, LAYER, UNIT, REL, ROMAN

def norm(t):
    return ' '.join(tokens(t)[0])

def within(s,t):
    return bool(s) and ' '+s+' ' in ' '+t+' '

NUM=re.compile(r'\d+(?:\.\d+)?')
KEY=re.compile(r'(?:не|ни|нет|без|до|под|над|выше|ниже|верхн\w*|нижн\w*|перекры\w*|подстила\w*|прореза\w*|непотревож\w*|отсутств\w*)')
MEASURE=re.compile(r'(?<!\w)(\d+(?:\.\d+)?) *(м|см|мм|мт|км|метр\w*|сантиметр\w*|шт|%)(?!\w)')
YEAR=re.compile(r'(?<!\d)[12]\d{3}(?!\d)')
CONFUSE=str.maketrans('іiолзб','110436')

def canonical(x):
    return tuple(s.translate(str.maketrans('хі','xi')) if ROMAN.fullmatch(s) else
                 s for s in x.split())

def numeric(x):
    return tuple(NUM.findall(x))

def signs(x):
    return tuple(s for s in x.split() if LAYER.fullmatch(s) or KEY.fullmatch(s) or UNIT.fullmatch(s)
                 or ROMAN.fullmatch(s) or NUM.fullmatch(s) or s in ('-','№','н','э','эры'))

def rules(r):
    a,b,p,t,f,u,v=map(norm,(r['original'],r['alternate'],r['isolated'],r['observed'],
                            r['focus'],r['reading'],r['line']))
    qa=r['quality'] in ('exact','weak','wrap')
    old,new=numeric(a),numeric(b)
    flags=set(r['types'].split(','))
    text=r['page_type']=='Текст'
    valid=r['method'] in ('new','reuse')
    score=r['certainty']
    def votes(token):
        return (int(qa and token==t and bool(token)),int(within(token,p)),int(within(token,f)))
    A,B=votes(a),votes(b)
    hit_a,hit_b=sum(A),sum(B)
    # Opposite values in the same OCR box (e.g. the two ends of a range)
    # cannot count unconditionally as evidence for one of them.
    dual=any(within(a,s) and within(b,s) for s in (p,f))
    if r['decision']=='uncertain':
        return 'prior_doubt',True
    if not valid:
        return 'no_location',False
    if canonical(a)==canonical(b):
        return 'normalized',False
    if hit_a>=2 and not hit_b and (A[1] or score>=50):
        return 'concordant',False
    if a and a==f and score>=82 and hit_b==0 and (within(a,u) or within(a,t)):
        return 'context',False
    if not dual and b and hit_b>=2 and not hit_a:
        return 'alternative',True
    if not dual and a and b and A[1] and A[2] and not (B[1] or B[2]):
        return 'concordant',False
    if old and old==new and signs(a)==signs(b):
        return 'same_markers',False
    focus=numeric(f)
    pp=numeric(p)
    if old and old==pp==focus and not (set(new)-set(old)) & set(focus):
        if not (flags & {'relation','era','layer','scale','period'}):
            return 'same_numbers',False
    if not dual and new and new!=old and focus==new and score>=55 and (
            pp==new or (qa and numeric(t)==new) or (old and all(within(n,u) for n in new) and not any(within(n,u) for n in old))):
        return 'variant_number',True
    if old and len(old)==1 and len(pp)==1 and pp==focus and pp!=old and score>=70 and not within(old[0],v):
        return 'third_number',True
    if 'depth' in flags or 'unit' in flags:
        if len(focus)==1 and focus!=old and score>=57 and (focus==new or
           (old and ('.' in old[0] or '.' in focus[0]) and any(m[0]==focus[0] for m in MEASURE.findall(v)))):
            return 'measure',True
    if flags & {'year','era','period'}:
        if (len(YEAR.findall(f))==1 and YEAR.findall(f)[0] not in a and score>=40
            or 'era' in flags and ('до' in (a,b) or 'до н' in v)
            or b and ROMAN.fullmatch(b) and len(b)>1 and within(b,f) and not within(a,f)):
            return 'chronology',True
    if flags & {'relation','layer'}:
        if ((KEY.fullmatch(a) or KEY.fullmatch(b)) and (hit_b or within(b,v) or not hit_a)
            or (LAYER.fullmatch(b) or REL.fullmatch(b)) and not hit_a and (B[2] or (B[1] and within(b,v)))):
            return 'strata',True
    if a and b and not dual and B[2] and not A[2] and score>=74 and (
            B[0] or B[1] or ('scale' in flags and UNIT.fullmatch(b)) or
            (new and old!=new and text and f==b and not within(a,v))):
        return 'target',True
    # A missing vertical stroke can change a century even when a short
    # Roman numeral is also present at the other end of the range.
    if flags & {'period','era'} and (ROMAN.fullmatch(a) or ROMAN.fullmatch(b)) and max(len(a),len(b))>=2 and max(len(a),len(b))<=6:
        return 'roman',True
    if flags & {'year','era'} and (YEAR.search(a) or YEAR.search(b)) and a!=b:
        return 'date_check',True
    if flags & {'relation','layer'} and (KEY.fullmatch(a) or KEY.fullmatch(b)):
        return 'position',True
    if flags & {'depth','scale','unit'} and ('.' in a+b or 'depth' in flags and (old or new)) and old!=new:
        if (len(a)<=9 and len(b)<=9 and old and new or len(old)==1 and (pp or focus) and old not in (pp,focus)):
            return 'decimal',True
    if old!=new and new and len(new)==1 and len(new[0])>=2 and new==focus==pp and not within(a,v):
        return 'number_check',True
    if not a and not hit_b and qa and not t and not within(b,v) and not within(b,u):
        return 'unsupported_insertion',False
    if dual:
        return 'shared_region',False
    if hit_a and not hit_b:
        return 'weak_support',False
    if not v and not f:
        return 'no_reading',False
    return 'conflict',False

def classify(db):
    overrides=defaultdict(list)
    for table in ('queue_visual','science_decisions'):
        for pid,s,n in db.execute(f'SELECT page_id,start,length(old) FROM {table} WHERE old<>new'):
            overrides[pid].append((s,s+n))
    query="""SELECT x.*,q.decision,v.observed,v.quality,g.reading,g.isolated,z.focus,z.line,z.certainty,
             z.method,z.bounds AS region,p.pdf_page,p.serial,sp.page_type""" + BASE + """
             JOIN reruns z USING(id) JOIN science_pages sp USING(page_id)""" + OPEN + " ORDER BY x.id"
    for r in db.execute(query):
        a,b=r['a'],r['b']
        if any((s<b and e>a) or (a==b and s<=a<e) for s,e in overrides[r['page_id']]):
            yield r,'earlier_edit',False
        else:
            signal,select=rules(r)
            yield r,signal,bool(select)
