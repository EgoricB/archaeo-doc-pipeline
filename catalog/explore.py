"""Build public DAR indexes from a read-only local release. No OCR passages."""

import argparse
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .build import SITE


def compact(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def reports(db):
    result = {}
    for row in db.execute("""
        SELECT r.serial, r.code, r.year, r.title, r.pdf_url, g.parent_serial
        FROM reports r JOIN geo_reports g USING (serial) WHERE r.pdf_pages > 0
        ORDER BY r.serial
    """):
        record = dict(row)
        if not record["pdf_url"].startswith("https://archaeolog.ru/media/reports/"):
            raise ValueError("Unexpected report link")
        result[record.pop("serial")] = record
    return result


def people(db):
    profiles = dict(db.execute("SELECT person_id, canonical FROM people ORDER BY person_id"))
    roles = defaultdict(list)
    for mid, role in db.execute("SELECT DISTINCT mention_id, role FROM person_roles ORDER BY 1, 2"):
        roles[mid].append(role)
    mentions = []
    for mid, pid, raw, serial, page, level in db.execute("""
        SELECT mention_id, person_id, as_read, serial, pdf_page, level
        FROM person_context ORDER BY serial, pdf_page, start_char, mention_id
    """):
        name = " ".join(raw.split())
        if len(name) > 80 or (pid and pid not in profiles):
            raise ValueError(f"Check person mention {mid}")
        mentions.append([pid, name, serial, page, level, roles[mid]])
    return {"profiles": profiles, "mentions": mentions}


def relations(db):
    # Keep case-specific keys for unresolved names. Equal spellings may refer
    # to different people. Never reconstruct links from co-occurrence.
    records = defaultdict(list)
    for kind, a, b, serial, page, basis in db.execute("""
        SELECT kind, source_key, target_key, serial, pdf_page, basis
        FROM relations_context WHERE basis IN ('Именное свидетельство','Состав и роли')
        ORDER BY serial, pdf_page, id
    """):
        records[kind, a, b].append([serial, page, basis])
    pairs = []
    for row in db.execute("""
        SELECT kind, source_key, target_key, source_name, target_name,
               source_id, target_id, evidence_count
        FROM relation_pairs ORDER BY kind, source_name, target_name, source_key, target_key
    """):
        events = records.pop(tuple(row[:3]))
        if len(events) != row["evidence_count"]:
            raise ValueError("Inconsistent relation counts")
        pairs.append(dict(row, events=events))
    if records:
        raise ValueError("Unmatched evidence")
    return pairs


def geography(db):
    objects = {}
    for row in db.execute("""
        SELECT o.canonical_id, canonical, category, position, confidence, latitude, longitude,
               anchor_lat, anchor_lon, reference_name, source, source_url, check_url, delta_km,
               reason, scope, t.site_type, v.method, m.canonical_id IS NOT NULL AS marker
        FROM geo_objects o LEFT JOIN geo_site_types t USING (canonical_id)
        LEFT JOIN geo_site_review v USING (canonical_id)
        LEFT JOIN geo_map_markers m USING (canonical_id)
        ORDER BY o.canonical_id
    """):
        objects[row["canonical_id"]] = dict(row, reports=[], examples=[], names=[], variants=[], n=0)
    for key, name in db.execute("SELECT canonical_id, original FROM geo_coordinates ORDER BY original"):
        objects[key]["names"].append(name)
    for key, serial, role, page in db.execute("""
        SELECT canonical_id, serial, role, pdf_page FROM geo_geocoded ORDER BY serial, name_id
    """):
        objects[key]["reports"].append(dict(serial=serial, role=role, pdf_page=page))
    for key, serial, page, name in db.execute("""
        SELECT candidate_id, serial, pdf_page, cleaned FROM toponym_context
        WHERE candidate_id IS NOT NULL
        ORDER BY CASE link_confidence WHEN 'Средняя' THEN 0 ELSE 1 END,
                 length(review_reason), serial, pdf_page, mention_id
    """):
        obj = objects[key]
        obj["n"] += 1
        if name not in obj["variants"]:
            obj["variants"].append(name)
        examples = obj["examples"]
        if len(examples) < 3 and not any((e["serial"], e["pdf_page"]) == (serial, page) for e in examples):
            examples.append(dict(serial=serial, pdf_page=page, cleaned=name))
    for key, title, url in db.execute("""
        SELECT canonical_id, title, url FROM geo_site_sources ORDER BY canonical_id, seq
    """):
        objects[key].setdefault("evidence", []).append(dict(title=title, url=url))
    shapes = []
    for row in db.execute("""
        SELECT canonical_id, layer, shape_name, source, source_url, year, notes, geometry
        FROM geo_shapes ORDER BY canonical_id
    """):
        info = dict(row)
        geometry = json.loads(info.pop("geometry"))
        key = info.pop("canonical_id")
        shapes.append(dict(type="Feature", id=key, properties=info, geometry=geometry))
    frame = db.execute("""
        SELECT west, south, east, north FROM geo_map_frames WHERE selection='Все объекты'
    """).fetchone()
    return (dict(frame=list(frame), objects=list(objects.values())),
            dict(type="FeatureCollection", features=shapes))


def export(database, target):
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        geo, shapes = geography(db)
        indexes = {
            "reports.json": reports(db),
            "people.json": people(db),
            "relations.json": relations(db),
            "places.json": geo,
            "boundaries.geojson": shapes,
        }
    target.mkdir(exist_ok=True, parents=True)
    for name, value in indexes.items():
        (target / name).write_bytes((compact(value) + "\n").encode("utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--out", type=Path, default=SITE / "explore")
    args = parser.parse_args()
    export(args.database, args.out)
