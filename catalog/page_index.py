"""Export DAR page metadata from a read-only local database."""

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from .build import CSV, SITE, read


def visual_updates(db):
    """Check every revision against the previous body and the original NER layer."""
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    updates, latest = {}, {}
    for name in ("dar_visual_readings", "dar_anchor_review", "dar_science_review", "dar_queue_review",
                 "dar_finish_review"):
        if name not in tables:
            continue
        condition = "WHERE v.old_hash<>v.new_hash" if name == "dar_anchor_review" else ""
        for pid, stamp, original, old_hash, new_hash, body, baseline in db.execute(
            f"""SELECT v.page_id, v.recorded_at, v.old_body, v.old_hash, v.new_hash,
                       v.new_body, n.text_sha256
                FROM {name} v LEFT JOIN ner_pages n USING (page_id) {condition}"""
        ):
            if (not body or hashlib.sha256(body.encode()).hexdigest() != new_hash
                    or hashlib.sha256(original.encode()).hexdigest() != old_hash
                    or old_hash != latest.get(pid, baseline)):
                raise ValueError(f"Unverified text revision at {pid}")
            updates[pid] = (updates.get(pid, (len(original),))[0], stamp)
            latest[pid] = new_hash
    for pid, expected in latest.items():
        row = db.execute("SELECT body FROM corpus_ocr WHERE page_id=?", (pid,)).fetchone()
        if not row or not row[0] or hashlib.sha256(row[0].encode()).hexdigest() != expected:
            raise ValueError(f"Unverified text revision at {pid}")
    return updates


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
        updates = visual_updates(db)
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
        for pid, sid, number, kind, chars, expected, flags, alternate in db.execute(
            """SELECT i.page_id, i.serial, i.pdf_page, n.page_type, length(c.body), n.length_chars,
                      i.flags, i.codex_text IS NOT NULL
               FROM page_index i JOIN corpus_ocr c USING (page_id)
               JOIN ner_pages n USING (page_id)
               ORDER BY i.serial, i.pdf_page"""
        ):
            pages = docs[sid]["pages"]
            if number != len(pages) + 1:
                raise ValueError(f"Missing PDF page at serial {sid}")
            typ = [None, "Текст", "Таблица", "Изображение"].index(kind)
            baseline = chars
            if pid in updates:
                baseline, revised = updates.pop(pid)
                stamp = max(stamp, revised)
                alternate = 1
            if chars is None or baseline != expected:
                raise ValueError(f"Text length mismatch at serial {sid}, page {number}")
            mask = alternate | (2 * ("шум" in flags)) | (4 * ("расхождение типов" in flags))
            pages.append([typ, chars, mask])
        if updates or any(len(d["pages"]) != d["count"] for d in docs.values()):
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
