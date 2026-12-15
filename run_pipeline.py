import argparse
import csv
import os
import re
import time
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
from pdf2image import convert_from_path, pdfinfo_from_path
from PIL import Image

from config import (
    BINARIZE,
    DEFAULT_OUTPUT,
    MAX_PAGE_PIXELS,
    OCR_LANG,
    POPPLER_PATH,
    RENDER_CHUNK,
    SAVE_LAYOUT_DEBUG,
    SAVE_RAW_PAGES,
    TESSDATA_DIR,
    TESSERACT_EXE,
    WORKERS,
)
from config import RENDER_DPI as DPI
from linguistics import corpus_stats, extract_entities
from pipeline.layout import analyze_layout
from pipeline.preprocess_pages import preprocess_image
from pipeline.reporting import save_outputs
from pipeline.run_ocr import run_tesseract
from pipeline.utils import check_poppler, ensure_dir

# Large drawings are rendered at a reduced resolution in page_dpis.
Image.MAX_IMAGE_PIXELS = None
FMT = "png"


def safe_name(name: str) -> str:
    name = Path(name).stem
    name = re.sub(r'[\\/*?:"<>|]+', "_", name)
    name = re.sub(r"\s+", "_", name).strip("_")
    return name or "document"


def find_pdfs(input_dir: Path):
    return sorted([p for p in input_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf"])


def document_paths(pdf_files, output_root):
    """Reject ambiguous output names before starting any parallel work."""
    paths = {}
    seen = {}
    for pdf in pdf_files:
        name = safe_name(pdf.name)
        key = name.casefold()
        if key in seen:
            raise ValueError(f"{seen[key]} and {pdf} share the output folder {name}. Rename one PDF.")
        seen[key] = pdf
        paths[pdf] = output_root / name
    return paths


def page_dpis(pdf_path: Path, n_pages: int):
    """dpi для каждой страницы: RENDER_DPI, а для больших листов — меньше, чтобы не превысить MAX_PAGE_PIXELS."""
    info = pdfinfo_from_path(str(pdf_path), poppler_path=POPPLER_PATH, first_page=1, last_page=n_pages)
    dpis = []
    for i in range(1, n_pages + 1):
        size = info.get(f"Page {i:>4} size") or (info.get("Page size") if i == 1 else None)
        m = re.match(r"\s*([\d.]+)\s*x\s*([\d.]+)", size or "")
        dpi = DPI
        if m:
            w_in, h_in = float(m.group(1)) / 72, float(m.group(2)) / 72
            if w_in * h_in * DPI * DPI > MAX_PAGE_PIXELS:
                dpi = max(50, int((MAX_PAGE_PIXELS / (w_in * h_in)) ** 0.5))
        dpis.append(dpi)
    return dpis


def iter_pdf_pages(pdf_path: Path, output_dir: Path):
    """Рендерит PDF порциями по RENDER_CHUNK страниц и отдаёт (строка манифеста, картинка).

    В памяти одновременно не больше RENDER_CHUNK страниц, поэтому размер отчёта
    не важен. Исходный рендер сохраняется на диск, только если SAVE_RAW_PAGES = True.
    """
    n_pages = int(pdfinfo_from_path(str(pdf_path), poppler_path=POPPLER_PATH)["Pages"])
    dpis = page_dpis(pdf_path, n_pages)
    pages_raw_dir = ensure_dir(output_dir / "pages_raw") if SAVE_RAW_PAGES else None

    first = 1
    while first <= n_pages:
        # Порция — подряд идущие страницы с одинаковым dpi, не больше RENDER_CHUNK
        dpi = dpis[first - 1]
        last = first
        while last < n_pages and last - first + 1 < RENDER_CHUNK and dpis[last] == dpi:
            last += 1
        images = convert_from_path(
            pdf_path,
            dpi=dpi,
            fmt=FMT,
            first_page=first,
            last_page=last,
            poppler_path=POPPLER_PATH,
        )
        for idx, img in enumerate(images, start=first):
            page_path = ""
            if pages_raw_dir:
                page_path = pages_raw_dir / f"page_{idx:04d}.{FMT}"
                img.save(page_path)
                page_path = str(page_path.resolve())
            yield {"page_id": idx, "source": str(pdf_path.resolve()), "image_path": page_path, "render_dpi": dpi}, img
        del images
        first = last + 1


def aggregate_entity_frequencies(all_entity_rows, output_csv: Path):
    counter = Counter()
    for row in all_entity_rows:
        key = (row.get("type", ""), row.get("text", ""))
        counter[key] += 1

    with open(output_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["type", "text", "count"])
        writer.writeheader()
        for (entity_type, entity_text), count in sorted(counter.items(), key=lambda item: (-item[1], item[0])):
            writer.writerow({
                "type": entity_type,
                "text": entity_text,
                "count": count,
            })


def process_one_pdf(pdf_path: Path, output_dir: Path):
    output_dir = ensure_dir(output_dir)
    processed_dir = ensure_dir(output_dir / "processed_pages")
    debug_dir = ensure_dir(output_dir / "layout_debug") if SAVE_LAYOUT_DEBUG else None
    ocr_dir = ensure_dir(output_dir / "ocr_text")

    manifest = []
    page_rows = []
    entity_rows = []
    texts = []

    for row, img in iter_pdf_pages(pdf_path, output_dir):
        manifest.append(row)
        page_id = row["page_id"]
        processed_path = processed_dir / f"page_{page_id:04d}.png"
        debug_path = debug_dir / f"page_{page_id:04d}.png" if debug_dir else None
        ocr_base = ocr_dir / f"page_{page_id:04d}"

        pre = preprocess_image(img, processed_path)
        img.close()
        lay = analyze_layout(processed_path, debug_path)
        ocr = run_tesseract(processed_path, ocr_base)

        text = ocr.get("ocr_text", "") or ""
        texts.append(text)

        ents = extract_entities(text)
        for e in ents:
            entity_rows.append({
                "page_id": page_id,
                "source_pdf": str(pdf_path.resolve()),
                **e
            })

        page_rows.append({
            "page_id": page_id,
            "source": row["source"],
            "image_path": row["image_path"],
            "render_dpi": row["render_dpi"],
            "source_pdf": str(pdf_path.resolve()),
            **pre,
            **lay,
            "ocr_available": ocr.get("ocr_available", False),
            "ocr_text_path": ocr.get("text_path"),
            "ocr_error": ocr.get("ocr_error", ""),
            "num_entities": len(ents),
            "num_chars_ocr": len(text),
        })

    # One PDF is one document, even when OCR returned many page texts.
    stats = corpus_stats(["\n".join(texts)])
    save_outputs(output_dir, manifest, page_rows, entity_rows, stats)

    return {
        "pages": len(page_rows),
        "entities": len(entity_rows),
        "ocr_pages": sum(1 for r in page_rows if r.get("ocr_available")),
        "entity_rows": entity_rows,
    }


def init_worker():
    # Несколько процессов Tesseract с OpenMP-потоками мешают друг другу;
    # при параллельной обработке отчётов каждый Tesseract работает в один поток.
    os.environ["OMP_THREAD_LIMIT"] = "1"


def run_job(pdf_path: Path, doc_output_dir: Path):
    """Обработка одного отчёта в отдельном процессе. Исключения возвращаются, а не теряются."""
    t0 = time.time()
    try:
        result = process_one_pdf(pdf_path, doc_output_dir)
        missing = result["pages"] - result["ocr_pages"]
        if missing:
            result["status"] = "partial" if result["ocr_pages"] else "failed"
            result["error"] = f"OCR failed on {missing} of {result['pages']} pages. See page_analysis.csv"
        else:
            result["status"] = "success"
    except Exception as e:
        result = {"status": "failed", "error": str(e), "traceback": traceback.format_exc(), "entity_rows": []}
    result["seconds"] = round(time.time() - t0, 1)
    return result


def cached_result(doc_dir):
    """Reuse complete reports only. A successful OCR call may produce empty text."""
    if not (doc_dir / "report.md").is_file():
        return None
    try:
        pages = pd.read_csv(doc_dir / "page_analysis.csv", usecols=["page_id", "ocr_available", "num_entities"])
        manifest = pd.read_csv(doc_dir / "pages_manifest.csv", usecols=["page_id"])
        if pages.empty or not pages["page_id"].equals(manifest["page_id"]):
            return None
        if not pages["ocr_available"].astype(str).eq("True").all():
            return None
        for page_id in pages["page_id"]:
            if not (doc_dir / "ocr_text" / f"page_{page_id:04d}.txt").is_file():
                return None
        try:
            entities = pd.read_csv(doc_dir / "entities.csv", usecols=["type", "text"], dtype=str)
        except pd.errors.EmptyDataError:
            # Legacy reports with no matches have an empty CSV without headers.
            entities = pd.DataFrame(columns=["type", "text"])
        if pages["num_entities"].sum() != len(entities):
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    rows = entities.fillna("").to_dict("records")
    return {
        "status": "skipped",
        "pages": len(pages),
        "ocr_pages": len(pages),
        "entities": len(rows),
        "entity_rows": rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="input_reports", help="Folder with PDF files")
    ap.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Output root directory")
    ap.add_argument("--skip-existing", action="store_true", help="Reuse reports with complete OCR output")
    ap.add_argument("--workers", type=int, default=WORKERS, help=f"Reports processed in parallel (default {WORKERS})")
    args = ap.parse_args()
    workers = max(1, args.workers)

    input_dir = Path(args.input)
    if not input_dir.is_dir():
        ap.error(f"Input directory not found: {input_dir}")
    pdf_files = find_pdfs(input_dir)
    if not pdf_files:
        ap.error(f"No PDF files found in: {input_dir}")
    output_root = Path(args.output)
    try:
        paths = document_paths(pdf_files, output_root)
    except ValueError as exc:
        ap.error(str(exc))

    batch_summary_path = output_root / "batch_summary.csv"
    batch_errors_path = output_root / "batch_errors.csv"
    batch_entity_freq_path = output_root / "batch_entity_frequencies.csv"

    summary_rows = []
    error_rows = []
    all_entity_rows = []

    print(f"Found PDF files: {len(pdf_files)}")
    print(f"Input directory: {input_dir}")
    print(f"Output directory: {output_root}")
    print(f"Using Poppler: {POPPLER_PATH}")
    model = Path(TESSDATA_DIR) / f"{OCR_LANG}.traineddata"
    print(f"Render: {DPI} dpi, binarize: {BINARIZE}")
    print(f"OCR model: {model if model.exists() else 'installed with Tesseract (tessdata_best not found)'}")
    print(f"Max page size: {MAX_PAGE_PIXELS / 1e6:.0f} Mpx (larger sheets are rendered at lower dpi)")
    print(f"Workers: {workers}, render chunk: {RENDER_CHUNK} pages, "
          f"save raw pages: {SAVE_RAW_PAGES}, save layout debug: {SAVE_LAYOUT_DEBUG}")

    def record(pdf_path, doc_output_dir, result):
        status = result["status"]
        message = result.get("error", "")
        all_entity_rows.extend(result.get("entity_rows", []))
        summary_rows.append({
            "pdf_name": pdf_path.name,
            "pdf_path": str(pdf_path.resolve()),
            "status": status,
            "pages": result.get("pages", ""),
            "ocr_pages": result.get("ocr_pages", ""),
            "entities": result.get("entities", ""),
            "output_dir": str(doc_output_dir.resolve()),
            "message": message,
        })
        if status in ("failed", "partial"):
            error_rows.append({
                "pdf_name": pdf_path.name,
                "pdf_path": str(pdf_path.resolve()),
                "error": message,
                "traceback": result.get("traceback", ""),
            })
        if status != "skipped":
            detail = message or (f"pages={result['pages']}, entities={result['entities']}, "
                                 f"{result['seconds']} s")
            print(f"[{len(summary_rows)}/{len(paths)}] {status} {pdf_path.name}: {detail}")

    jobs = []
    for pdf_path, doc_output_dir in paths.items():
        cached = cached_result(doc_output_dir) if args.skip_existing else None
        if cached is not None:
            record(pdf_path, doc_output_dir, cached)
        else:
            jobs.append((pdf_path, doc_output_dir))

    print(f"Skipped (already processed): {len(summary_rows)}, to process: {len(jobs)}")
    if jobs:
        check_poppler(POPPLER_PATH)
        if not TESSERACT_EXE.is_file():
            ap.error(f"Tesseract executable not found: {TESSERACT_EXE}")
    ensure_dir(output_root)
    # Крупные отчёты — первыми, чтобы в конце не ждать один большой файл
    jobs.sort(key=lambda j: j[0].stat().st_size, reverse=True)

    t_start = time.time()
    if workers == 1:
        init_worker()
        for done, (pdf_path, doc_output_dir) in enumerate(jobs, start=1):
            print(f"[{done}/{len(jobs)}] PROCESSING: {pdf_path.name}")
            record(pdf_path, doc_output_dir, run_job(pdf_path, doc_output_dir))
    elif jobs:
        with ProcessPoolExecutor(max_workers=workers, initializer=init_worker) as pool:
            futures = {pool.submit(run_job, p, d): (p, d) for p, d in jobs}
            for fut in as_completed(futures):
                pdf_path, doc_output_dir = futures[fut]
                try:
                    result = fut.result()
                except Exception as e:  # процесс упал целиком, например из-за нехватки памяти
                    result = {"status": "failed", "error": f"worker crashed: {e}",
                              "traceback": traceback.format_exc()}
                record(pdf_path, doc_output_dir, result)
    print(f"Processing time: {round((time.time() - t_start) / 60, 1)} min")

    summary_rows.sort(key=lambda r: r["pdf_name"])
    with open(batch_summary_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "pdf_name",
                "pdf_path",
                "status",
                "pages",
                "ocr_pages",
                "entities",
                "output_dir",
                "message",
            ],
        )
        writer.writeheader()
        writer.writerows(summary_rows)

    with open(batch_errors_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "pdf_name",
                "pdf_path",
                "error",
                "traceback",
            ],
        )
        writer.writeheader()
        writer.writerows(error_rows)

    aggregate_entity_frequencies(all_entity_rows, batch_entity_freq_path)
    counts = Counter(row["status"] for row in summary_rows)

    print("\n=== BATCH COMPLETE ===")
    print(f"Total PDFs: {len(pdf_files)}")
    for status in ("success", "partial", "failed", "skipped"):
        print(f"{status.title()}: {counts[status]}")
    print(f"Summary: {batch_summary_path}")
    print(f"Errors: {batch_errors_path}")
    print(f"Entity frequencies: {batch_entity_freq_path}")
    if error_rows:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
