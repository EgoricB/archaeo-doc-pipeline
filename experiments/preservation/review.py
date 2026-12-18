"""Install the private scan readings, retaining both dated OCR layers."""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import sqlite3


def digest(body):
    return hashlib.sha256(body.encode()).hexdigest()


def install(db, readings):
    stamp = datetime.now(timezone(timedelta(hours=3))).isoformat(timespec="seconds")
    db.row_factory = sqlite3.Row
    with db:
        db.execute("BEGIN IMMEDIATE")
        anchors = dict(db.execute("SELECT page_id, token FROM preservation_changes WHERE cohort='anchor'"))
        if len(anchors) != 17 or len(readings) != 17 or {r["page_id"]: r["signal"] for r in readings} != anchors:
            raise ValueError("Unexpected preservation sample")
        db.execute("""CREATE TABLE dar_anchor_review(
            page_id TEXT PRIMARY KEY REFERENCES pages(page_id), recorded_at TEXT NOT NULL,
            pdf_sha256 TEXT NOT NULL, url TEXT NOT NULL, signal TEXT NOT NULL,
            verdict TEXT NOT NULL CHECK(verdict IN ('reverse','loss','damage','split','false')),
            before TEXT, after TEXT, reason TEXT, context_json TEXT,
            old_body TEXT NOT NULL, old_chosen TEXT, old_review TEXT, old_mode TEXT,
            old_hash TEXT NOT NULL, new_body TEXT NOT NULL, new_hash TEXT NOT NULL)""")
        # Undo revisions in reverse chronological order for the two historical views.
        def view(name):
            return db.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name=?", (name,)).fetchone()[0]

        history = view("dar_previsual_ocr")
        current = view("corpus_index")
        if "from corpus_ocr o" not in history or "join corpus_ocr o" not in current:
            raise ValueError("Unknown corpus view definitions")
        db.execute(history.replace("dar_previsual_ocr", "dar_preanchor_ocr")
                   .replace("dar_visual_readings", "dar_anchor_review"))
        db.execute(current.replace("corpus_index", "corpus_at_preservation_v1")
                   .replace("join corpus_ocr o", "join dar_preanchor_ocr o"))
        db.execute("DROP VIEW dar_previsual_ocr")
        db.execute(history.replace("from corpus_ocr o", "from dar_preanchor_ocr o"))
        changed = 0
        for r in readings:
            pid = r["page_id"]
            o = db.execute("""SELECT c.*, i.pdf_sha256, i.url,n.text_sha256
                FROM corpus_ocr c JOIN page_index i USING(page_id)
                JOIN ner_pages n USING(page_id) WHERE c.page_id=?""", (pid,)).fetchone()
            if (o["pdf_sha256"] != r["pdf_sha256"] or o["url"] != r["url"]
                    or digest(o["body"]) != r["old_hash"] or o["text_sha256"] != r["old_hash"]
                    or digest(r["new_body"]) != r["new_hash"] or not r["new_body"]):
                raise ValueError(f"Source or reading mismatch at {pid}")
            db.execute("INSERT INTO dar_anchor_review VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (pid, stamp, r["pdf_sha256"], r["url"], r["signal"], r["verdict"],
                        r["before"], r["after"], r["reason"], json.dumps(r["context"], ensure_ascii=False),
                        o["body"], o["chosen"], o["review"], o["mode"], r["old_hash"],
                        r["new_body"], r["new_hash"]))
            if r["old_hash"] != r["new_hash"]:
                changed += 1
                db.execute("UPDATE corpus_ocr SET body=?,chosen=? WHERE page_id=?",
                           (r["new_body"], o["chosen"] + " · сверка фрагмента по скану (Codex)", pid))
                updated = db.execute("UPDATE corpus_search SET body=? WHERE page_id=? AND body=?",
                                     (r["new_body"], pid, o["body"]))
                if updated.rowcount != 1:
                    raise ValueError(f"Search index mismatch at {pid}")
        verified = db.execute("""SELECT count(*) FROM dar_anchor_review r
            JOIN corpus_at_preservation_v1 b USING(page_id) JOIN corpus_index a USING(page_id)
            JOIN corpus_at_audit_v1 v USING(page_id) JOIN corpus_search s USING(page_id)
            WHERE b.corpus_text=r.old_body AND v.corpus_text=r.old_body
            AND a.corpus_text=r.new_body AND s.body=r.new_body""").fetchone()[0]
        if verified != 17:
            raise ValueError("Reading history mismatch")
        info = dict(created_at=stamp, pages=verified, revised=changed, reviewer="Codex",
                    scope="flagged passages and immediate context", baseline="corpus_at_preservation_v1")
        db.execute("INSERT INTO provenance VALUES (?,?)", ("anchor_review_v1", json.dumps(info)))
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("private_readings", type=Path)
    args = parser.parse_args()
    connection = sqlite3.connect(args.database.resolve().as_uri() + "?mode=rw", uri=True)
    try:
        print(install(connection, json.loads(args.private_readings.read_text(encoding="utf-8"))))
    finally:
        connection.close()
