import json
from pathlib import Path


def ensure_dir(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def check_poppler(directory):
    """Check both tools used by pdf2image before rendering a batch."""
    for name in ("pdftoppm.exe", "pdfinfo.exe"):
        executable = Path(directory) / name
        if not executable.is_file():
            raise SystemExit(f"Poppler executable not found: {executable}")


def save_json(obj, path):
    path = Path(path)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
