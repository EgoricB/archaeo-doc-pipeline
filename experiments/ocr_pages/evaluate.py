"""Evaluate the nine new pages against a separate AI reading. No network calls."""

import csv
import hashlib
import re
import sys
import unicodedata
from pathlib import Path
from rapidfuzz.distance import Levenshtein as lev


def norm(s):
    return "".join(
        re.findall(r"[^\W_]+", unicodedata.normalize("NFC", s).lower().replace("ё", "е"))
    )


def numbers(s):
    return re.findall(r"\d+(?:[,.]\d+)*", s)


def months(s):
    # Secondary sensitivity test. Never change the actual transcription.
    return re.sub(r"(?<=\d/)[ХX](?:1|I)?(?!\w)", lambda m: "XI" if len(m[0]) == 2 else "X", s)


def read(folder, method, code):
    raw = (folder / method / (code + ".txt")).read_text(encoding="utf-8-sig")
    if method == "draft":
        return "", raw
    kind, body = raw.strip().split("\n", 1)
    assert kind in ("T", "B", "I")
    return kind, body


def score(folder):
    result = []
    for serial, pages in [(276, range(1, 8)), (219, [2, 3])]:
        path = folder / f"{serial}.pdf"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        for page in pages:
            key = f"{serial}-{page}"
            kind, ref = read(folder, "control", key)
            for method in ["draft", "direct", "hybrid"]:
                predicted, text = read(folder, method, key)
                result.append(
                    dict(
                        serial=serial,
                        page=page,
                        pdf_sha256=digest,
                        method=method,
                        control_type=kind,
                        predicted_type=predicted,
                        control_chars=len(norm(ref)),
                        chars=len(norm(text)),
                        edits=lev.distance(norm(ref), norm(text)),
                        control_numbers=len(numbers(ref)),
                        number_edits=lev.distance(numbers(ref), numbers(text)),
                        month_edits=lev.distance(norm(months(ref)), norm(months(text))),
                        month_number_edits=lev.distance(
                            numbers(months(ref)), numbers(months(text))
                        ),
                        control_uncertain=ref.count("[?]"),
                        uncertain=text.count("[?]"),
                    )
                )
    return result


if __name__ == "__main__":
    rows = score(Path(sys.argv[1]))
    with Path(__file__).with_name("pages.csv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
