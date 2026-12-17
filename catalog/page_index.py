"""Export DAR page metadata from a read-only local database."""

import argparse
import json
import sqlite3
from pathlib import Path

from .build import CSV, SITE, read


def export(database, target):
    if database.resolve() == target.resolve():
        raise ValueError("The page index must not overwrite the database")
    rows = {int(r["serial"]): r for r in read(CSV)}
    db = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        db.execute("BEGIN")
        # Date the text layer independently of the earlier archive metadata.
        provenance = db.execute("SELECT value FROM provenance WHERE name='ner_v1'").fetchone()
        if not provenance:
            raise ValueError("Expected a DAR release with the final text and NER page index")
        stamp = json.loads(provenance[0])["created_at"]
        docs = {}
        for sid, document, count, duplicate in db.execute(
            "SELECT serial, document, pdf_pages, duplicate_of FROM reports ORDER BY serial"
        ):
            if rows[sid]["document"] != document:
                raise ValueError(f"Unexpected document for serial {sid}")
            docs[sid] = {"duplicate": duplicate, "pages": [], "count": count or 0}
        if set(rows) != set(docs):
            raise ValueError("Database and reports.csv have different report identifiers")
        # Only numeric metadata goes into the public index. Page positions are 1-based.
        for sid, number, kind, chars, expected, flags, alternate in db.execute(
            """SELECT i.serial, i.pdf_page, n.page_type, length(c.body), n.length_chars,
                      i.flags, i.codex_text IS NOT NULL
               FROM page_index i JOIN corpus_ocr c USING (page_id)
               JOIN ner_pages n USING (page_id)
               ORDER BY i.serial, i.pdf_page"""
        ):
            pages = docs[sid]["pages"]
            if number != len(pages) + 1:
                raise ValueError(f"Missing PDF page at serial {sid}")
            typ = [None, "Текст", "Таблица", "Изображение"].index(kind)
            if chars is None or chars != expected:
                raise ValueError(f"Text length mismatch at serial {sid}, page {number}")
            mask = alternate | (2 * ("шум" in flags)) | (4 * ("расхождение типов" in flags))
            pages.append([typ, chars, mask])
        if any(len(d["pages"]) != d["count"] for d in docs.values()):
            raise ValueError("Page counts differ from the PDF inventory")
        payload = {"snapshot": stamp, "docs": docs}
        target.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--out", type=Path, default=SITE / "data/page-index.json")
    args = parser.parse_args()
    export(args.database, args.out)
