"""Download the DAR catalogue once. Verify local copies before admitting them to OCR."""

import argparse
import csv
import hashlib
import json
import os
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import requests
import pypdfium2 as pdfium


def catalog(path="dar-site/data/reports.csv"):
    with open(path, encoding="utf-8-sig", newline="") as src:
        rows = list(csv.DictReader(src))
    for k in ("serial", "document", "pdf_url"):
        if len(set(r[k] for r in rows)) != len(rows):
            raise ValueError(f"duplicate {k}")
    for r in rows:
        if not (
            r["pdf_url"].startswith("https://archaeolog.ru/media/reports/")
            and Path(r["document"]).name == r["document"]
            and r["document"] not in ("", ".", "..")
        ):
            raise ValueError(r)
    return sorted(rows, key=lambda r: int(r["filesizebytes"]))


def atomic(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data.encode("utf-8"))
    os.replace(tmp, path)


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for buf in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(buf)
    return digest.hexdigest()


def acquire(root, r):
    path = root / (r["document"] + ".pdf")
    tmp = path.with_suffix(".pdf.part")
    for attempt in range(4):
        try:
            if not path.exists():
                with requests.get(r["pdf_url"], stream=True, timeout=(15, 100)) as response:
                    response.raise_for_status()
                    with tmp.open("wb") as stream:
                        for chunk in response.iter_content(256 * 1024):
                            stream.write(chunk)
                if tmp.stat().st_size != int(r["filesizebytes"]):
                    raise ValueError(f"size changed: {tmp.stat().st_size}")
                with tmp.open("rb") as stream:
                    if b"%PDF-" not in stream.read(1024):
                        raise ValueError("not a PDF")
                tmp.replace(path)
                time.sleep(0.7)
            if path.stat().st_size != int(r["filesizebytes"]):
                raise ValueError("unexpected local PDF size")
            return path, sha(path)
        except Exception as exc:
            if attempt == 3:
                return path, exc
            time.sleep(3 * 2**attempt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root
    root.mkdir(exist_ok=True, parents=True)
    rows = catalog()
    (root / "finished.json").unlink(missing_ok=True)
    failures = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        # Keep all PDFium operations in the main thread.
        for r, (path, digest) in zip(rows, pool.map(lambda r: acquire(root, r), rows)):
            try:
                if isinstance(digest, Exception):
                    raise digest
                with pdfium.PdfDocument(path) as doc:
                    pages = len(doc)
                    if not pages:
                        raise ValueError("empty PDF")
                record = dict(
                    document=r["document"],
                    serial=r["serial"],
                    url=r["pdf_url"],
                    bytes=path.stat().st_size,
                    sha256=digest,
                    pages=pages,
                )
                atomic(path.with_suffix(".json"), json.dumps(record, ensure_ascii=False))
                print("OK", r["serial"], pages, flush=True)
            except Exception as exc:
                failures.append(dict(serial=r["serial"], error=str(exc)))
                print("ERROR", r["serial"], str(exc), flush=True)
    atomic(
        root / "finished.json",
        json.dumps(dict(total=len(rows), errors=failures), ensure_ascii=False),
    )
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
