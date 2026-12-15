import argparse
import csv
import re
from collections import Counter
from pathlib import Path

from config import ARCHAEO_TERMS, PERIOD_TERMS

# Инициалы и фамилия могут быть разделены пробелами или одним переносом строки.
NAME = r"[А-ЯЁ][а-яё]+(?:[-‑][А-ЯЁ][а-яё]+)*"
GAP = r"[ \t]*(?:\r?\n[ \t]*)?"
INITIALS = rf"[А-ЯЁ]\.{GAP}[А-ЯЁ]\."
PATRONYMIC = r"[А-ЯЁ][а-яё]+(?:(?:вич|ьич)(?:а|у|ем|е)?|(?:вн|ичн)(?:а|ы|е|у|ой|ою))"
PERSON = re.compile(
    rf"\b(?:{INITIALS}{GAP}{NAME}\b|{NAME}\s+{INITIALS}"
    rf"|{NAME}\s+{PATRONYMIC}\s+{NAME}\b|{NAME}\s+{NAME}\s+{PATRONYMIC}\b)"
)
YEAR = re.compile(r"\b(?:18|19|20)\d{2}\b")
# Допускаем «р.Цны» и «д. Лесное Ялтуново», но не захватываем продолжение фразы.
LOCATION = re.compile(
    r"\b(?:(?:р|д|дер)\.[ \t]*|(?:обл\.|река|реки|реке|область|район|село|села|деревня|город)[ \t]+)"
    rf"{NAME}(?:[ \t]+{NAME}){{0,2}}\b"
)


def tokenize(text):
    return re.findall(r"[а-яёa-z\-]{2,}", text.lower())


def extract_entities(text):
    """Смещения start и end задают срез исходного постраничного текста OCR."""
    entities = []

    for kind, pattern in (("PERSON", PERSON), ("YEAR", YEAR), ("LOCATION", LOCATION)):
        for match in pattern.finditer(text):
            entities.append(
                {"type": kind, "text": match.group(), "start": match.start(), "end": match.end()}
            )

    # Для словарных терминов сохраняем прежний подсчёт по страницам.
    # Смещения указывают на первое совпадение, text содержит ключ словаря.
    for kind, terms in (("ARCHAEO_TERM", ARCHAEO_TERMS), ("PERIOD_TERM", PERIOD_TERMS)):
        for term in terms:
            pattern = re.escape(term).replace(r"\ ", r"\s+")
            if kind == "ARCHAEO_TERM":
                pattern = r"\b" + pattern
            elif term == "неолит":
                # Различать неолит и энеолит, сохраняя «поздненеолитический».
                pattern = r"(?<!э)" + pattern
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                entities.append(
                    {"type": kind, "text": term, "start": match.start(), "end": match.end()}
                )

    return entities


def corpus_stats(texts):
    cnt = Counter()
    for t in texts:
        cnt.update(tokenize(t))

    return {
        "num_documents": len(texts),
        "num_tokens": int(sum(cnt.values())),
        "top_50_tokens": cnt.most_common(50),
    }


def export_entities(results: Path, output: Path):
    """Пересобрать сводку из доступных страниц без изменения старых результатов."""
    if output.exists():
        raise FileExistsError(f"Файл уже существует: {output}")
    rows = []
    pages = skipped = 0
    for manifest in sorted(results.glob("*/page_analysis.csv")):
        document = manifest.parent
        with manifest.open(encoding="utf-8-sig", newline="") as src:
            for page in csv.DictReader(src):
                if page["ocr_available"].lower() != "true":
                    skipped += 1
                    continue
                page_id = int(page["page_id"])
                # Старые абсолютные пути в манифесте могут указывать на другой компьютер.
                path = document / "ocr_text" / f"page_{page_id:04d}.txt"
                text = path.read_text(encoding="utf-8")
                pages += 1
                for entity in sorted(extract_entities(text), key=lambda e: e["start"]):
                    rows.append(
                        {
                            "document": document.name,
                            "page_id": page_id,
                            **entity,
                            "match": text[entity["start"] : entity["end"]],
                        }
                    )
    if not pages:
        raise ValueError(f"Нет страниц с доступным OCR в {results}")
    fields = ["document", "page_id", "type", "text", "start", "end", "match"]
    with output.open("x", encoding="utf-8-sig", newline="") as dest:
        writer = csv.DictWriter(dest, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return pages, skipped, len(rows)


def main():
    parser = argparse.ArgumentParser(description="Собрать сущности из постраничного OCR")
    parser.add_argument(
        "--results", required=True, type=Path, help="Каталог результатов run_pipeline.py"
    )
    parser.add_argument("--out", required=True, type=Path, help="Путь к новому CSV")
    args = parser.parse_args()
    try:
        pages, skipped, count = export_entities(args.results, args.out)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    print(f"Страниц обработано: {pages}, пропущено без OCR: {skipped}, совпадений: {count}")


if __name__ == "__main__":
    main()
