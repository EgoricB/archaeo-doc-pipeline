"""Resumable first pass on verified PDFs. All text here is an unverified draft."""

import argparse
from contextlib import closing
import csv
import io
import json
import os
import subprocess
import time
import tempfile
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
import pypdfium2 as pdfium

from linguistics import extract_entities
from .corpus_pdf import atomic, catalog, sha


def run_page(doc, i):
    with closing(doc[i - 1]) as page:
        scale = min(300 / 72, 4200 / max(page.get_size()))
        bitmap = page.render(scale=scale, grayscale=True)
        try:
            image = bitmap.to_pil()
            image.load()
            buffer = io.BytesIO()
            image.save(buffer, format="PPM")
        finally:
            bitmap.close()
    cmd = [
        os.getenv("TESSERACT_EXE", "tesseract"),
        "stdin",
        "stdout",
        "-l",
        "rus",
        "--psm",
        "3",
        "--dpi",
        str(max(70, round(scale * 72))),
    ]
    if os.getenv("TESSDATA_DIR"):
        cmd.extend(["--tessdata-dir", os.environ["TESSDATA_DIR"]])
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "scan.pgm"
        path.write_bytes(buffer.getvalue())
        cmd[1] = str(path)
        proc = subprocess.run(
            cmd, capture_output=True, timeout=180, env=dict(os.environ, OMP_THREAD_LIMIT="1")
        )
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode("utf8", "replace")[-350:])
    return proc.stdout.decode("utf8"), round(scale * 72, 2)


def write_csv(path, rows):
    s = io.StringIO(newline="")
    writer = csv.DictWriter(s, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    atomic(path, "\ufeff" + s.getvalue())


def work(source, dest, record):
    name = record["document"]
    where = dest / name
    (where / "ocr_text").mkdir(exist_ok=True, parents=True)
    (where / "pages").mkdir(exist_ok=True)
    path = source / (name + ".pdf")
    if sha(path) != record["sha256"]:
        raise ValueError(f"{name}: checksum changed")
    result = []
    errors = []
    with pdfium.PdfDocument(path) as doc:
        if len(doc) != record["pages"]:
            raise ValueError("page count changed")
        for i in range(1, len(doc) + 1):
            tag = f"page_{i:04d}"
            text_path = where / "ocr_text" / (tag + ".txt")
            checkpoint = where / "pages" / (tag + ".json")
            try:
                meta = {}
                if checkpoint.exists() and text_path.exists():
                    meta = json.loads(checkpoint.read_text(encoding="utf-8"))
                if meta.get("pdf_sha256") != record["sha256"] or meta.get("text_sha256") != sha(
                    text_path
                ):
                    start = time.perf_counter()
                    text, dpi = run_page(doc, i)
                    atomic(text_path, text)
                    meta = dict(
                        pdf_sha256=record["sha256"],
                        text_sha256=sha(text_path),
                        page_id=i,
                        url=record["url"] + f"#page={i}",
                        engine="tesseract-rus-psm3",
                        dpi=dpi,
                        characters=len(text.strip()),
                        seconds=round(time.perf_counter() - start, 3),
                        status="draft" if text.strip() else "empty_needs_vision",
                        candidates=extract_entities(text),
                    )
                    atomic(checkpoint, json.dumps(meta, ensure_ascii=False))
                result.append(
                    dict(
                        page_id=i,
                        ocr_available=bool(meta["characters"]),
                        characters=meta["characters"],
                        status=meta["status"],
                        source=meta["url"],
                        candidates=len(meta["candidates"]),
                    )
                )
            except Exception as exc:
                errors.append({"page": i, "error": str(exc)})
                result.append(
                    dict(
                        page_id=i,
                        ocr_available=False,
                        characters=0,
                        status="failed",
                        source=record["url"] + f"#page={i}",
                        candidates=0,
                    )
                )
            if i % 10 == 0 or i == len(doc):
                write_csv(where / "page_analysis.csv", result)
                atomic(
                    where / "progress.json",
                    json.dumps(
                        dict(
                            processed=i - len(errors),
                            pages=len(doc),
                            errors=errors,
                            empty=sum(x["status"] == "empty_needs_vision" for x in result),
                            candidates=sum(x["candidates"] for x in result),
                        )
                    ),
                )
    return len(result) - len(errors), errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--follow", action="store_true", help="Wait for corpus_pdf to finish downloading"
    )
    args = parser.parse_args()
    args.dest.mkdir(exist_ok=True, parents=True)
    pending = {r["document"]: r for r in catalog()}
    jobs = {}
    stats = {}
    failures = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        while pending or jobs:
            finished = (args.source / "finished.json").exists()
            for name in list(pending):
                if len(jobs) >= args.workers * 2:
                    break
                marker = args.source / (name + ".json")
                if not marker.exists():
                    continue
                record = json.loads(marker.read_text(encoding="utf-8"))
                if record["document"] != name or record["url"] != pending[name]["pdf_url"]:
                    raise ValueError(f"source mismatch for {name}")
                jobs[pool.submit(work, args.source, args.dest, record)] = name
                del pending[name]
            if not jobs:
                if finished or not args.follow:
                    break
                time.sleep(5)
                continue
            for job in wait(jobs, timeout=4, return_when=FIRST_COMPLETED).done:
                name = jobs.pop(job)
                try:
                    count, errors = job.result()
                    stats[name] = count
                    if errors:
                        failures[name] = errors
                except Exception as exc:
                    failures[name] = str(exc)
                print(name, stats.get(name, 0), failures.get(name, ""), flush=True)
                atomic(
                    args.dest / "status.json",
                    json.dumps(
                        dict(
                            completed=stats,
                            errors=failures,
                            queued=list(jobs.values()),
                            waiting=list(pending),
                        ),
                        ensure_ascii=False,
                        indent=2,
                    ),
                )
    print(
        "pages",
        sum(stats.values()),
        "missing PDFs",
        len(pending),
        "errors",
        len(failures),
        flush=True,
    )
    return int(bool(failures or pending))


if __name__ == "__main__":
    raise SystemExit(main())
