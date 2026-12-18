"""Editorial concordance for the 1947 Malyshevo burial 95. No OCR or network."""
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil

HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1] / "dar-site" / "case-135"
IDS = {
    # archival number -> DAR serial and original PDF digest
    135: (135, "ff3a9b8490d0570424c1141848ebd484b11d04afbcb4a510e4d185c97d6d06c8"),
    136: (136, "65f2ce4a025ba9bec49503b36f40b8eab8f32eacbff40dd52cd83b15422d4202"),
    147: (145, "aaba774a646d200472e8cd220cfbb43b3a914274bb1ed97f59dcfa8a3b52768f"),
}
URL = "https://archaeolog.ru/media/reports/%D0%A0-1_%E2%84%96%20"
PAGES = {
    135: {3: "Экспедиция и сезон", 7: "Хронология и муромская группа",
          8: "Убор и датировка, перечень приложений", 9: "Пояснение к номерам на планах",
          34: "Начало описания внизу", 35: "Пункты 1–11", 36: "Пункты 12–14 вверху",
          62: "Строки 320–323", 63: "Строки 324–338", 64: "Строки 339–345 и разрыв привязки"},
    136: {2: "Ивановский областной музей", 3: "Подпись о Хотимльском могильнике"},
    147: {1: "Институт и год экспедиции", 2: "Заглавие и архивный штамп № 147",
          3: "Общий план, участок 1947 года", 27: "План № 95 справа от № 94",
          38: "Фотография комплекса № 95 слева"},
}


def read(name):
    with (HERE / (name + "95.psv")).open(encoding="utf-8-sig") as src:
        return list(csv.DictReader(src, delimiter="|"))


def assemble(db):
    pages = {}
    for number, descriptions in PAGES.items():
        serial, sha = IDS[number]
        for page, title in descriptions.items():
            ref = f"{number}-{page}"
            pages[ref] = dict(ref=ref, archive=number, serial=serial, page=page,
                              page_id=f"{serial:04d}-{page:04d}", title=title,
                              url=URL + f"{number}.pdf#page={page}", pdf_sha256=sha)
    links = [
        dict(report=135, album=147, report_serial=135, album_serial=145,
             basis="Сопоставление DAR", status="По содержанию",
             evidence="Институт, сезон, заглавие, общий план, номер и состав комплекса",
             refs="135-3,135-8,135-35,147-1,147-2,147-3,147-27,147-38"),
        dict(report=135, album=136, report_serial=135, album_serial=136,
             basis="Архивный каталог", status="Расхождение",
             evidence="В альбоме названы областной музей и Хотимльский могильник",
             refs="135-3,136-2,136-3"),
    ]
    rows, claims = read("inventory"), read("arguments")
    keys = [r["key"] for r in rows]
    assert keys == ["pot"] + [str(n) for n in range(320, 346)]
    assert {r["item"] for r in rows if r["item"]} == {
        r[0] for r in db.execute("SELECT item FROM dar135_items WHERE burial='95'")}
    assert [r["key"] for r in rows if not r["item"]] == ["pot"]
    raw = dict(db.execute("SELECT page,text FROM readings WHERE layer='visual'"))
    assert "№ 95" in raw[34] and "№ 95" in raw[8]
    anchors = {}
    for n in [35, 36]:
        matches = list(re.finditer(r"(?m)^(\d{1,2})/", raw[n].split("ПОГРЕБЕНИЕ № 96")[0]))
        for i, hit in enumerate(matches):
            stop = matches[i+1].start() if i+1 < len(matches) else len(raw[n].split("ПОГРЕБЕНИЕ № 96")[0])
            anchors[hit[1]] = (n, hit.start(), stop)
    assert list(anchors) == [str(i) for i in range(1, 15)]
    refs = []

    def cite(kind, key, role, ref, loc="", start=None, stop=None):
        p = pages[ref]
        refs.append(dict(scope=kind, entry=key, role=role, ref=ref, locator=loc,
                         page_id=p["page_id"], url=p["url"], start=start, stop=stop))

    for r in rows:
        key = r["key"]
        assert r["match"] in {"Согласуется", "Вероятно", "Группа", "Открыто"}
        assert r["item"] == key or key == "pot"
        for paragraph in r["paragraph"].split(","):
            n, start, stop = anchors[paragraph]
            cite("find", key, "описание", f"135-{n}", "п. " + paragraph, start, stop)
        r.update(inv_page=None, inv_line=None, attribution="", inventory_url="")
        if r["item"]:
            page, line, method = db.execute(
                "SELECT page,line,method FROM dar135_items WHERE item=? AND burial='95'", (key,)
            ).fetchone()
            expected = 62 if int(key) < 324 else 63 if int(key) < 339 else 64
            assert page == expected
            assert method == ("номер" if key in ("320","324","339") else "повтор")
            r.update(inv_page=page, inv_line=line, attribution=method,
                     inventory_url=pages[f"135-{page}"]["url"])
            cite("find", key, "опись", f"135-{page}", "№ " + key)
        else:
            cite("find", key, "кандидат", "135-64", "№ 347 без привязки")
        cite("find", key, "план", "147-27", "справа, " + (r["mark"] or "без отдельной метки"))
        cite("find", key, "проверка фото", "147-38", "слева")
    assert {p for r in rows for p in r["paragraph"].split(",")} == set(anchors)
    for a in claims:
        assert set(filter(None, a["records"].split(","))) <= set(keys)
        for ref in a["pages"].split(","):
            cite("claim", a["id"], "основание", ref)
    for link in links:
        for ref in link["refs"].split(","):
            cite("link", str(link["album"]), "сопоставление", ref)
    literature, parallels, assessment = (read(n) for n in ("literature", "parallels", "assessment"))
    works = {r["id"]: r for r in literature}
    comparisons = {r["id"]: r for r in parallels}
    assert len(works) == len(literature) and len(comparisons) == len(parallels)
    for r in literature + parallels + assessment:
        assert None not in r and None not in r.values()
        if "refs" in r:
            assert set(r["refs"].split(",")) <= pages.keys()
    for r in parallels:
        assert set(r["records"].split(",")) <= set(keys)
        r["url"] = works[r["work"]]["url"]
        if r["pdf_page"]:
            assert int(r["pdf_page"]) > 0
            r["url"] += "#page=" + r["pdf_page"]
    for r in assessment:
        contexts = {comparisons[k]["context"] for k in r["parallels"].split(",")}
        assert contexts - {"mal95", "malseries", "method"}
        if r["id"] == "date":
            assert "mal95" not in contexts
    return dict(sources=list(pages.values()), links=links, finds=rows, claims=claims, evidence=refs,
                literature=literature, parallels=parallels, assessment=assessment)


def save(db, data, archive=False):
    if archive:
        for p in data["sources"]:
            src = db.execute("""SELECT r.code,r.pdf_url,r.received_sha256,c.page_id
                 FROM reports r JOIN corpus_index c ON r.serial=c.serial
                 WHERE r.serial=? AND c.pdf_page=?""", (p["serial"],p["page"])).fetchone()
            assert src[0].endswith("№ " + str(p["archive"]))
            assert tuple(src[1:]) == (p["url"].split("#")[0],p["pdf_sha256"],p["page_id"])
    pk = {"sources":"ref", "links":"report,album", "finds":"key",
          "claims":"id", "evidence":"scope,entry,role,ref,locator",
          "literature":"id", "parallels":"id", "assessment":"id"}
    numbers = {"page","serial","archive","report","album","report_serial","album_serial",
               "inv_page","inv_line","start","stop"}
    for kind, rows in data.items():
        tbl = "dar95_" + kind
        columns = list(rows[0])
        sql = ",".join('"' + col + '" ' + ("INTEGER" if col in numbers else "TEXT") for col in columns)
        db.execute(f"CREATE TABLE IF NOT EXISTS {tbl} ({sql}, PRIMARY KEY ({pk[kind]}))")
        assert columns == [r[1] for r in db.execute(f"PRAGMA table_info({tbl})")]
        # Only the derived concordance is rebuilt, never the archival records.
        db.execute(f"DELETE FROM {tbl}")
        params = ",".join("?" for _ in columns)
        db.executemany(f"INSERT INTO {tbl} VALUES({params})", [tuple(r[k] for k in columns) for r in rows])


def export(db, public, private):
    data = assemble(db)
    save(db, data)
    for name, entries in data.items():
        dest = public / ("b95-" + name + ".csv")
        with dest.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=entries[0], delimiter=";", lineterminator="\n")
            w.writeheader()
            w.writerows(entries)
        shutil.copyfile(dest, private / dest.name)
    visible = {k:v for k,v in data.items() if k != "evidence"}
    js = json.dumps(visible, ensure_ascii=False, separators=(",",":")).replace("<","\\u003c")
    (public / "b95-data.js").write_text("const case95=" + js + ";\n", encoding="utf-8", newline="\n")
    for f in ["b95-data.js", "b95.js", "b95.css"]:
        shutil.copyfile((public if f == "b95-data.js" else SITE) / f, private / f)
    html = (SITE / "burial-95.html").read_text(encoding="utf-8")
    html = html.replace('lang="ru"', 'lang="ru" data-local="yes"')
    html = html.replace('href="../', 'href="https://egoricb.github.io/archaeo-doc-pipeline/')
    (private / "burial-95.html").write_text(html, encoding="utf-8")
    print("Burial 95", {name:len(rows) for name, rows in data.items()})
