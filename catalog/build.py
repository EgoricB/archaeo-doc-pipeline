"""Build the public catalog, analytical report and optional offline website."""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from urllib.parse import quote, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "dar-site"
CSV = SITE / "data/reports.csv"
REPORT = ROOT / "docs/catalog.md"
MULTI = "Несколько лет"
UNKNOWN = "Без года"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def clean(value):
    return " ".join(value.split())


def authors(value):
    return list(dict.fromkeys(clean(x) for x in value.split(",") if x.strip()))


def date_group(year):
    if not year:
        return UNKNOWN
    return year if year.isdigit() and len(year) == 4 else MULTI


def by_filename(urls):
    index = {}
    for n, url in enumerate(urls, 1):
        parsed = urlsplit(url)
        filename = unquote(Path(parsed.path).stem)
        if parsed.hostname not in {
            "www.archaeolog.ru",
            "archaeolog.ru",
        } or not parsed.path.endswith(".pdf"):
            raise ValueError(f"Недопустимый адрес PDF в строке {n}")
        if filename in index:
            raise ValueError(f"Повтор ссылки для {filename}")
        index[filename] = n
    return index


def records():
    raw = read(ROOT / "data/reports_catalog.csv")
    urls = (ROOT / "data/report_urls.txt").read_text(encoding="utf-8-sig")
    index = by_filename([u.strip() for u in urls.splitlines() if u.strip()])
    if not raw or any(
        "" in values or len(values) != len(raw)
        for values in ({clean(r[key]) for r in raw} for key in ("serial", "filename", "code"))
    ):
        raise ValueError("Пустой каталог или повтор номера, имени файла либо шифра")
    pilot = {}
    for entry in read(ROOT / "data/pilot_pages.csv"):
        key, pages = entry["report_id"], int(entry["page_count"])
        if key in pilot or pages < 1:
            raise ValueError(f"Ошибка в таблице страниц пилота для {key}")
        pilot[key] = pages
    sample = defaultdict(list)
    for r in read(ROOT / "ground_truth/sample.csv"):
        sample[r["file"]].append(r["page"])
    result = []
    for r in raw:
        name = r["filename"]
        if name not in index:
            raise ValueError(f"Нет ссылки для {name}")
        doc = f"{index[name]:04d}_{name}"
        year = clean(r["year"])
        result.append(
            dict(
                serial=int(r["serial"]),
                code=clean(r["code"]),
                filename=name,
                document=doc.replace(" ", "_"),
                author=clean(r["author"]),
                title=clean(r["title"]),
                year=year,
                year_group=date_group(year),
                expedition=clean(r["expedition"]),
                pagescount=None if r["pagescount"] in ("", "NULL") else int(r["pagescount"]),
                filesizebytes=int(r["filesizebytes"]),
                pdf_url=f"https://archaeolog.ru/media/reports/{quote(name)}.pdf",
                author_count=len(authors(r["author"])),
                review_pages=", ".join(sample[doc + ".pdf"]),
                pilot_pdf_pages=pilot.get(doc),
            )
        )
    linked = {f"{index[r['filename']]:04d}_{r['filename']}" for r in raw}
    if set(pilot) - linked or set(sample) - {name + ".pdf" for name in linked}:
        raise ValueError("В пилоте или выборке есть файл без записи каталога")
    return result


def number(x):
    return f"{x:,}".replace(",", " ")


def pct(n, total):
    return f"{n / total:.1%}".replace(".", ",") if total else "—"


def analysis(rows):
    groups = defaultdict(list)
    names = Counter()
    for r in rows:
        groups[r["year_group"]].append(r)
        names.update(authors(r["author"]))
    pages = [r["pagescount"] for r in rows if r["pagescount"] is not None]
    total = sum(pages)
    n = len(rows)
    size = sum(r["filesizebytes"] for r in rows)
    recent = [r for r in rows if r["year_group"] in ("1947", "1948", "1949")]
    large = [p for p in pages if p >= 100]
    review = [r for r in rows if r["review_pages"]]
    pilot = [r for r in rows if r["pilot_pdf_pages"] is not None]
    gb = f"{size / 1e9:.2f}".replace(".", ",")
    body = [
        "# Состав каталога полевых отчётов",
        "",
        "[Таблица по отчётам](../dar-site/data/reports.csv) составлена из "
        "[каталога ИА РАН](../data/reports_catalog.csv) и [списка PDF](../data/report_urls.txt). "
        "Единица учёта — один архивный шифр. Один отчёт может охватывать несколько сезонов.",
        "",
        "## Что определяет состав корпуса",
        "",
        f"- **{len(recent)} из {n} отчётов ({pct(len(recent), n)})** имеют единственную дату от 1947 до 1949 года. "
        "При сравнении периодов нужно учитывать неравное число доступных источников.",
        f"- **Отчётов объёмом от 100 страниц — {len(large)}**. Это {pct(len(large), len(pages))} записей с известным объёмом, "
        f"но на них приходится {pct(sum(large), total)} учтённых страниц. При отборе по страницам длинные дела получают больший вес.",
        f"- **Объём по каталогу — {number(total)} стр.** Данные есть для {len(pages)} отчётов. Медиана — {median(pages):g} стр. "
        f"Размер всех PDF по каталогу — {gb} ГБ.",
        "",
        "## Год из каталога",
        "",
        "| Датировка | Отчёты | Доля | Известен объём | Страницы | Медиана, стр. | PDF, МБ |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for key in sorted(groups, key=lambda x: (x in (MULTI, UNKNOWN), x == UNKNOWN, x)):
        sub = groups[key]
        p = [r["pagescount"] for r in sub if r["pagescount"] is not None]
        med = f"{median(p):g}".replace(".", ",") if p else "—"
        mb = sum(r["filesizebytes"] for r in sub) / 1e6
        mb_text = f"{mb:.1f}".replace(".", ",")
        body.append(
            f"| {key} | {len(sub)} | {pct(len(sub), n)} | {len(p)} | {number(sum(p)) if p else '—'} | {med} | {mb_text} |"
        )
    body += [
        "",
        "Каждый шифр входит в одну группу. Диапазоны и перечни лет сохранены целиком. "
        "Год каталога может отличаться от года полевых работ в названии. Единицы десятичные, 1 МБ = 1 000 000 байт.",
        "",
        "## Авторство",
        "",
        f"Число записей с автором — {sum(bool(r['author']) for r in rows)}. После разделения по запятым и выравнивания пробелов "
        f"получено {len(names)} различных написаний имён и {sum(names.values())} связей автора с отчётом. "
        "Каждому соавтору засчитан один отчёт. Варианты написания вручную не объединялись.",
        "",
        "| Автор по каталогу | Отчёты |",
        "|---|---:|",
    ]
    body.extend(
        f"| {name} | {count} |"
        for name, count in sorted(names.items(), key=lambda x: (-x[1], x[0]))[:10]
    )
    body += ["", "## Полнота описания", ""]
    for key, label in [
        ("pagescount", "Нет числа страниц"),
        ("author", "Нет автора"),
        ("year", "Нет года"),
        ("expedition", "Пустое поле экспедиции"),
    ]:
        missing = [r["code"] for r in rows if r[key] in ("", None)]
        body.append(f"- {label} — {len(missing)}" + (". " + ", ".join(missing) if missing else ""))
    body += [
        "",
        "В поле экспедиции встречается явная пометка об отсутствии сведений. "
        "Непустое поле само по себе не подтверждает наличие названия организации.",
        "",
        "## От каталога к исследованию",
        "",
        f"В [выборке для проверки OCR](../ground_truth/sample.csv) представлено {len(review)} дел. "
        f"Из них с объёмом от 100 страниц — {sum((r['pagescount'] or 0) >= 100 for r in review)}. "
        "Для оценки качества на длинных отчётах выборку стоит дополнить страницами из начала, середины и конца таких дел.",
        "",
        f"Для {len(pilot)} дел [пилота](../data/pilot_pages.csv) можно сопоставить оба способа подсчёта. "
        f"По описи в них {sum(r['pagescount'] or 0 for r in pilot)} стр., "
        f"в PDF — {sum(r['pilot_pdf_pages'] for r in pilot)} стр. "
        "Переносить это соотношение на остальной корпус без проверки рискованно.",
        "",
        "Для проверки OCR отбирайте документы внутри групп по году и объёму. Отдельно проверяйте "
        "многолетние дела и пропуски метаданных. Частота фамилии отражает представленность в каталоге. "
        "Для выводов о признании утверждения потребуются связанные документы и публикации.",
        "",
        "В таблице поле `pagescount` передаёт объём по описи, а `pilot_pdf_pages` заполнено "
        "только для 12 дел. Число страниц каждого доступного PDF можно проверить "
        "в [постраничном указателе](../dar-site/data/page-index.json). "
        "[Состав корпуса и правила подсчёта](corpus.md).",
        "",
        "[Описание полей и порядок обновления](../data/README.md)",
        "",
    ]
    return "\n".join(body)


def build(offline=None):
    rows = records()
    CSV.parent.mkdir(exist_ok=True, parents=True)
    with CSV.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(rows[0]), lineterminator="\n", quoting=csv.QUOTE_MINIMAL
        )
        writer.writeheader()
        writer.writerows(rows)
    REPORT.write_text(analysis(rows), encoding="utf-8", newline="\n")
    if offline:
        html = (SITE / "index.html").read_text(encoding="utf-8")
        # Versioned asset URLs in Pages are embedded directly in the offline edition.
        html = re.sub(r'(reader\.js|app\.js|analytics\.js|style\.css)\?v=[\d-]+"', r'\1"', html)
        entities = (SITE / "data/entities.json").read_text(encoding="utf-8").replace("<", "\\u003c")
        analytics = (SITE / "analytics.js").read_text(encoding="utf-8")
        html = html.replace(
            '<script src="analytics.js"></script>',
            f"<script>window.offlineEntities={entities};\n{analytics}</script>",
        )
        css = (SITE / "style.css").read_text(encoding="utf-8")
        js = (SITE / "app.js").read_text(encoding="utf-8")
        reader = (SITE / "reader.js").read_text(encoding="utf-8")
        index = (SITE / "data/page-index.json").read_text(encoding="utf-8").replace("<", "\\u003c")
        html = html.replace(
            '<script src="reader.js"></script>',
            f"<script>window.offlineIndex={index};\n{reader}</script>",
        ).replace('href="ocr/', 'href="https://egoricb.github.io/archaeo-doc-pipeline/ocr/')
        data = json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
        html = html.replace('<link rel="stylesheet" href="style.css" />', f"<style>{css}</style>")
        html = html.replace(
            '<script src="app.js"></script>', f"<script>window.offlineRows={data};\n{js}</script>"
        )
        # Bibliography files are separate from the single-file export.
        html = html.replace(
            '"bibliography/index.html', '"https://egoricb.github.io/archaeo-doc-pipeline/bibliography/index.html'
        )
        for section in ("map", "people", "relations", "case-135"):
            html = html.replace(
                f'href="{section}/"', f'href="https://egoricb.github.io/archaeo-doc-pipeline/{section}/"'
            )
        offline.write_text(html, encoding="utf-8")
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", type=Path, help="Сохранить автономную HTML-версию сайта")
    count = build(parser.parse_args().offline)
    print(f"{count} отчётов. {CSV.name}, {REPORT.name}")
