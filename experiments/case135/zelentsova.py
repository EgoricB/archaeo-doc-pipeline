"""DAR data experiment. Preserve printed values separately from case 135."""
import csv
import json
from pathlib import Path
import shutil

SITE = Path(__file__).resolve().parents[2] / "dar-site" / "case-135"
SOURCE = "https://archaeolog.ru/media/books_2021/zelencova_sb_2021.pdf#page=61"
SHA256 = "21284d1d913f31f3109fef37c091e9f22de6aff553e12fab002ff6c38f11d143"
NOTE = "Последний пункт легенды напечатан как «201 – монеты». Значение граф 21 и 22 не установлено. Знаки х и ж сохранены без толкования."


def data():
    with (SITE / "z21-matrix.csv").open(encoding="utf-8-sig", newline="") as src:
        head, *rows = csv.reader(src, delimiter=";")
    with (SITE / "z21-columns.csv").open(encoding="utf-8-sig", newline="") as src:
        cols = list(csv.DictReader(src, delimiter=";"))
    if (head[1:] != list(map(str, range(1, 23))) or head[1:] != [r["column_no"] for r in cols]
            or len(rows) != 29 or any(len(r) != 23 for r in rows)
            or len({r[0] for r in rows}) != 29 or any(r["label"] for r in cols[20:])):
        raise ValueError("Нарушена структура таблицы 1")
    if any(v not in ("", "х", "ж") and not v.isdecimal() for row in rows for v in row[1:]):
        raise ValueError("Неизвестный знак в таблице 1")
    return dict(rows=rows, columns=cols, note=NOTE, source=SOURCE)


def save(db):
    """Run in the caller's transaction. No updates to archive or dar95 records."""
    d = data()
    db.execute("""CREATE TABLE IF NOT EXISTS dar_z21_source (
        id TEXT PRIMARY KEY, citation TEXT, url TEXT, pdf_sha256 TEXT, note TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS dar_z21_columns (
        column_no INTEGER PRIMARY KEY, label TEXT, state TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS dar_z21_cells (
        row_no INTEGER NOT NULL, burial_label TEXT NOT NULL, column_no INTEGER NOT NULL
        REFERENCES dar_z21_columns(column_no), raw_value TEXT NOT NULL, amount INTEGER,
        kind TEXT NOT NULL CHECK(kind IN ('number','mark','blank')),
        PRIMARY KEY(row_no,column_no), UNIQUE(burial_label,column_no))""")
    db.execute("DELETE FROM dar_z21_cells")
    db.execute("DELETE FROM dar_z21_columns")
    db.execute("DELETE FROM dar_z21_source")
    db.execute("INSERT INTO dar_z21_source VALUES (?,?,?,?,?)", (
        "z21", "О. В. Зеленцова. Лунничные височные кольца в уборе поволжских финнов. 2021. С. 61, табл. 1.",
        SOURCE, SHA256, NOTE))
    db.executemany("INSERT INTO dar_z21_columns VALUES (?,?,?)",
                   [(int(c["column_no"]), c["label"] or None, c["state"]) for c in d["columns"]])
    db.executemany("INSERT INTO dar_z21_cells VALUES (?,?,?,?,?,?)", (
        (i, row[0], j, v, int(v) if v.isdecimal() else None,
         "number" if v.isdecimal() else "mark" if v else "blank")
        for i, row in enumerate(d["rows"], 1) for j, v in enumerate(row[1:], 1)))
    return d


def export(db, public, private):
    js = json.dumps(save(db), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    (public / "z21-data.js").write_text("const z21 = " + js + ";\n", encoding="utf-8", newline="\n")
    for f in ["z21-matrix.csv", "z21-columns.csv", "z21.js", "z21.css", "z21-data.js", "z21.html"]:
        src = (public if f == "z21-data.js" else SITE) / f
        if public.resolve() != SITE.resolve() and f != "z21-data.js":
            shutil.copyfile(src, public / f)
        shutil.copyfile(src, private / f)
