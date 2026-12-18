"use strict";
const pageReader = (() => {
  const types = ["Без содержания", "Текст", "Таблица", "Изображение"];
  let index, published, results, current, selected, type = -1, pin, timer, local;
  const text = (id, value) => ($(id).textContent = value);
  const number = r => "№ " + r.code.split("№").pop().trim();
  const url = (r, n) => r.pdf_url + "#page=" + n;
  const all = r => index.docs[r.serial].pages;
  const status = ([, len, mask]) => {
    const label = len === 0 ? "Без текста" : "Есть текст";
    return mask & 1 ? label + " · Есть дополнительное чтение" : label;
  };
  const stages = {
    checked: p => p[2] & 1, draft: p => p[1] > 0, empty: p => p[1] === 0,
    miss: p => p[1] === 0 && [1,2].includes(p[0]), noise: p => p[2] & 2,
    conflict: p => p[2] & 4
  };
  function card(r, values) {
    const link = $("toPages"), doc = index?.docs[r.serial];
    const relevant = [135,145].includes(r.serial);
    if ($("toBurial95")) $("toBurial95").hidden = !relevant;
    if (relevant) values.push(["Сопоставление DAR", "По содержанию альбом № 147 относится к отчёту № 135. Каталожные ссылки сохранены."]);
    link.hidden = !doc;
    if (!doc) return;
    const dup = rows.find(v => v.serial === doc.duplicate);
    if (dup) values.push(["Дубль PDF", "Получен тот же файл, что у дела " + number(dup)]);
    else values.push(["Страниц в PDF", String(doc.count)], ["Состав", brief(doc.pages)]);
    link.textContent = dup ? "Страницы дела " + number(dup) : "Страницы дела";
    link.href = "#pages/" + (doc.duplicate || r.serial);
    link.onclick = () => $("detail").close();
  }
  function brief(pages) {
    const counts = [0,0,0,0];
    for (const [k] of pages) counts[k]++;
    return [1,2,3,0].filter(k => counts[k]).map(k => types[k] + " · " + fmt(counts[k])).join("   /   ");
  }
  function reset() {
    clearTimeout(timer);
    for (const key of ["pageQuery","pageYear","stage"]) $(key).value = "";
    type = -1;
    pin = null;
  }
  function show() {
    if (!index) return;
    reset();
    const [, serial, page] = location.hash.split("/");
    const doc = index.docs[Number(serial)];
    if (doc) pin = doc.duplicate || Number(serial);
    draw(pin, Number(page));
  }
  function draw(target, n) {
    const query = norm($("pageQuery").value), year = $("pageYear").value;
    const code = query.match(/^(?:№\s*)?(\d{1,3}[а-я]?)$/);
    const check = stages[$("stage").value];
    results = [];
    let total = 0;
    const counts = [0,0,0,0];
    for (const r of rows) {
      if ((pin && r.serial !== pin) || (year && r.year_group !== year)) continue;
      if (code && norm(r.code.split("№").pop()) !== code[1]) continue;
      const meta = norm([r.title,r.author,r.code,r.year,r.expedition,r.document].join(" "));
      const found = code || !query || query.split(" ").every(w => meta.includes(w));
      if (!found && !local) continue;
      const hits = [];
      all(r).forEach((p,i) => {
        if (check && !check(p)) return;
        if (!found && !local[r.serial][i].search.includes(query)) return;
        counts[p[0]]++;
        if (type === -1 || type === p[0]) hits.push(i+1);
      });
      if (hits.length) results.push({r,hits});
      total += hits.length;
    }
    const list = $("pageList");
    list.replaceChildren();
    for (const hit of results) {
      const {r,hits} = hit;
      const b = el("button","");
      b.append(el("strong",number(r) + " · " + (r.year || "Б. г.")),
        el("span",r.title),el("small",(r.author || "Автор не указан") + " · " + hits.length + " стр."));
      b.onclick = () => choose(hit);
      hit.button = b;
      list.append(b);
    }
    for (const b of $("typeSummary").children) {
      const k = Number(b.dataset.kind);
      b.setAttribute("aria-pressed", String(k === type));
      b.lastChild.textContent = fmt(k < 0 ? sum(counts) : counts[k]);
    }
    $("unpin").hidden = !pin;
    $("spread").hidden = $("exportPages").disabled = !total;
    text("pageCount", (pin ? "Дело " + number(rows.find(r => r.serial === pin)) + " · " : "") +
      (total ? "Дел — " + fmt(results.length) + " · Страниц — " + fmt(total) : "Совпадений нет. Измените фильтры."));
    list.scrollTop = 0;
    if (!total) {
      current = null;
      text("bodyText","");
      text("sheetNote","");
      return;
    }
    const item = results.find(h => h.r.serial === target) || results[0];
    choose(item,n);
    list.scrollTop = item.button.offsetTop - list.firstChild.offsetTop;
  }
  function choose(hit, n) {
    current?.button.removeAttribute("aria-current");
    current = hit;
    const {r,hits} = hit;
    hit.button.setAttribute("aria-current","true");
    text("openRecord", number(r) + " · Карточка дела");
    text("sheetYear",r.year || "Без года");
    text("sheetTitle",r.title);
    text("sheetAuthor",[r.author,r.expedition].filter(Boolean).join(" · "));
    text("sheetBrief","В PDF " + all(r).length + " стр.   /   " + brief(all(r)));
    $("pdfPage").replaceChildren(...hits.map(j => new Option("Стр. " + j, j)));
    $("pageGrid").replaceChildren(...hits.map((j,i) => {
      const k = all(r)[j-1][0], b = el("button",j);
      b.title = "Стр. " + j + " · " + types[k];
      b.setAttribute("aria-label",b.title);
      b.dataset.kind = k;
      b.onclick = () => select(i);
      return b;
    }));
    select(Math.max(0,hits.indexOf(n)));
  }
  function select(i, version = "final") {
    const {r,hits} = current, j = hits[i], p = all(r)[j-1];
    selected = i;
    $("pdfPage").selectedIndex = i;
    $("backPage").disabled = !i;
    $("forwardPage").disabled = i === hits.length - 1;
    $("biblioPage").href = "bibliography/index.html#reports/dar/" + r.serial;
    $("scan").href = url(r,j);
    $("sheetLink").href = "#pages/" + r.serial + "/" + j;
    $("caseCheck").hidden = ![135,145].includes(r.serial);
    text("sheetType", "Страница " + j + " · " + types[p[0]]);
    text("sheetStatus", [status(p),p[1] >= 0 && fmt(p[1]) + " знаков OCR",
      (p[2]&2) && "Возможный шум в черновике",(p[2]&4) && "Расхождение типов"].filter(Boolean).join(" · "));
    const grid = $("pageGrid"), active = grid.children[i];
    grid.querySelector("[aria-current]")?.removeAttribute("aria-current");
    active.setAttribute("aria-current","page");
    if (active.offsetTop < grid.scrollTop || active.offsetTop + active.offsetHeight > grid.scrollTop + grid.clientHeight)
      grid.scrollTop = active.offsetTop;
    $("transcript").hidden = !local;
    if (local) {
      const entry = local[r.serial][j-1];
      const {ai,final,note} = entry;
      $("asChecked").disabled = ai == null;
      $("asFinal").disabled = final == null;
      if (version === "final" && final == null) version = ai != null ? "ai" : "draft";
      $("asFinal").classList.toggle("ink",version === "final");
      $("asChecked").classList.toggle("ink",version === "ai");
      $("asDraft").classList.toggle("ink",version === "draft");
      text("bodyText", entry[version] || "В этом чтении текста нет. Проверьте скан.");
      $("bodyText").scrollTop = 0;
      text("sheetNote",note);
    }
  }
  function refresh() {
    const count = Object.values(index.docs).reduce((s,d) => s+d.count,0);
    const stamp = new Date(index.snapshot).toLocaleString("ru-RU",{dateStyle:"long",timeStyle:"short",timeZone:"Europe/Moscow"});
    text("pageStamp",(local ? "Локальная опись" : "Снимок текста") + " · " + stamp + " МСК · " + fmt(count) + " страниц PDF");
    text("searchLabel",local ? "Поиск по описанию и тексту" : "Поиск по описанию");
    $("disconnect").hidden = !local;
  }
  async function connect() {
    const file = $("localFile").files[0];
    if (!file) return;
    try {
      // Read the JSON envelope only. Never execute the selected file as JavaScript.
      const raw = (await file.text()).trim();
      if (!raw.startsWith("const DAR=")) throw Error();
      const [snapshot,,reports,pp] = JSON.parse(raw.slice(10).replace(/;$/,""));
      if (!Array.isArray(reports) || reports.length !== rows.length || !Array.isArray(pp)) throw Error();
      const docs = {}, store = {};
      for (const r of reports) {
        const d = published.docs[r.serial];
        if (!d || docs[r.serial] || rows.find(x => x.serial === r.serial)?.document !== r.document) throw Error();
        docs[r.serial] = {...d, pages:[]};
        store[r.serial] = [];
      }
      // DAR v3 stores final text inline or as a reference to an earlier reading.
      const hasFinal = pp.every(page => page.length > 25);
      if (!hasFinal && pp.some(page => page.length > 25)) throw Error();
      for (const page of pp) {
        const [id,j,kind,,note,,flags,,draft,ai,key] = page;
        const d = docs[id];
        if (!d || j !== d.pages.length+1 || j > d.count || (types.indexOf(kind) < 0 && kind != null)
            || typeof flags !== "string" || (draft != null && typeof draft !== "string")
            || (ai != null && typeof ai !== "string")) throw Error();
        const ref = page[25];
        const final = [8,9].includes(ref) ? page[ref] : ref;
        if (hasFinal && typeof final !== "string") throw Error();
        const body = hasFinal ? final : (ai ?? draft ?? "");
        const visual = hasFinal && page[26]?.startsWith("Codex · чтение по скану");
        const length = Array.from(body).length;
        d.pages.push([kind ? types.indexOf(kind) : 0,length,
          Number(ai != null || !!visual) + 2*flags.includes("шум") + 4*flags.includes("расхождение типов")]);
        const info = visual ? [page[26],note].filter(Boolean).join(" · ") : note;
        store[id].push({draft,ai,final,note:info,search:norm([final,draft,ai,key,note].join(" "))});
      }
      if (rows.some(r => docs[r.serial]?.pages.length !== published.docs[r.serial].count) ||
          !Number.isFinite(Date.parse(snapshot))) throw Error();
      local = store;
      index = {snapshot,docs};
      text("localStatus",hasFinal
        ? "Открыт итоговый текст. Поиск учитывает и ранние чтения."
        : "В этом выпуске нет итоговой версии. Показаны доступные ранние чтения.");
      refresh();
      draw(current?.r.serial,current?.hits[selected]);
    } catch {
      text("localStatus","Не удалось прочитать файл. " + (local
        ? "По-прежнему открыт предыдущий локальный выпуск."
        : "Выберите совместимый файл data.js из локального выпуска DAR."));
    }
    $("localFile").value = "";
  }
  function exportRows() {
    const csv = [["Шифр","Год","Страница PDF","Тип","Статус","Знаков OCR","Скан"]];
    for (const {r,hits} of results) for (const j of hits) {
      const p = all(r)[j-1];
      csv.push([r.code,r.year,j,types[p[0]],status(p),p[1]<0 ? "" : p[1],url(r,j)]);
    }
    const body = csv.map(row => row.map(v => '"'+String(v??"").replaceAll('"','""')+'"').join(",")).join("\r\n");
    const a = el("a","");
    a.download = "dar-pages.csv";
    a.href = URL.createObjectURL(new Blob(["\uFEFF",body],{type:"text/csv;charset=utf-8"}));
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href),1000);
  }
  async function init() {
    try {
      index = published = window.offlineIndex || await (await fetch("data/page-index.json")).json();
      if (rows.some(r => !index.docs[r.serial])) throw Error();
    } catch {
      index = null;
      $("reader").replaceChildren(el("p","Указатель страниц недоступен. Обновите страницу или откройте каталог."));
      return;
    }
    for (const k of [-1,1,2,3,0]) {
      const b = el("button","");
      b.dataset.kind = k;
      b.append(el("span",types[k] || "Все страницы"), el("b",""));
      b.onclick = () => { type = k; draw(); };
      $("typeSummary").append(b);
    }
    for (const y of years) $("pageYear").add(new Option(y,y));
    $("openRecord").onclick = () => details(current.r);
    $("pageQuery").oninput = () => {clearTimeout(timer); timer = setTimeout(draw,180);};
    $("stage").onchange = $("pageYear").onchange = () => draw();
    $("unpin").onclick = () => { pin = null; history.replaceState(null,"","#pages"); draw(); };
    $("clearPages").onclick = () => { reset(); history.replaceState(null,"","#pages"); draw(); };
    $("pdfPage").onchange = () => select($("pdfPage").selectedIndex);
    $("backPage").onclick = () => select(selected-1);
    $("forwardPage").onclick = () => select(selected+1);
    $("asFinal").onclick = () => select(selected);
    $("asDraft").onclick = () => select(selected,"draft");
    $("asChecked").onclick = () => select(selected,"ai");
    $("localFile").onchange = connect;
    $("disconnect").onclick = () => {
      index = published; local = null;
      clearTimeout(timer);
      $("pageQuery").value = "";
      text("bodyText",""); text("sheetNote",""); text("localStatus","");
      refresh(); draw(current?.r.serial,current?.hits[selected]);
    };
    $("exportPages").onclick = exportRows;
    refresh();
  }
  return {
    init, card, show,
    duplicateOf: serial => index?.docs[serial]?.duplicate,
    pdf: serial => {
      const doc = index?.docs[serial];
      return doc?.duplicate ? index.docs[doc.duplicate] : doc;
    },
    snapshot: () => index?.snapshot,
    isLocal: () => Boolean(local)
  };
})();
