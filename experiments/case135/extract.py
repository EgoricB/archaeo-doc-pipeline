"""Replay a fixed candidate extractor on 4 readings. Keep spans in private storage."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3

from navec import Navec
from slovnet import NER
from ner_predict import clean
from ner_names import authority, scan_names
from ner_rules import topics


def extract(database, target):
    src = Path(importlib.util.find_spec("natasha").origin).parent
    model = NER.load(next(src.rglob("slovnet_ner_news*.tar")), batch_size=8).navec(
        Navec.load(next(src.rglob("navec*.tar"))))
    db = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    auth = authority(db)
    rows = db.execute("""
        SELECT pdf_page,tesseract_text,pp_text,old_body,new_body
        FROM dar_visual_readings JOIN corpus_index USING(page_id)
        WHERE serial=135 ORDER BY pdf_page""").fetchall()
    db.close()
    assert [r[0] for r in rows] == list(range(1, 84))
    result = {}
    for idx, layer in enumerate(("tesseract", "pp", "previous", "visual"), 1):
        output = []
        texts = [row[idx] or "" for row in rows]
        todo = [(j, clean(s)[0]) for j, s in enumerate(texts) if s.strip()]
        spans = {}
        for (j, t), doc in zip(todo, model.map(t for _, t in todo), strict=True):
            assert t == doc.text
            spans[j] = [(v.start, v.stop, v.type) for v in doc.spans]
        for j, s in enumerate(texts):
            t, offsets = clean(s)
            hits = set()

            def emit(kind, a, b, *_):
                hits.add((kind, offsets[a], offsets[b - 1] + 1))

            if t.strip():
                scan_names(t, spans[j], emit, auth)
                topics(t, emit)
            output.append(dict(page=j + 1, sha256=hashlib.sha256(s.encode()).hexdigest(),
                               hits=sorted(hits, key=lambda x: (x[1], x[2], x[0]))))
        result[layer] = output
        print(layer, sum(len(x["hits"]) for x in output))
    target.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    if args.target.resolve() == args.database.resolve() or args.target.exists():
        parser.error("Use a new private JSON output file")
    extract(args.database, args.target)
