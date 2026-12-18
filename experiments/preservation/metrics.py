"""DAR preservation audit. All detectors are deterministic proxies."""
from collections import Counter
import re
import unicodedata
from rapidfuzz.distance import Levenshtein as Lev
from razdel import sentenize
from experiments.quality.evaluate import normalized, edits

# Keep punctuation until after field extraction, particularly decimal delimiters.
PATS = {
    "measure": r"(?<!\d)(?<!\d[.,])\d+(?:[.,]\d+)?(?:\s*[-–—]\s*\d+(?:[.,]\d+)?)?\s*(?:мм|см|дм|км|м|мг|кг|грамм(?:ов|а)?)\b",
    "year": r"\b(?:1[5-9]\d\d|20[012]\d)\s*г(?:од(?:у|а|ом|ы)?|г)?\b",
    "century": r"\b[IVXХІ]{1,6}(?:\s*[-–—]\s*[IVXХІ]{1,6})?\s*(?i:в(?:в|ек(?:а|ов|ах|е)?)?)\b",
    "id": r"(?:№|(?i:\b(?:погребени[ея]|раскоп|курган|инв)\.?\s*№?))\s*\d+[а-яА-Я]?\b",
    "name": r"\b[А-ЯЁ]\.\s*(?:[А-ЯЁ]\.\s*)?[А-ЯЁ][а-яё]{2,}\b|\bАвтор\s*:\s*[А-ЯЁ][а-яё]{2,}\b",
    "place": r"\b(?:деревни|деревне|села|селу|у деревни|д\.|с\.|реки|р\.)\s+[А-ЯЁ][а-яё]{2,}\b",
    "ref": r"\b(?:рис|табл|черт|фиг|фото|илл)\.?\s*№?\s*(?:\d+[а-яА-Я]?|[IVX]+)\b",
    "neg": r"\b(?:не|нет|ни|без|отсутству(?:ет|ют)|отсутствовал[иоа]?)\b",
    "modal": r"\b(?:возможно|вероятно|по[- ]видимому|видимо|предположительно|несомненно|можно\s+(?:предположить|считать)|по всей вероятности)\b",
    "basis": r"\b(?:судя по|на основании|исходя из|позволя(?:ет|ют) (?:считать|отнести|датировать)|свидетельству(?:ет|ют) о)\b",
    "attribution": r"\b(?:по (?:мнению|словам|сообщению|указанию|данным|сведениям)|как (?:пишет|указывает|считает))\s+(?:(?:[а-я]\.\s*){1,2})?[а-я]{3,}\b",
}
RULES = {k:re.compile(v, 0 if k in ("place","name","id","century") else re.I) for k,v in PATS.items()}
CONTEXT = {"neg","modal","basis","attribution","ref"}
UNITS = list(RULES) + [k+"_ctx" for k in sorted(CONTEXT)]
WORD = re.compile(r"[а-яёa-z0-9]+", re.I)


def fields(text):
    text = re.sub(r"(?<=[а-яёa-z])[-‐\u00ad][ \t]*\r?\n[ \t]*(?=[а-яёa-z])", "", text or "", flags=re.I)
    text = " ".join(text.split())
    result = {k: Counter() for k in UNITS}
    for k, rule in RULES.items():
        for m in rule.finditer(text):
            val = re.sub(r"\s+", "", m[0].lower().replace("ё","е"))
            val = val.replace("–","-").replace("—","-").replace(",",".")
            if k == "century":
                val = val.replace("х","x").replace("і","i")
            result[k][val] += 1
            if k in CONTEXT:
                # A stricter local signature, never an assertion of semantic accuracy.
                chunk = re.split(r"[.!?;]", text[m.end():m.end()+100], 1)[0]
                tail = WORD.findall(chunk.lower().replace("ё","е"))
                if len(tail) >= 2:
                    result[k+"_ctx"][val+" "+" ".join(tail[:2])] += 1
    return result


def compare(a,b):
    common = sum((a & b).values())
    return dict(n=sum(a.values()), out=sum(b.values()), hit=common)


def dist(a,b):
    if not a:
        return dict(n=0, sub=0, ins=len(b), delete=0)
    return edits(a,b)


def sentences(s):
    return [v for seg in sentenize(s) if (v := " ".join(normalized(seg.text)))]


def strict(s):
    return " ".join(unicodedata.normalize("NFC",s).split())


def score(ref,hyp):
    a,b = normalized(ref), normalized(hyp)
    aa,bb = fields(ref),fields(hyp)
    vals = {"char":dist("".join(a),"".join(b)), "strict":dist(strict(ref),strict(hyp)),
            "word":dist(a,b), "sentence":dist(sentences(ref),sentences(hyp)),
            "digit":dist([x for x in a if x.isdigit()], [x for x in b if x.isdigit()]),
            "bag":compare(Counter(a),Counter(b))}
    vals.update({k:compare(aa[k],bb[k]) for k in UNITS})
    return vals, aa, bb


def literal_lines(ref,hyp):
    # Count exact contiguous token runs, respecting repeated source lines.
    text = " " + " ".join(normalized(hyp)) + " "
    lines = Counter(x for s in ref.splitlines() if (x := " ".join(normalized(s))))
    return dict(n=sum(lines.values()),
                hit=sum(min(n,len(re.findall("(?= "+re.escape(x)+" )",text))) for x,n in lines.items()))


def probe(r):
    # Closed grammar only. Never infer positive polarity from a missing qualifier.
    text = " ".join(r["reading"].lower().split())
    src = " ".join(r["reference"].lower().split())
    stem = r"\bв слое (\d+) (обнаружен|не обнаружен|возможно,? обнаружен) ([а-яё]+)\b"
    def fact(t):
        m = re.search(stem,t)
        if not m:
            return "", "abstain", ""
        return m[1], {"обнаружен":"asserted","не обнаружен":"negative",
                      "возможно обнаружен":"possible"}[m[2].replace(",","")], m[3]
    target, got = fact(src), fact(text)
    assert target[1] == r["mode"] and target[2] == r["obj"]
    def slots(t):
        patterns = [r"\bавтор:\s*([а-яё]+)\b",r"\bраскоп\s*№\s*(\d+)\b",
                    r"\bглубина слоя (\d+[.,]\d+\s*м)\b",r"\bрис\.\s*(\d+)\b"]
        return tuple(m[1].replace(".",",").replace(" ","") if (m:=re.search(p,t)) else "" for p in patterns)
    expected, seen = slots(src), slots(text)
    repaired = slots(re.sub(r"\bрис,\s*(?=\d)", "рис. ", text))
    assert all(expected)
    # Naive extraction reads everything between the layer and the verb as optional.
    lax = re.search(r"\bв слое (\d+) ((?:[а-яё]+,? ){0,2})обнаружен ([а-яё]+)\b",text)
    same = bool(lax and (lax[1],lax[3]) == (target[0],target[2]))
    return dict(total=1, mode_ok=int(got[1]==target[1]), fact=int(got==target),
                abstain=int(got[1]=="abstain"), wrong=int(got[1]!="abstain" and got!=target),
                false_positive=int(target[1]!="asserted" and got[1]=="asserted" and got[::2]==target[::2]),
                loose_false=int(same and target[1]!="asserted" and not set(normalized(lax[2])) & {"не","возможно"}),
                attributed=int(got==target and seen[:2]==expected[:2]),
                flexible=int(got==target and repaired==expected),
                complete=int(got==target and seen==expected),
                author=int(seen[0]==expected[0]), unit=int(seen[2]==expected[2]), link=int(seen[3]==expected[3]))
