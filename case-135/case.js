"use strict";
(() => {
  const {pages, claims, scores, kinds, labels, local} = case135;
  const $ = id => document.getElementById(id);
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  function source(n) {
    const a = el("a", "С. " + n + " ↗");
    a.href = (local ? "../index.html#p=" : "../#pages/135/") + n;
    a.setAttribute("aria-label", "Открыть страницу PDF " + n);
    return a;
  }
  function table(id, head, rows) {
    const grid = el("table"), body = el("tbody"), top = el("thead");
    grid.setAttribute("aria-label", $(id).closest("details").querySelector("summary").textContent);
    [head, ...rows].forEach((row, i) => {
      const tr = el("tr");
      row.forEach((value, j) => {
        const cell = el(i && j ? "td" : "th");
        if (!i || !j) cell.scope = i ? "row" : "col";
        cell.append(typeof value === "number" ? value.toLocaleString("ru-RU") : value);
        tr.append(cell);
      });
      (i ? body : top).append(tr);
    });
    grid.append(top, body);
    $(id).replaceChildren(grid);
  }
  scores.forEach((r, i) => {
    const bar = el("div", null, "bar"), track = el("div", null, "track"), fill = el("i");
    fill.style.width = 100 * r.matched / r.reference + "%";
    track.append(fill);
    bar.append(el("span", labels[i]), track, el("b", r.matched + " из " + r.reference));
    $("chart").append(bar);
    $("version").add(new Option(labels[i], r.layer));
  });
  table("review", ["Версия", "Всего", "Одно имя", "Искажено", "Склеено", "Неясно", "Не имя"],
    scores.map((r,i) => [labels[i], r.candidates, r.P, r.D, r.M, r.U, r.X]));
  table("types", ["Тип", ...labels], kinds.map(k => [k.label, ...scores.map(r => k[r.layer])]));
  function pageTable() {
    const v = $("version").value;
    table("pages", ["PDF","Раздел","Знаков","Кандидатов","Из них имён","Строк описи","Утверждений"],
      pages.map(p => [source(p.page), p.section, p[v+"_chars"], p[v+"_hits"], p[v+"_person"],
        p.inventory_rows, p.claims]));
  }
  $("version").value = "visual";
  $("version").onchange = pageTable;
  pageTable();

  const cases = [
    ["№ 85", "b85 e85 h85 i85 s85 n85 s3"],
    ["№ 78", "b78 s78 c78"],
    ["№ 98", "b98 h98 t98 q98 i98 s98"],
    ["№ 72", "b72 e72 s72 s3"],
    ["№ 77-а", "b77 b77a s77 e77"],
    ["№ 88", "b88 s88"],
    ["№ 95", "b95 s95"],
    ["№ 105", "b105 i105 h105"],
    ["Обряды", "b80 s80 b93 s93 g1"],
    ["Выставка", "a7 a11 a8"]
  ];
  const byId = new Map(claims.map(r => [r.id, r]));
  const topic = t => /^\d/.test(t) ? "№ " + t : t;
  function choose(button, ids) {
    for (const b of $("choose").children) b.setAttribute("aria-pressed", String(b === button));
    $("chain").replaceChildren(...ids.split(" ").map(id => {
      const row = byId.get(id), d = el("div", null, "step");
      d.append(source(row.page), "  ·  " + topic(row.topic) + "  ·  " + row.mode, el("p", row.summary));
      return d;
    }));
  }
  cases.forEach(([label, ids], i) => {
    const button = el("button", label);
    button.onclick = () => choose(button, ids);
    button.setAttribute("aria-pressed", String(!i));
    $("choose").append(button);
    if (!i) choose(button, ids);
  });

  for (const key of ["topic","mode"]) {
    const values = [...new Set(claims.map(c => c[key]))].sort((a,b) => a.localeCompare(b,"ru",{numeric:true}));
    for (const value of values) $(key).add(new Option(key === "topic" ? topic(value) : value, value));
  }
  let offset = 0;
  const limit = 7;
  const norm = s => s.toLowerCase().replaceAll("ё","е").trim();
  function show() {
    const needle = norm($("search").value);
    const list = claims.filter(c => (!$("topic").value || $("topic").value === c.topic)
      && (!$("mode").value || $("mode").value === c.mode)
      && norm([c.summary, c.topic, c.mode, c.id].join(" ")).includes(needle));
    $("total").textContent = list.length ? "Записи " + (offset+1) + "–" +
      Math.min(offset+limit, list.length) + " из " + list.length : "Совпадений нет. Измените условия поиска.";
    $("entries").replaceChildren(...list.slice(offset,offset+limit).map(r => {
      const d = el("div", null, "entry");
      const heading = el("div", topic(r.topic));
      heading.append(el("small", r.mode));
      const body = el("p", r.summary);
      if (local) {
        const details = el("details");
        details.append(el("summary", "Контекст OCR"), el("p", r.context));
        const container = el("div");
        container.append(body, details);
        d.append(heading, container, source(r.page));
      } else d.append(heading, body, source(r.page));
      return d;
    }));
    $("prev").disabled = offset === 0;
    $("next").disabled = offset + limit >= list.length;
  }
  function reset() {offset = 0; show();}
  $("topic").onchange = $("mode").onchange = $("search").oninput = reset;
  $("reset").onclick = () => {
    for (const id of ["topic","mode","search"]) $(id).value = "";
    reset();
  };
  for (const [id, delta] of [["prev",-limit],["next",limit]]) {
    $(id).onclick = () => {offset += delta; show(); $("total").scrollIntoView({block:"start"});};
  }
  show();
})();
