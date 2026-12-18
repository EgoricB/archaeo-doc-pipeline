"""Synthetic contrast set, entirely separate from historical material."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor

MODES = ("asserted", "negative", "possible")


def generate():
    for i in range(40):
        author = ("Орлов", "Волков", "Соколов", "Петров", "Белов", "Морозов", "Павлов", "Новиков")[i % 8]
        obj = ("сосуд", "нож", "браслет", "наконечник", "фрагмент")[i % 5]
        for j, mode in enumerate(MODES):
            verb = ("обнаружен", "не обнаружен", "возможно, обнаружен")[j]
            key = f"S{i+1:02d}-{j+1}"
            body = (f"Автор: {author}. Раскоп № {i+11}.\n"
                    f"В слое {i%7+1} {verb} {obj}.\n"
                    f"Глубина слоя {i%3+1},{(17*i+13)%91+9:02d} м.\n"
                    f"План см. на рис. {i+31}.")
            yield key, mode, body, author, obj


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, __version__
    font = ImageFont.truetype(str(args.font), 29)
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    cmd = [str(args.tess), "stdin", "stdout", "--tessdata-dir", str(args.models),
           "-l", "rus", "--psm", "6", "--dpi", "300"]

    def read(record):
        key, mode, body, author, obj = record
        im = Image.new("L", (800, 205), 248)
        ImageDraw.Draw(im).multiline_text((20, 15), body, font=font, spacing=13, fill=18)
        out = []
        pristine = im
        for style in (("medium",) if args.medium_only else ("clean", "medium", "degraded")):
            im = pristine
            if style != "clean":
                rng = random.Random("DAR-1-" + key.split("-")[0])
                level = style == "degraded"
                im = im.resize((358, 92) if level else (456, 117), Image.Resampling.BILINEAR)
                im = im.filter(ImageFilter.GaussianBlur(0.65 if level else 0.5))
                d = 30 if level else 18
                im.putdata([max(0, min(255, v + rng.randint(-d, d))) for v in im.get_flattened_data()])
                im = im.resize((800, 205), Image.Resampling.BICUBIC)
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            result = subprocess.run(cmd, input=buf.getvalue(), env=env, capture_output=True,
                                    check=True, timeout=30)
            out.append(dict(id=key, mode=mode, style=style, reference=body, author=author,
                            obj=obj, reading=result.stdout.decode("utf-8").strip()))
        return out

    meta = dict(pillow=__version__, font=args.font.name, font_sha=digest(args.font),
                model_sha=digest(args.models / "rus.traineddata"),
                tess_sha=digest(args.tess), options=cmd[5:])
    with ThreadPoolExecutor(4) as pool:
        rows = [r for pair in pool.map(read, generate()) for r in pair]
    if args.medium_only:
        old = json.loads(args.out.read_text(encoding="utf-8"))
        assert old["meta"] == meta
        rows.extend(r for r in old["rows"] if r["style"] != "medium")
    rows.sort(key=lambda r: (r["id"], r["style"]))
    args.out.write_text(json.dumps(dict(meta=meta, rows=rows), ensure_ascii=False), encoding="utf-8")
    print("Synthetic readings:", len(rows))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--medium-only", action="store_true")
    for arg in ("font", "tess", "models", "out"):
        cli.add_argument(arg, type=Path)
    run(cli.parse_args())
