"use strict";

const $ = (id) => document.getElementById(id);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const fmt = (n) => n.toLocaleString("ru-RU");
const fold = (s) =>
  String(s)
    .toLowerCase()
    .replaceAll("ё", "е")
    .replace(/[\s.№,()\-–—]+/g, " ")
    .trim();
const unique = (items) => [...new Set(items)];
const tally = (items) => {
  const counts = new Map();
  for (const x of items) counts.set(x, (counts.get(x) || 0) + 1);
  return [...counts].sort(
    (a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0]), "ru"),
  );
};
const isPeople = document.body.dataset.view === "people";
const query = new URLSearchParams(location.search);
const kinds = ["Руководство", "Сообщение сведений", "Передача находок"];
const pageSize = 25;
const byName = (a, b) => a.localeCompare(b, "ru");
const pageLink = (serial, page, label) =>
  `<a href="../#pages/${serial}/${page}">${esc(label ?? "С. " + page)}</a>`;
const reportLink = (serial, label) =>
  `<a href="../#pages/${serial}">${esc(label)}</a>`;
const profileLink = (id, name) =>
  id
    ? `<a href="../people/?person=${encodeURIComponent(id)}">${esc(name)}</a>`
    : esc(name);
const linkToPair = (e) => "../relations/?pair=" + encodeURIComponent(e.key);
const stats = (values) =>
  values
    .map(([n, s]) => `<div><b>${fmt(n)}</b><small>${s}</small></div>`)
    .join("");
const chips = (values) =>
  tally(values)
    .map(
      ([v, n]) =>
        `<span class="chip">${esc(v)}${n > 1 ? " · " + fmt(n) : ""}</span>`,
    )
    .join("");
const fields = (name, id, choices, any) =>
  `<label>${name}<select id="${id}"><option value="">${any}</option>${choices.map((v) => `<option>${esc(v)}</option>`).join("")}</select></label>`;
async function read(name) {
  const response = await fetch("../explore/" + name + ".json");
  if (!response.ok) throw Error(name);
  return response.json();
}

async function start() {
  const [reports, { profiles, mentions }, edges] = await Promise.all(
    ["reports", "people", "relations"].map(read),
  );
  const report = Number(query.get("report"));
  const profile = query.get("person");
  const scopeId = reports[report] ? report : 0;
  const nameOf = (e, side) => e[side + "_name"];
  const adjacency = new Map();
  const push = (table, key, item) => {
    if (!table.has(key)) table.set(key, []);
    table.get(key).push(item);
  };
  const grouped = new Map();
  const aliases = new Map();
  const unresolved = [];
  for (const [id, raw, s, p, level, roles] of mentions) {
    const m = { id, raw, s, p, level, roles };
    if (id) {
      push(grouped, id, m);
      push(aliases, id, raw);
    } else unresolved.push(m);
  }
  for (const e of edges) {
    e.key = [kinds.indexOf(e.kind), e.source_key, e.target_key].join("~");
    for (const side of ["source", "target"])
      push(adjacency, e[side + "_key"], e);
    e.search = fold(
      [
        e.source_name,
        e.target_name,
        ...(aliases.get(e.source_id) || []),
        ...(aliases.get(e.target_id) || []),
      ].join(" "),
    );
  }
  const activePerson = !isPeople && profiles[profile] ? profile : null;
  const defaultPair = edges.find((e) => e.key === query.get("pair"));
  const reportName = (s) => reports[s].code.replace(/\s+/g, " ");
  const reportBar = (s, p) =>
    `<div class="inline">${reportLink(s, reportName(s))}<a href="../map/?report=${s}">Карта</a><a href="../${isPeople ? "relations" : "people"}/?report=${s}">${isPeople ? "Связи" : "Персоналии"}</a>${p ? `<a href="${esc(reports[s].pdf_url)}#page=${p}" rel="noopener" target="_blank">Скан ↗</a>` : ""}</div>`;
  if (scopeId || activePerson) {
    $("scope").hidden = false;
    $("scope").innerHTML = scopeId
      ? `<strong>${esc(reportName(scopeId))}</strong>` + reportBar(scopeId)
      : `<strong>${profileLink(activePerson, profiles[activePerson])}</strong>`;
    $("scope").innerHTML += '<a href="./">Снять ограничение ×</a>';
  }
  const personTotals = [
    [grouped.size, "Профилей"],
    [mentions.length, "Упоминаний"],
    [unresolved.length, "Без профиля"],
  ];
  const evidence = edges.flatMap((e) => e.events);
  const edgeTotals = [
    [edges.length, "Пар по виду связи"],
    [evidence.length, "Свидетельств"],
    [unique(evidence.map((x) => x[0])).length, "Дел"],
  ];
  $("totals").innerHTML = stats(isPeople ? personTotals : edgeTotals);
  $("introText").textContent = isPeople
    ? "Ищите по фамилии и вариантам написания. В карточке показаны роли, связи и страницы, на которых встречается имя."
    : "Стрелка ведёт от руководителя к участнику работ, от источника сведений или находки к получателю. Выберите пару для проверки по скану.";
  $("guide").textContent = isPeople
    ? "Профили объединяют варианты имени с разной степенью уверенности. Совпадения по инициалам и вероятные привязки требуют проверки. Однофамильцы могут иметь одинаковые подписи. В группе «Без профиля» каждое упоминание показано отдельно. Роль относится к конкретному упоминанию. Числа отражают объём данных, а не точность распознавания."
    : "Одна пара учитывается отдельно для каждого вида связи. «Состав и роли» означает участие в названной группе под общим руководством. Из списка участников нельзя заключить, что люди общались лично. «Именное свидетельство» обозначает прямое указание в документе. Одно свидетельство может описывать несколько пар. Гипотезы об авторе, косвенные пересказы и случаи без второго имени исключены. Это частичная выборка. Для проверки используйте страницу PDF.";
  const years = unique(
    Object.values(reports).map((r) => r.year || "Без года"),
  ).sort(byName);
  const roles = unique(mentions.flatMap((m) => m[5])).sort(byName);
  const levels = unique(mentions.map((m) => m[4]))
    .filter((x) => x !== "открыто")
    .sort(byName);
  const tabs = isPeople ? ["Профили", "Без профиля"] : ["Все связи", ...kinds];
  let mode = 0,
    offset = 0,
    results = [];
  const initialTab =
    scopeId && isPeople && !mentions.some((m) => m[0] && m[2] === scopeId)
      ? 1
      : 0;
  const countTab = (i) =>
    isPeople
      ? i === 0
        ? grouped.size
        : unresolved.length
      : edges.filter((e) => !i || e.kind === kinds[i - 1]).length;
  $("filters").innerHTML =
    `<div class="tabs">${tabs.map((t, i) => `<button data-tab="${i}">${t}${scopeId || activePerson ? "" : " · " + fmt(countTab(i))}</button>`).join("")}</div>
 <div class="controls"><label class="search">Поиск<input id="search" type="search" placeholder="Фамилия или № дела"></label>` +
    (isPeople
      ? fields("Роль", "role", roles, "Все роли") +
        fields("Привязка имени", "level", levels, "Все уровни")
      : fields(
          "Основание",
          "basis",
          ["Состав и роли", "Именное свидетельство"],
          "Оба основания",
        ) +
        fields(
          "Участники",
          "linked",
          ["Оба с профилями", "Есть имя без профиля"],
          "Все пары",
        )) +
    fields("Год отчёта", "year", years, "Все годы") +
    '<button id="reset">Сбросить</button></div>';
  $("filters").hidden = false;
  if (scopeId) $("year").disabled = true;
  function network(key, omit) {
    const all = (adjacency.get(key) || []).filter((e) => e.key !== omit);
    if (!all.length) return "";
    const branches = all
      .map((e) => {
        const from = e.source_key === key;
        return `<div class="branch"><span class="arrow">${from ? "→" : "←"}</span><a href="${linkToPair(e)}">${esc(nameOf(e, from ? "target" : "source"))}</a><small>${esc(e.kind)} · ${from ? "от этого участника" : "к этому участнику"}</small></div>`;
      })
      .join("");
    const more = profiles[key]
      ? `<a href="../relations/?person=${encodeURIComponent(key)}">Все связи профиля</a>`
      : "";
    return `<details class="network" ${omit ? "" : "open"}><summary>${omit ? "Другие связи" : "Связи в корпусе"} · ${all.length}</summary>${more}${branches}</details>`;
  }
  function personCard(x) {
    const { id, name, items } = x;
    const byReport = new Map();
    for (const m of items) push(byReport, m.s, m);
    const forms = unique(items.map((m) => m.raw));
    let html = `<p class="kicker">${id ? "Профиль · " + esc(id) : "Личность не установлена"}</p><h2>${esc(name)}</h2>
   <div class="caption">Упоминаний в выборке · ${fmt(items.length)}　Дел · ${byReport.size}</div>`;
    if (id)
      html += `<div class="inline">${profileLink(id, "Ссылка на профиль")}${adjacency.has(id) ? `<a href="../relations/?person=${encodeURIComponent(id)}">Связи профиля · ${adjacency.get(id).length}</a>` : ""}</div>`;
    html += "<h3>Привязка имени</h3>" + chips(items.map((m) => m.level));
    const roles = items.flatMap((m) => m.roles);
    if (roles.length) html += "<h3>Роли и контексты</h3>" + chips(roles);
    if (forms.length > 1 || forms[0] !== name)
      html += `<details class="network"><summary>Написания в OCR · ${forms.length}</summary>${chips(items.map((m) => m.raw))}</details>`;
    if (id) html += network(id);
    html += "<h3>Упоминания по делам</h3>";
    for (const [s, ms] of byReport) {
      html += `<section class="event">${reportBar(s)}<p>${esc(reports[s].title)}</p><details ${byReport.size < 4 ? "open" : ""}><summary>Упоминаний · ${ms.length}</summary>`;
      html +=
        ms
          .map(
            (m) =>
              `<div class="page">${pageLink(s, m.p)}<div>${esc(m.raw)}<small>${esc([m.level, ...m.roles].join(" · "))}</small></div></div>`,
          )
          .join("") + "</details></section>";
    }
    return html;
  }
  function relationCard(x) {
    const e = x.edge;
    const endpoint = (side) => {
      const id = e[side + "_id"];
      return (
        `<span class="node">${profileLink(id, nameOf(e, side))}</span>` +
        (id ? "" : "<small>Без установленного профиля</small>")
      );
    };
    let html = `<p class="kicker">${esc(e.kind)}</p><div class="pair">${endpoint("source")}
    <div class="direction"><b>↓</b>${["Руководитель → участник работ", "Источник → получатель сведений", "Передавший находку → принявший"][kinds.indexOf(e.kind)]}</div>
    ${endpoint("target")}</div><div class="inline"><a href="${linkToPair(e)}">Ссылка на пару</a></div>
    <h3>Свидетельства · ${x.events.length} из ${e.events.length}</h3>`;
    for (const [s, p, b] of x.events) {
      html += `<section class="event">${reportBar(s, p)}<p>${esc(reports[s].title)}</p>${pageLink(s, p, "Страница " + p)} · ${esc(b)}<p class="caption">${b === "Состав и роли" ? "Основание — состав группы и роли её участников." : "В документе есть прямое указание на связь."}</p></section>`;
    }
    for (const side of ["source", "target"]) {
      const graph = network(e[side + "_key"], e.key);
      if (graph) html += `<h3>${esc(nameOf(e, side))}</h3>` + graph;
    }
    return html;
  }

  function select(i, scroll = false) {
    const result = results[i];
    $("card").innerHTML =
      '<button class="back">К списку ↑</button>' +
      (isPeople ? personCard(result) : relationCard(result));
    $("card").scrollTop = 0;
    $("card").querySelector(".back").onclick = () =>
      $("list").scrollIntoView({ block: "start" });
    for (const b of $("list").children)
      b.setAttribute("aria-pressed", String(Number(b.dataset.row) === i));
    if (scroll && innerWidth <= 730) {
      $("card").focus({ preventScroll: true });
      $("card").scrollIntoView({ block: "start" });
    }
  }
  function draw(start = 0) {
    const list = $("list");
    offset = Math.floor(start / pageSize) * pageSize;
    list.innerHTML = results
      .slice(offset, offset + pageSize)
      .map((x, i) => {
        let body;
        if (isPeople) {
          const r = x.items[0];
          const subtitle = x.id
            ? `Упоминаний · ${fmt(x.items.length)}　Дел · ${unique(x.items.map((m) => m.s)).length}`
            : `${esc(reportName(r.s))} · с. ${r.p}`;
          body = `<span class="name">${esc(x.name)}</span><small>${subtitle}</small>`;
        } else {
          const e = x.edge;
          body = `<span class="kind">${esc(e.kind)}</span><span class="name">${esc(e.source_name)} → ${esc(e.target_name)}</span>
       <small>${esc(reportName(x.events[0][0]))} · Свидетельств ${x.events.length}</small>`;
        }
        return `<button data-row="${offset + i}">${body}</button>`;
      })
      .join("");
    for (const b of list.children)
      b.onclick = () => select(Number(b.dataset.row), true);
    $("pager").innerHTML =
      `<button id="prev" ${offset ? "" : "disabled"}>← Назад</button><span>${offset / pageSize + 1} / ${Math.ceil(results.length / pageSize)}</span><button id="next" ${offset + pageSize < results.length ? "" : "disabled"}>Далее →</button>`;
    $("prev").onclick = () => draw(offset - pageSize);
    $("next").onclick = () => draw(offset + pageSize);
    select(start);
    list.scrollTop =
      list.children[start - offset].offsetTop -
      list.firstElementChild.offsetTop;
  }
  function filter(initial = false) {
    const words = fold($("search").value);
    const code = words.match(/^(\d{1,3}[а-я]?)$/);
    const year = $("year").value;
    const matches = (s) =>
      (!scopeId || s === scopeId) &&
      (!year || (reports[s].year || "Без года") === year) &&
      (!code || fold(reports[s].code.split("№").pop()) === code[1]);
    const found = (text) =>
      code || !words || words.split(" ").every((w) => text.includes(w));
    for (const b of $("filters").querySelectorAll("[data-tab]"))
      b.setAttribute("aria-pressed", String(Number(b.dataset.tab) === mode));
    results = [];
    if (isPeople) {
      const role = $("role").value;
      $("level").disabled = mode === 1;
      const level = mode ? "" : $("level").value;
      const include = (m) =>
        matches(m.s) &&
        (!level || level === m.level) &&
        (!role || m.roles.includes(role));
      if (!mode) {
        for (const [id, ms] of grouped) {
          const name = profiles[id],
            items = ms.filter(include);
          if (items.length && found(fold([name, ...aliases.get(id)].join(" "))))
            results.push({ id, name, items });
        }
      } else {
        for (const m of unresolved)
          if (include(m) && found(fold(m.raw)))
            results.push({ name: m.raw, items: [m] });
      }
      results.sort(
        (a, b) => b.items.length - a.items.length || byName(a.name, b.name),
      );
    } else {
      const basis = $("basis").value;
      const include = $("linked").selectedIndex;
      for (const edge of edges) {
        if (mode && edge.kind !== kinds[mode - 1]) continue;
        if (
          activePerson &&
          edge.source_id !== activePerson &&
          edge.target_id !== activePerson
        )
          continue;
        if (!found(edge.search)) continue;
        if (include && include !== (edge.source_id && edge.target_id ? 1 : 2))
          continue;
        const events = edge.events.filter(
          ([s, p, b]) => matches(s) && (!basis || basis === b),
        );
        if (events.length) results.push({ edge, events });
      }
      results.sort(
        (a, b) =>
          b.events.length - a.events.length ||
          byName(a.edge.source_name, b.edge.source_name),
      );
    }
    $("split").hidden = !results.length;
    $("status").textContent = results.length
      ? isPeople
        ? (mode ? "Без профиля" : "Профилей") +
          " · " +
          fmt(results.length) +
          "　Упоминаний · " +
          fmt(results.reduce((n, x) => n + x.items.length, 0))
        : "Пар · " +
          fmt(results.length) +
          "　Свидетельств · " +
          fmt(results.reduce((n, x) => n + x.events.length, 0))
      : "Совпадений нет. Измените фильтры или откройте все дела.";
    if (!results.length) return;
    const selected = initial
      ? results.findIndex((x) =>
          isPeople ? profile && x.id === profile : x.edge === defaultPair,
        )
      : -1;
    draw(Math.max(0, selected));
  }
  for (const b of $("filters").querySelectorAll("[data-tab]"))
    b.onclick = () => {
      mode = Number(b.dataset.tab);
      filter();
    };
  let timer;
  $("search").oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(() => filter(), 140);
  };
  for (const select of $("filters").querySelectorAll("select"))
    select.onchange = () => filter();
  $("reset").onclick = () => {
    $("search").value = "";
    for (const select of $("filters").querySelectorAll("select"))
      select.selectedIndex = 0;
    mode = initialTab;
    filter();
  };
  mode = initialTab;
  filter(true);
}
start().catch((e) => {
  $("status").textContent =
    "Не удалось загрузить указатель. Обновите страницу или откройте каталог.";
  console.error(e);
});
