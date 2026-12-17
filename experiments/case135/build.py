"""Build the case register. Private outputs and public summaries stay separate."""
from pathlib import Path
import argparse
import csv
import hashlib
import shutil
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing

HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1] / "dar-site" / "case-135"
LAYERS = ["tesseract", "pp", "previous", "visual"]
LABELS = ["Tesseract", "PP-OCR", "Прежний текст", "Чтение по сканам"]
STUDENT = re.compile(r"(?<!\w)([А-ЯЁ][а-яё]{2,})\s+([А-ЯЁ])\.(?![а-яА-ЯёЁ])")
# Codex reading of the printed list, not an independent test sample.
ROSTER = """Воронина Н,Ефанова Л,Кашина Ф,Корнева Л,Короткова Ж,Курицина Л,Меркулова Н,Осокин Н,Правдина Л,Пузис Б,Рунова М,Рыбина Р,Тихонова М,Щенникова Л""".split(",")
# Contextual review, in order of PERSON spans. X = non-name, M = two signatures,
# U = uncertain reading, D = damaged name, P = single personal mention.
DECISIONS = dict(tesseract="XXXXXXXXX", pp="PPDXXXXX", previous="PPPDXXXXX",
                 visual="PPPPPXXUXXXPMMP")
REVIEW = dict(P="Одно имя", D="Имя искажено", M="Склеены две подписи",
              U="Чтение неуверенное", X="Не имя")
SECTIONS = ["Обложка", "Состав дела", "Отчёт", "Описание погребений", "Опись", "Справка", "Заверение"]
SCHEMA = """
CREATE TABLE readings(page INTEGER, layer TEXT, sha TEXT, text TEXT, PRIMARY KEY(page,layer));
CREATE TABLE hits(page INTEGER, layer TEXT, kind TEXT, start INTEGER, stop INTEGER,
  span TEXT, decision TEXT, FOREIGN KEY(page,layer) REFERENCES readings(page,layer));
CREATE TABLE roster(layer TEXT, page INTEGER, name TEXT, start INTEGER, stop INTEGER,
  agrees INTEGER, FOREIGN KEY(page,layer) REFERENCES readings(page,layer));
CREATE TABLE claims(id TEXT PRIMARY KEY, topic TEXT, page INTEGER, mode TEXT, statement TEXT,
  start INTEGER, stop INTEGER, anchor TEXT, context TEXT, sha TEXT);
CREATE TABLE comparisons(a TEXT REFERENCES claims, b TEXT REFERENCES claims, PRIMARY KEY(a,b));
CREATE TABLE inventory(page INTEGER, row_on_page INTEGER, item_key TEXT, description TEXT,
  quantity TEXT, found_at TEXT, note TEXT, PRIMARY KEY(page,row_on_page));
CREATE TABLE actors(page INTEGER, surface TEXT, role TEXT, status TEXT);
CREATE TABLE provenance(name TEXT PRIMARY KEY, value TEXT);
"""


def normalize(s):
    out, offsets, last = [], [], 0
    for m in re.finditer(r"(?<=[а-яё])-\s*\n\s*(?=[а-яё])|\s+", s):
        out.extend(s[last:m.start()])
        offsets.extend(range(last, m.start()))
        if m[0].isspace():
            out.append(" ")
            offsets.append(m.start())
        last = m.end()
    out.extend(s[last:])
    offsets.extend(range(last, len(s)))
    return "".join(out), offsets


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], delimiter=";", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def section(i):
    return SECTIONS[0 if i == 1 else 1 if i == 2 else 2 if i <= 8 else 3 if i <= 43
                    else 5 if i == 81 else 6 if i == 83 else 4]


def build(src, db, parsed, private, public):
    fingerprint = sha(json.dumps(parsed, separators=(",", ":")))
    if fingerprint != "dc072dac6aa1e218a17b9e3323b1191926866b0ee12b3dd5a0b9e7f3af8d9f9e":
        raise ValueError("Candidate set changed. Review PERSON decisions before releasing.")
    rows = src.execute("""SELECT pdf_page,tesseract_text,pp_text,old_body,new_body
       FROM dar_visual_readings JOIN corpus_index USING(page_id)
       WHERE serial=135 ORDER BY pdf_page""").fetchall()
    assert [r[0] for r in rows] == list(range(1, 84))
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(SCHEMA)
    versions = {k: [r[j] or "" for r in rows] for j, k in enumerate(LAYERS, 1)}
    pages = [dict(page=n, section=section(n)) for n in range(1, 84)]
    summary, types, audit = [], {}, []
    for layer in LAYERS:
        scores, counts = Counter(), Counter()
        generic, detected = [], []
        for n, (s, r) in enumerate(zip(versions[layer], parsed[layer], strict=True), 1):
            assert n == r["page"] and sha(s) == r["sha256"]
            db.execute("INSERT INTO readings VALUES(?,?,?,?)", (n, layer, sha(s), s))
            normalized, ix = normalize(s)
            persons = []
            for kind, a, b in r["hits"]:
                assert 0 <= a < b <= len(s)
                counts[kind] += 1
                decision = None
                if kind == "PERSON":
                    tag = DECISIONS[layer][sum(scores.values())]
                    scores[tag] += 1
                    decision = REVIEW[tag]
                    persons.append(normalize(s[a:b])[0])
                    audit.append(dict(layer=layer, page=n, start=a, stop=b,
                                      decision=decision, span=s[a:b]))
                db.execute("INSERT INTO hits VALUES(?,?,?,?,?,?,?)", (n, layer, kind, a, b, s[a:b], decision))
            matches = list(STUDENT.finditer(normalized))
            if len(matches) >= 3:
                for m in matches:
                    name = " ".join(m.groups())
                    db.execute("INSERT INTO roster VALUES(?,?,?,?,?,?)",
                               (layer, n, name, ix[m.start()], ix[m.end()-1]+1, int(n == 3 and name in ROSTER)))
                    detected.append((n, name))
            if n == 3:
                generic = [v.rstrip(".") for v in persons]
            pages[n-1][layer + "_chars"] = len(s)
            pages[n-1][layer + "_hits"] = len(r["hits"])
            pages[n-1][layer + "_person"] = len(persons)
        assert counts["PERSON"] == len(DECISIONS[layer])
        assert all(n == 3 for n, name in detected)
        roster = [name for n, name in detected]
        common = set(roster) & set(ROSTER)
        result = dict(layer=layer, nonempty=sum(bool(t.strip()) for t in versions[layer]),
                      hits=sum(counts.values()), candidates=counts["PERSON"],
                      **{tag: scores[tag] for tag in REVIEW},
                      base_students=len(set(generic) & set(ROSTER)),
                      proposed=len(roster), matched=len(common), reference=len(ROSTER))
        summary.append(result)
        types[layer] = counts
    write_csv(private / "person-review.csv", audit)
    roster = db.execute("SELECT name FROM roster WHERE layer='visual' ORDER BY start").fetchall()
    assert [r[0] for r in roster] == ROSTER
    for name in ROSTER:
        db.execute("INSERT INTO actors VALUES(3,?,?,?)", (name + ".", "Студент, участие в экспедиции", "список"))
    for n, surface, role, status in [
        (3, "Е.Н.Ерофеева", "Научный сотрудник музея, участница", "список"),
        (3, "Н.Я.Марра", "Имя в названии института", "участие не следует"),
        (3, "Дубынина", "Руководитель экспедиции", "отчёт"),
        (8, "Ефановой", "Доклад на конференции", "инициал в этом месте отсутствует"),
        (43, "Е. Ерофеева?", "Составление описания", "подпись предположительна"),
        (81, "Левин", "Заместитель директора", "справка"),
        (82, "студентами", "Составление описи", "групповая атрибуция")]:
        assert surface in versions["visual"][n-1], (n, surface)
        db.execute("INSERT INTO actors VALUES(?,?,?,?)", (n, surface, role, status))

    inv = src.execute("""SELECT p.pdf_page,i.row_on_page,i.item_key,i.description,i.quantity,i.found_at,i.note
        FROM dar_inventory135 i JOIN pages p USING(page_id) ORDER BY 1,2""").fetchall()
    assert len(inv) == 654
    db.executemany("INSERT INTO inventory VALUES(?,?,?,?,?,?,?)", inv)
    claims, comparisons, cards = [], [], []
    with (HERE / "evidence.psv").open(encoding="utf-8-sig") as file:
        for record in csv.DictReader(file, delimiter="|"):
            n = int(record["page"])
            text = versions["visual"][n-1]
            t, offsets = normalize(text)
            needle = record.pop("anchor")
            assert t.count(needle) == 1, (record["id"], needle, t.count(needle))
            start = t.index(needle)
            a, b = offsets[start], offsets[start+len(needle)-1]+1
            snippet = text[max(0,a-155):b+210]
            db.execute("INSERT INTO claims VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (record["id"], record["topic"], n, record["mode"], record["summary"], a, b,
                        text[a:b], snippet, sha(text)))
            for link in record["compare"].split(","):
                if link:
                    comparisons.append((record["id"], link))
            claims.append(record)
            cards.append(dict(**record, start=a, stop=b, context=snippet, sha256=sha(text)))
    assert {r["topic"] for r in claims if r["id"].startswith("b")} == {str(j) for j in range(72,106)} | {"77-а"}
    db.executemany("INSERT INTO comparisons VALUES(?,?)", comparisons)
    for n, row in enumerate(pages, 1):
        row["inventory_rows"] = sum(r[0] == n for r in inv)
        row["claims"] = sum(int(r["page"]) == n for r in claims)
    write_csv(private / "evidence.csv", cards)
    write_csv(public / "pages.csv", pages)
    write_csv(public / "claims.csv", claims)
    write_csv(public / "results.csv", summary)
    kinds = [dict(kind=kind, label=label, **{k: types[k][kind] for k in LAYERS})
             for kind, label in src.execute("SELECT kind,label FROM ner_kinds ORDER BY kind")]
    write_csv(public / "types.csv", kinds)
    assert all(sum(x[k] for x in kinds) == sum(types[k].values()) for k in LAYERS)
    for k in LAYERS:
        db.execute("INSERT INTO provenance VALUES(?,?)", (k, sha(json.dumps(parsed[k], ensure_ascii=False))))
    pdf = src.execute("SELECT received_sha256 FROM reports WHERE serial=135").fetchone()[0]
    db.execute("INSERT INTO provenance VALUES('pdf_sha256',?)", (pdf,))
    assert not db.execute("pragma foreign_key_check").fetchall()
    assert db.execute("pragma integrity_check").fetchone()[0] == "ok"
    print(len(claims), "claims", len(comparisons), "comparisons", len(audit), "person hits")
    for folder, records in ((public, claims), (private, cards)):
        data = dict(pages=pages, claims=records, scores=summary, kinds=kinds, labels=LABELS,
                    local=folder == private)
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        (folder / "register.js").write_text("const case135=" + payload + ";\n", encoding="utf-8", newline="\n")
    for name in ("results.csv", "types.csv", "pages.csv", "claims.csv"):
        shutil.copyfile(public / name, private / name)
    for name in ("style.css", "case.js"):
        shutil.copyfile(SITE / name, private / name)
    page = (SITE / "technical.html").read_text(encoding="utf-8")
    page = page.replace('href="../#pages/135/', 'href="LOCAL#p=')
    page = page.replace('href="../#pages/135"', 'href="LOCAL"')
    page = page.replace('href="../ocr/#case-135"', 'href="QUALITY"')
    page = page.replace('href="../', 'href="https://egoricb.github.io/archaeo-doc-pipeline/')
    page = page.replace('href="LOCAL', 'href="../index.html').replace('href="QUALITY"', 'href="../accuracy.html"')
    page = page.replace('<div class="links">', '<div class="links"><a href="experiment.sqlite" download>База опыта</a>'
                        '<a href="person-review.csv" download>Проверка имён CSV</a>'
                        '<a href="evidence.csv" download>Фрагменты CSV</a>')
    (private / "technical.html").write_text(page, encoding="utf-8")
    import research
    research.render(db, public, private)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("hits", type=Path)
    parser.add_argument("private", type=Path)
    parser.add_argument("--public", type=Path, default=SITE)
    args = parser.parse_args()
    if (not __debug__ or args.private.resolve().is_relative_to(HERE.parents[1])
            or args.private.resolve() == args.public.resolve()):
        parser.error("Use normal Python and a private folder outside the repo")
    args.private.mkdir(parents=True, exist_ok=True)
    args.public.mkdir(parents=True, exist_ok=True)
    temp = args.private / "experiment.tmp"
    if temp.exists():
        raise FileExistsError(temp)
    try:
        with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as src:
            src.execute("BEGIN")
            with closing(sqlite3.connect(temp)) as db, db:
                build(src, db, json.loads(args.hits.read_bytes()), args.private, args.public)
        temp.replace(args.private / "experiment.sqlite")
    finally:
        temp.unlink(missing_ok=True)
