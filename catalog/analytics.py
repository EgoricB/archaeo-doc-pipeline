"""Anonymous per-PDF counts and fixed evaluation samples for DAR analytics."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .build import SITE


def collect(db):
    query = db.execute
    kinds = dict(query("SELECT kind, label FROM ner_kinds ORDER BY kind"))
    docs = {sid: dict(counts={}, profiles=[], linked=0, pairs=[], places=[])
            for sid, in query("SELECT serial FROM reports WHERE pdf_pages > 0 ORDER BY serial")}
    for sid, kind, n, kept in query("""
        SELECT p.serial, l.kind, count(*), sum(m.review_reason = '')
        FROM ner_mentions m JOIN ner_labels l USING(label_id) JOIN pages p USING(page_id)
        GROUP BY p.serial, l.kind ORDER BY 1, 2"""):
        docs[sid]["counts"][kind] = [n, kept]

    # Integer keys allow unions across reports without publishing names or page fragments.
    profiles = {}
    for sid, key, n in query("""
        SELECT serial, person_id, count(*) FROM person_context
        WHERE person_id IS NOT NULL GROUP BY 1,2 ORDER BY 1,2"""):
        docs[sid]["profiles"].append(profiles.setdefault(key, len(profiles)))
        docs[sid]["linked"] += n

    pairs = {}
    for sid, kind, source, target, n, named in query("""
        SELECT serial, kind, source_key, target_key, count(*), sum(basis='Именное свидетельство')
        FROM relations_context WHERE basis IN ('Состав и роли','Именное свидетельство')
        GROUP BY 1,2,3,4 ORDER BY 1,2,3,4"""):
        key = (kind, source, target)
        docs[sid]["pairs"].append([pairs.setdefault(key, len(pairs)), kind, n, named])

    objects = {}
    for sid, key, scope, category, position in query("""
        WITH links AS (
            SELECT serial, canonical_id FROM geo_geocoded
            UNION
            SELECT t.serial, o.canonical_id FROM toponym_context t
            JOIN geo_objects o ON o.canonical_id=t.candidate_id WHERE o.scope='Упоминания'
        )
        SELECT serial, canonical_id, scope, category, position
        FROM links JOIN geo_objects USING(canonical_id) ORDER BY 1,2"""):
        if key not in objects:
            objects[key] = [len(objects), scope, category, position]
        docs[sid]["places"].append(objects[key][0])
    if len(objects) != query("SELECT count(*) FROM geo_objects").fetchone()[0]:
        raise ValueError("Missing geographical links")

    audit = {kind: {} for kind in kinds}
    for kind, verdict, n in query("""
        SELECT kind, verdict, count(*) FROM ner_audit GROUP BY 1,2 ORDER BY 1,2"""):
        audit[kind][verdict] = n
    windows, reports, references = query("""
        SELECT count(*), count(DISTINCT serial), sum(json_array_length(reference_json))
        FROM person_windows JOIN pages USING(page_id) WHERE sample='test'""").fetchone()
    scores = {version: [tp, fp, fn] for version, tp, fp, fn in query("""
        SELECT version, tp, fp, fn FROM person_evaluation WHERE sample='test' ORDER BY 1""")}
    if not scores or any(tp + fn != references for tp, fp, fn in scores.values()):
        raise ValueError("Inconsistent evaluation sample")
    stamp = json.loads(query("SELECT value FROM provenance WHERE name='ner_v1'").fetchone()[0])
    return dict(snapshot=stamp["created_at"], kinds=kinds, docs=docs,
                places=[obj[1:] for obj in objects.values()], audit=audit,
                evaluation=dict(windows=windows, reports=reports, references=references, scores=scores))


def export(database, target):
    if database.resolve() == target.resolve():
        raise ValueError("Cannot overwrite the database")
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        data = collect(db)
    target.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n",
                      encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--out", type=Path, default=SITE / "data/entities.json")
    args = parser.parse_args()
    export(args.database, args.out)
