"use strict";
const $ = (id) => document.getElementById(id);
const fmt = (n) => n.toLocaleString("ru-RU", { maximumFractionDigits: 2 });
const norm = (v) => String(v).toLowerCase().replaceAll("ё", "е").replace(/\s+/g, " ").trim();
const names = (r) => [
  ...new Set(
    r.author
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean),
  ),
];
const sum = (a) => a.reduce((x, y) => x + y, 0);
const groups = ["Несколько лет", "Без года"];
const pageSize = 12;
let rows = [],
  matches = [],
  page = 1,
  years = [],
  ready = false;
function el(tag, text, cls) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

// A schematic contour drawing for the masthead. No geographic coordinates.
function contours() {
  let art = "";
  for (let i = 0; i < 32; i++) {
    let path = "";
    for (let j = 0; j <= 220; j++) {
      const t = (j * Math.PI) / 110;
      const r =
        (19 + 8 * i) *
        (1 +
          0.12 * Math.sin(3 * t + i * 0.037) +
          0.07 * Math.cos(5 * t) +
          0.035 * Math.sin(9 * t + i * 0.063));
      const x = 336 + 1.5 * r * Math.cos(t) + 0.55 * r * Math.sin(t);
      const y = 142 + 0.83 * r * Math.sin(t);
      path += (j ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1);
    }
    art +=
      '<path d="' +
      path +
      'Z" fill="none" stroke="#9cbca4" stroke-opacity="' +
      (i % 5 === 0 ? 0.73 : 0.45) +
      '" stroke-width="' +
      (i % 5 === 0 ? 1.2 : 0.7) +
      '"/>';
  }
  $("map").innerHTML =
    art +
    '<g stroke="#ecc797" fill="none" transform="rotate(-16 350 140)">' +
    '<path d="M314 78h106v120H314zM314 118h106m-106 40h106m-71-80v120m35-120v120" stroke-width="1.3"/>' +
    '<path d="M349 118h35v40h-35zM384 158h36v40h-36z" fill="#ecc797" fill-opacity=".26"/>' +
    '<path d="M367 5v270M97 138h478" stroke-dasharray="4 6"/><circle cx="367" cy="138" r="4" fill="#ecc797"/>' +
    '<path d="M210 78h22m-11-11v22m260 109h22m-11-11v22"/></g>';
}

// The builder collapses line breaks in the display fields, retaining the raw CSV separately.
function parseCSV(data) {
  const [header, ...lines] = data.trim().split(/\r?\n/);
  const fields = header.split(",");
  return lines.map((line) => {
    const cells = [];
    let cell = "",
      quoted = false;
    for (let i = 0; i < line.length; i++) {
      const c = line[i];
      if (c === '"' && quoted && line[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (c === '"') quoted = !quoted;
      else if (c === "," && !quoted) {
        cells.push(cell);
        cell = "";
      } else cell += c;
    }
    cells.push(cell);
    if (quoted || cells.length !== fields.length) throw Error("CSV");
    const result = Object.fromEntries(fields.map((f, i) => [f, cells[i]]));
    for (const f of ["serial", "pagescount", "filesizebytes", "author_count", "pilot_pdf_pages"])
      result[f] = cells[fields.indexOf(f)] === "" ? null : Number(result[f]);
    return result;
  });
}
// Several catalogue entries can resolve to one downloaded PDF.
const pdfId = (r) => pageReader.duplicateOf(r.serial) || r.serial;
const pdfLength = (r) => pageReader.pdf(r.serial)?.count;
function exportRows() {
  const seen = new Set();
  return matches.map((r) => {
    const serial = pdfId(r), size = pdfLength(r);
    const first = !seen.has(serial);
    seen.add(serial);
    return {...r, pdf_source_serial: size == null ? null : serial,
      pdf_pages: size, pdf_pages_counted: size == null ? null : first ? size : 0};
  });
}
function download() {
  const records = exportRows();
  const keys = Object.keys(records[0]);
  const escape = (v) => '"' + String(v ?? "").replaceAll('"', '""') + '"';
  const lines = records.map((r) => keys.map((k) => escape(r[k])).join(","));
  const file = new Blob(["\uFEFF" + [keys.join(","), ...lines].join("\r\n")], {
    type: "text/csv;charset=utf-8",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = "dar-" + matches.length + ".csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
function details(r) {
  $("ref").textContent = r.code;
  $("detailTitle").textContent = r.title;
  const list = $("fields");
  list.replaceChildren();
  const values = [
    ["Автор", r.author],
    ["Год отчёта", r.year],
    ["Экспедиция", r.expedition],
    ["Страниц по каталогу", r.pagescount],
    ["Размер по описи", fmt(r.filesizebytes / 1e6) + " МБ"],
    ["Файл", r.filename + ".pdf"],
    ["Код документа", r.document],
  ];
  if (r.review_pages) values.push(["Страница для проверки OCR", r.review_pages]);
  if (r.pilot_pdf_pages) values.push(["Страниц PDF в пилоте", r.pilot_pdf_pages]);
  pageReader.card(r, values);
  for (const [key, value] of values) list.append(el("dt", key), el("dd", value || "Нет сведений"));
  const source = rows.find(row => row.serial === pageReader.duplicateOf?.(r.serial)) || r;
  for (const link of document.querySelectorAll("#exploreReport [data-index]")) {
    const target = new URL(link.href);
    target.searchParams.set("report", source.serial);
    link.href = target;
    link.title = source === r ? r.code : "По доступному PDF " + source.code;
  }
  $("pdf").href = r.pdf_url;
  $("biblioFile").href = "bibliography/index.html#reports/dar/" + r.serial;
  $("detail").showModal();
  $("detail").scrollTop = 0;
}
function showPage() {
  const start = (page - 1) * pageSize;
  $("list").replaceChildren();
  for (const r of matches.slice(start, start + pageSize)) {
    const row = el("button", "", "row");
    const title = el("span", "", "desc");
    title.append(el("strong", r.title), el("em", r.author || "Автор не указан"));
    row.append(
      el("span", "№ " + r.code.split("№").pop().trim(), "id"),
      title,
      el("span", r.year || "Без года"),
      el("span", pdfLength(r) ?? "—", "pg"),
      el("b", "→"),
    );
    row.onclick = () => details(r);
    $("list").append(row);
  }
  $("page").textContent = page + " / " + Math.ceil(matches.length / pageSize);
  $("prev").disabled = page === 1;
  $("next").disabled = start + pageSize >= matches.length;
}
function bars(id, values, action) {
  const max = Math.max(1, ...values.map((x) => x[1]));
  $(id).replaceChildren();
  for (const [label, count, value] of values) {
    const row = el(action ? "button" : "div", "", "bar");
    const bar = el("i", "");
    bar.style.width = (100 * count) / max + "%";
    row.append(el("span", label), bar, el("b", fmt(count)));
    if (action) row.onclick = () => action(value ?? label);
    $(id).append(row);
  }
}
function selectFilter(field, v) {
  $(field).value = v;
  location.hash = "catalog";
  render();
}
function pdfSummary(records) {
  const docs = new Map();
  for (const r of records) {
    const doc = pageReader.pdf(r.serial);
    if (!doc?.count || doc.count !== doc.pages.length) return null;
    docs.set(pdfId(r), doc);
  }
  const sizes = [], kinds = Array.from({length: 4}, () => [0, 0]);
  for (const doc of docs.values()) {
    sizes.push(doc.count);
    for (const [type, length] of doc.pages) {
      kinds[type][0]++;
      if (length > 0) kinds[type][1]++;
    }
  }
  sizes.sort((a, b) => a - b);
  const n = sizes.length;
  const median = (sizes[Math.floor((n - 1) / 2)] + sizes[Math.floor(n / 2)]) / 2;
  return {sizes, kinds, median, total: sum(sizes), withText: sum(kinds.map(k => k[1]))};
}
function showPdfStats({sizes, kinds, median, total, withText}) {
  $("stats").replaceChildren();
  for (const [label, value] of [
    ["Уникальных PDF", sizes.length],
    ["Страниц в PDF", total],
    ["Страниц с текстом", withText],
    ["Страниц без текста", total - withText],
  ]) {
    const box = el("span", label);
    box.append(el("strong", fmt(value)));
    $("stats").append(box);
  }
  const duplicates = matches.filter(r => pageReader.duplicateOf(r.serial));
  const pairs = duplicates.map(r => [r, rows.find(x => x.serial === pdfId(r))]
    .map(x => "№ " + x.code.split("№").pop().trim()).join(" и ")).join(", ");
  $("countBasis").textContent = "Каждый файл учтён один раз по контрольной сумме SHA-256." +
    (pairs ? " Один и тот же файл получен для каждой пары шифров " + pairs + "." : "");
  const body = $("kindRows");
  body.replaceChildren();
  function addRow(label, [count, text]) {
    const tr = el("tr", ""), th = el("th", label);
    th.scope = "row";
    tr.append(th, el("td", fmt(count)), el("td", fmt(text)), el("td", fmt(count - text)));
    body.append(tr);
  }
  addRow("Текст", kinds[1]);
  addRow("Таблица", kinds[2]);
  addRow("Изображение", kinds[3]);
  addRow("Без содержания", kinds[0]);
  addRow("Итого", [total, withText]);
  const long = sizes.filter(p => p >= 100);
  bars("dist", [
    ["Менее 20 стр.", sizes.filter(p => p < 20).length],
    ["20–99 стр.", sizes.filter(p => p >= 20 && p < 100).length],
    ["От 100 стр.", long.length],
  ]);
  $("coverage").textContent = "Медиана — " + fmt(median) + " стр. В файлах от 100 страниц — " +
    fmt(sum(long)) + " стр. (" + fmt(100 * sum(long) / total) + " % выборки).";
  const date = new Date(pageReader.snapshot()).toLocaleDateString("ru-RU", {timeZone:"Europe/Moscow"});
  $("pageSource").textContent = (pageReader.isLocal() ? "Локальный файл" : "Постраничный индекс DAR") +
    " от " + date + ". Для проверки в CSV суммируйте столбец pdf_pages_counted.";
}
function analytics() {
  entityAnalytics.show([...new Set(matches.map(pdfId))]);
  const pdf = pdfSummary(matches);
  $("pdfAnalysis").hidden = !pdf;
  $("indexWarning").hidden = Boolean(pdf);
  if (pdf) showPdfStats(pdf);
  const people = new Map();
  for (const r of matches)
    for (const name of names(r)) people.set(name, 1 + (people.get(name) || 0));
  const listed = matches.filter(r => r.pagescount != null);
  const missing = matches.filter(r => r.pagescount == null);
  const missingIds = missing.map(r => "№ " + r.code.split("№").pop().trim());
  $("reconcile").hidden = !pdf;
  if (pdf) {
    const comparable = listed.filter(r => !pageReader.duplicateOf(r.serial));
    const same = comparable.filter(r => r.pagescount === pdfLength(r)).length;
    const duplicatePages = sum(listed.filter(r => pageReader.duplicateOf(r.serial)).map(r => r.pagescount));
    const unique = new Set(matches.filter(r => !pageReader.duplicateOf(r.serial)).map(r => r.serial));
    const linked = new Set(matches.map(pdfId).filter(id => !unique.has(id)));
    const parts = [];
    if (comparable.length) parts.push("Записей с отдельным PDF и указанным объёмом — " +
      fmt(comparable.length) + ". По описи у них " + fmt(sum(comparable.map(r => r.pagescount))) +
      " стр., в PDF — " + fmt(sum(comparable.map(pdfLength))) +
      " стр. Совпадений по объёму — " + fmt(same) + ".");
    if (missing.length) parts.push("В файлах без указания объёма в описи — " +
      fmt(sum(missing.filter(r => !pageReader.duplicateOf(r.serial)).map(pdfLength))) + " стр.");
    if (duplicatePages) parts.push("На шифры с повторными ссылками в описи приходится " +
      fmt(duplicatePages) + " стр. Отдельных PDF по этим ссылкам нет.");
    if (linked.size) parts.push("Для выбранных повторных ссылок учтены доступные PDF — " +
      fmt(sum([...linked].map(id => pageReader.pdf(id).count))) + " стр.");
    $("comparison").textContent = parts.join(" ");
  }
  $("archiveBasis").textContent = (listed.length
    ? "По описи — " + fmt(sum(listed.map(r => r.pagescount))) + " стр. Объём указан у " +
      fmt(listed.length) + " из " + fmt(matches.length) + " записей."
    : "В описи нет сведений об объёме выбранных дел.") +
    (missing.length ? " Без объёма в описи — " + missingIds.join(", ") + "." : "") +
    " Вариантов написания имён авторов — " + fmt(people.size) + ".";
  bars(
    "years",
    years.map((y) => [y, matches.filter((r) => r.year_group === y).length]).filter((x) => x[1]),
    (v) => selectFilter("year", v),
  );
  bars(
    "authors",
    [...people].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "ru")).slice(0, 8),
    (v) => selectFilter("author", v),
  );
  if (!people.size) $("authors").textContent = "Автор не указан.";
}
function render() {
  if (!ready) return;
  const route = location.hash.slice(1).split("/")[0];
  const tab = ["about", "analytics", "pages"].includes(route) ? route : "catalog";
  for (const a of document.querySelectorAll("nav a")) {
    if (a.hash === "#" + tab) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  $("projectInfo").hidden = tab !== "about";
  $("workspace").hidden = tab === "about" || tab === "pages";
  $("reader").hidden = tab !== "pages";
  document.body.classList.toggle("reading", tab === "pages");
  if (tab === "pages") return pageReader.show();
  if (tab === "about") return;
  $("heading").textContent = tab === "analytics" ? "Аналитика" : "Каталог";
  const q = norm($("query").value),
    y = $("year").value,
    a = $("author").value,
    v = $("volume").value;
  const subset = $("subset").value;
  const number = q.match(/^(?:№\s*)?(\d{1,3}[а-я]?)$/);
  matches = rows.filter((r) => {
    if (subset === "review" && !r.review_pages) return false;
    if (subset === "pilot" && !r.pilot_pdf_pages) return false;
    const pages = pdfLength(r);
    const size =
      pages == null
        ? "none"
        : pages < 20
          ? "short"
          : pages < 100
            ? "medium"
            : "long";
    const text = norm(
      [r.code, r.title, r.author, r.expedition, r.filename, r.document, r.year].join(" "),
    );
    return (
      (!y || y === r.year_group) &&
      (!a || names(r).includes(a)) &&
      (!v || size === v) &&
      (number
        ? norm(r.code.split("№").pop()) === number[1]
        : q.split(" ").every((word) => text.includes(word)))
    );
  });
  const sort = $("sort").value;
  if (sort === "pages") matches.sort((a, b) => (pdfLength(b) ?? -1) - (pdfLength(a) ?? -1));
  if (sort === "year")
    matches.sort((a, b) => years.indexOf(a.year_group) - years.indexOf(b.year_group));
  if (sort === "author")
    matches.sort((a, b) => (a.author || "яя").localeCompare(b.author || "яя", "ru"));
  $("sort").hidden = tab === "analytics";
  $("found").textContent = "Записей описи " + matches.length + " из " + rows.length;
  $("download").disabled = !matches.length;
  $("empty").hidden = !!matches.length;
  $("catalogRows").hidden = tab !== "catalog" || !matches.length;
  $("analysisContent").hidden = tab !== "analytics" || !matches.length;
  page = 1;
  if (matches.length) tab === "analytics" ? analytics() : showPage();
}
async function init() {
  contours();
  if (window.darCSV) rows = parseCSV(window.darCSV);
  else if (window.offlineRows) rows = window.offlineRows;
  else {
    const response = await fetch("data/reports.csv");
    if (!response.ok) throw Error("CSV");
    rows = parseCSV(await response.text());
  }
  if (!rows.length) throw Error("CSV");
  years = [...new Set(rows.map((r) => r.year_group))].sort(
    (a, b) => groups.indexOf(a) - groups.indexOf(b) || a.localeCompare(b, "ru"),
  );
  for (const year of years) $("year").add(new Option(year, year));
  const people = [...new Set(rows.flatMap(names))].sort((a, b) => a.localeCompare(b, "ru"));
  for (const name of people) $("author").add(new Option(name, name));
  for (const field of ["query", "author", "volume", "year", "subset", "sort"])
    $(field).oninput = render;
  $("reset").onclick = () => {
    for (const field of ["query", "year", "author", "volume", "subset"]) $(field).value = "";
    $("sort").selectedIndex = 0;
    render();
  };
  $("download").onclick = download;
  for (const [id, d] of [
    ["prev", -1],
    ["next", 1],
  ])
    $(id).onclick = () => {
      page += d;
      showPage();
      $("found").scrollIntoView({ block: "start" });
      $("list").firstChild.focus({ preventScroll: true });
    };
  window.onhashchange = () => {
    render();
    window.scrollTo(0, 0);
  };
  await pageReader.init();
  $("volume").disabled = !pageReader.snapshot();
  $("sort").querySelector('[value="pages"]').disabled = !pageReader.snapshot();
  ready = true;
  render();
  $("loading").hidden = true;
}
init().catch((err) => {
  console.error(err);
  $("loading").textContent =
    "Не удалось загрузить каталог. Запустите сайт через HTTP или откройте автономную версию.";
});
