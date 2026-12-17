"""Rebuild the self-contained comparison on the DAR OCR page from summary.json."""

import json
from pathlib import Path

HOME = Path(__file__).resolve().parent
PAGE = HOME.parents[1] / "dar-site/ocr/index.html"
START = "<!-- OCR comparison -->"
END = "<!-- End OCR comparison -->"
SAMPLES = {"all": "Все страницы", "body": "Основной текст", "cover_form": "Служебные листы"}
METHODS = {"tesseract_text": "Tesseract", "pp_text": "PP-OCR", "corpus_text": "Итоговый текст"}
UNITS = {"char": ("Знаки", "CER"), "word": ("Токены", "WER"), "number": ("Числа", "")}


def number(n):
    return f"{n:,}".replace(",", " ")


def edits(n):
    word = "правок"
    if not 11 <= n % 100 <= 14:
        if n % 10 == 1:
            word = "правка"
        elif n % 10 in (2, 3, 4):
            word = "правки"
    return f"{number(n)} {word}"


def chart(ocr):
    lines = []
    for key, title in SAMPLES.items():
        pages = ocr[key]["corpus_text"]["char"]["pages"]
        checked = " checked" if key == "all" else ""
        lines += [
            f'<input type="radio" name="sample" id="sample-{key}"{checked} aria-controls="plot-{key}">',
            f'<label for="sample-{key}">{title} · {pages}</label>',
        ]
    for key in SAMPLES:
        group = ocr[key]
        lines.append(f'<div class="plot" id="plot-{key}">')
        for unit, (name, abbr) in UNITS.items():
            base = group["corpus_text"][unit]["n"]
            suffix = f" <small>{abbr}</small>" if abbr else ""
            lines += [
                '  <article>',
                f'    <h3>{name}{suffix}</h3>',
                f'    <p class="hint">В контрольном чтении — {number(base)}</p>',
                '    <dl>',
            ]
            for method, label in METHODS.items():
                score = group[method][unit]
                if score["n"] != base or not 0 <= score["errors"] <= base:
                    raise ValueError(f"Check denominator or expand chart scale for {key}/{unit}/{method}")
                rate = f'{100 * score["errors"] / base:.2f}'
                lines += [
                    f'      <div class="{method}" style="--rate: {rate}%">',
                    f'        <dt>{label}</dt>',
                    f'        <dd><span>{edits(score["errors"])}</span> {rate.replace(".", ",")} %</dd>',
                    '      </div>',
                ]
            lines += ['    </dl>', '  </article>']
        lines.append('</div>')
    return "\n".join("          " + line for line in lines)


def updated_page(html):
    if html.count(START) != 1 or html.count(END) != 1:
        raise ValueError("Missing or repeated chart markers")
    prefix, rest = html.split(START)
    _, suffix = rest.split(END)
    data = json.loads((HOME / "summary.json").read_bytes())
    return f"{prefix}{START}\n{chart(data['ocr'])}\n          {END}{suffix}"


if __name__ == "__main__":
    raw = PAGE.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    PAGE.write_text(updated_page(PAGE.read_text(encoding="utf-8")), encoding="utf-8", newline=newline)
