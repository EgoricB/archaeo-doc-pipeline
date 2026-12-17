"""DAR quality audit. Recompute from local readings or replay published counts."""
import argparse
import csv
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path
from statistics import mean

LABELS = ("Текст", "Таблица", "Изображение")
METHODS = ("tesseract_text", "pp_text", "corpus_text")
SEED = "dar-ocr-20261216:"
RATERS = ("script_type", "direct_type", "hybrid_type")


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def audit_source(db):
    """Use the text frozen for the December 16 audit when later readings exist."""
    frozen = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='view' AND name='corpus_at_audit_v1'"
    ).fetchone()
    return "corpus_at_audit_v1" if frozen else "corpus_index"


def select_pages(db):
    result, used = [], set()
    source = audit_source(db)
    for year in range(1944, 1950):
        pool = db.execute(f"""
            SELECT page_id, serial, year, pdf_sha256 FROM {source}
            WHERE year=? AND page_type='Текст'
              AND coalesce(writing_type,'') NOT IN ('Рукопись','Смешанный')
        """, (str(year),))
        n = 0
        for pid, serial, yr, digest in sorted(pool, key=lambda x: sha(SEED + x[0])):
            if serial not in used:
                used.add(serial)
                result.append((pid, yr, digest))
                n += 1
                if n == 2:
                    break
        if n != 2:
            raise ValueError(f"Insufficient sample for {year}")
    return result


def normalized(text):
    text = unicodedata.normalize("NFC", text or "").casefold().replace("ё", "е")
    text = re.sub(r"(?<=[а-яa-z])[-‐\u00ad][ \t]*\r?\n[ \t]*(?=[а-яa-z])", "", text)
    return re.findall(r"[а-яa-z]+|[0-9]+", text)


def edits(ref, hyp):
    from rapidfuzz.distance import Levenshtein
    if not ref:
        raise ValueError("Empty reference")
    ops = Counter(x.tag for x in Levenshtein.editops(ref, hyp))
    return dict(n=len(ref), sub=ops["replace"], ins=ops["insert"], delete=ops["delete"])


def measurements(ref, hyp):
    a, b = normalized(ref), normalized(hyp)
    return {name: edits(x, y) for name, x, y in (
        ("char", "".join(a), "".join(b)), ("word", a, b),
        ("number", [t for t in a if t.isdigit()], [t for t in b if t.isdigit()])
    ) if x or name != "number"}


def pooled(rows, unit):
    items = [r["counts"][unit] for r in rows if unit in r["counts"]]
    if not items:
        return None
    out = {k: sum(row[k] for row in items) for k in ("n", "sub", "ins", "delete")}
    out["errors"] = out["sub"] + out["ins"] + out["delete"]
    out["rate"] = out["errors"] / out["n"]
    out["pages"] = len(items)
    return out


def prf(tp, fp, fn):
    def div(x, y):
        return x / y if y else None
    return dict(tp=tp, fp=fp, fn=fn, precision=div(tp, tp + fp),
                recall=div(tp, tp + fn), f1=div(2 * tp, 2 * tp + fp + fn))


def summarize_text(rows):
    out = {unit: pooled(rows, unit) for unit in ("char", "word", "number")}
    w = out["word"]
    out["aligned_words"] = prf(w["n"] - w["sub"] - w["delete"],
                               w["sub"] + w["ins"], w["sub"] + w["delete"])
    return out


def alpha_nominal(units):
    """Nominal coincidence matrix, ignoring units with fewer than two ratings."""
    margins = Counter()
    off = 0
    for row in units:
        freq = Counter(x for x in row if x is not None)
        m = sum(freq.values())
        if m > 1:
            margins.update(freq)
            off += (m * m - sum(x*x for x in freq.values())) / (m - 1)
    n = sum(margins.values())
    denom = n*n - sum(x*x for x in margins.values())
    return 1 - off * (n - 1) / denom if denom else None


def kappa(pairs):
    valid = [(a, b) for a, b in pairs if a is not None and b is not None]
    n = len(valid)
    a, b = Counter(x for x, _ in valid), Counter(y for _, y in valid)
    exp = sum(a[x]*b[x] for x in a)
    obs = n * sum(x == y for x, y in valid)
    return (obs-exp) / (n*n-exp) if n*n != exp else None


def classification(pairs):
    if not pairs or any(a not in LABELS or b not in (*LABELS, None) for a, b in pairs):
        raise ValueError("Expected known reference and valid prediction or null")
    classes = {}
    for label in LABELS:
        classes[label] = prf(sum(a == b == label for a, b in pairs),
                             sum(a != label and b == label for a, b in pairs),
                             sum(a == label and b != label for a, b in pairs))
    total = prf(*(sum(r[k] for r in classes.values()) for k in ("tp", "fp", "fn")))
    f = [x["f1"] for x in classes.values()]
    return dict(n=len(pairs), per_class=classes, micro=total,
                accuracy=total["tp"]/len(pairs), macro_f1=mean(f) if None not in f else None,
                matrix=[[pairs.count((x, y)) for y in (*LABELS, None)] for x in LABELS])


def labels_summary(pairs):
    valid = [(x, y) for x, y in pairs if y is not None]
    return dict(all=classification(pairs), answered=classification(valid) if valid else None,
                columns=[*LABELS, None], coverage=len(valid)/len(pairs),
                kappa_paired=kappa(valid), alpha_paired=alpha_nominal(valid))


def collect(db, refs):
    pages = select_pages(db)
    if [(r["id"], r["year"], r["sha256"]) for r in refs] != pages:
        raise ValueError("Reference IDs, years or source hashes differ")
    rows = []
    source = audit_source(db)
    for r in refs:
        results = db.execute(f"""SELECT tesseract_text, pp_text, corpus_text
            FROM {source} WHERE page_id=?""", (r["id"],)).fetchone()
        for method, text in zip(METHODS, results, strict=True):
            rows.append(dict(page_id=r["id"], year=r["year"], pdf_sha256=r["sha256"],
                             kind=r["kind"], reference_sha256=sha(r["text"]),
                             method=method, output_sha256=sha(text or ""),
                             counts=measurements(r["text"], text)))
    types = db.execute("""SELECT page_id, codex_label, ocr_guess FROM type_pilot
        WHERE phase='Проверка' ORDER BY page_id""").fetchall()
    if len(types) != 40 or len({p[0] for p in types}) != 40:
        raise ValueError("Unexpected validation set")
    return dict(seed=SEED, readings="Codex visual, no human reference", pages=rows, pilot=types)


def summarize(data, strips):
    pages = data["pages"]
    if len(pages) != 36 or len({p["page_id"] for p in pages}) != 12:
        raise ValueError("Expected 12 pages and 3 methods")
    for pid in {p["page_id"] for p in pages}:
        group = [p for p in pages if p["page_id"] == pid]
        if ({p["method"] for p in group} != set(METHODS) or
                len({(p["reference_sha256"], p["kind"], p["pdf_sha256"]) for p in group}) != 1):
            raise ValueError("Invalid pairing")
    groups = {key: {m: summarize_text([r for r in pages if r["method"] == m
                    and (key == "all" or r["kind"] == key)]) for m in METHODS}
              for key in ("all", "body", "cover_form")}
    if len(strips) != 100 or len({r["id"] for r in strips}) != 100:
        raise ValueError("Unexpected pilot size")
    units = [[None if r[k] == "?" else r[k] for k in RATERS] for r in strips]
    if any(v not in ("T", "B", "I", None) for row in units for v in row):
        raise ValueError("Unknown label")
    return dict(ocr=groups, types=labels_summary([(a, b) for _, a, b in data["pilot"]]),
                earlier_pilot=dict(n=len(units), raters=RATERS,
                                   complete=sum(None not in row for row in units),
                                   alpha=alpha_nominal(units),
                                   alpha_complete=alpha_nominal([r for r in units if None not in r])))


def as_json(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    home = Path(__file__).resolve().parent
    parser.add_argument("--db", type=Path)
    parser.add_argument("--refs", type=Path)
    parser.add_argument("--strips", type=Path, default=home.parent/"ocr_pages"/"strips.csv")
    parser.add_argument("--out", type=Path, default=home)
    args = parser.parse_args()
    if bool(args.db) != bool(args.refs):
        parser.error("--db and --refs must be specified together")
    path = args.out / "counts.json"
    if args.db:
        db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            data = collect(db, json.loads(args.refs.read_bytes()))
        finally:
            db.close()
    else:
        data = json.loads(path.read_bytes())
    with args.strips.open(encoding="utf-8-sig", newline="") as stream:
        result = summarize(data, list(csv.DictReader(stream)))
    if args.db:
        args.out.mkdir(exist_ok=True, parents=True)
        path.write_text(as_json(data), encoding="utf-8", newline="\n")
        (args.out/"summary.json").write_text(as_json(result), encoding="utf-8", newline="\n")
    else:
        if json.loads((args.out/"summary.json").read_bytes()) != json.loads(as_json(result)):
            raise ValueError("Summary differs from replayed counts")
    for method, scores in result["ocr"]["all"].items():
        print(method, "CER {:.2%} WER {:.2%}".format(scores["char"]["rate"], scores["word"]["rate"]))
    print("Macro-F1", result["types"]["all"]["macro_f1"], "Kappa", result["types"]["kappa_paired"],
          "Alpha", result["earlier_pilot"]["alpha"])


if __name__ == "__main__":
    main()
