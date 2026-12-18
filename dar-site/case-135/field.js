(() => {
  "use strict";
  const {pdf, rows, args, items} = atlas135;
  const local = document.documentElement.dataset.local === "yes";
  const $ = id => document.getElementById(id);
  const split = s => s ? s.split(",") : [];
  const byId = new Map(rows.map(r => [r.id, r]));
  const itemIndex = new Map(items.map(i => [i[0], i]));
  const labels = {
    "особый": "Особый или неясный в сводке", "сожжение": "Трупосожжение",
    "положение": "Трупоположение", "по положению": "Описано положение тела",
    "предположение": "Обряд предположен", "сходство": "Сходство с кремацией",
    "конское": "Конское в сводке", "не определён": "Нет ясного определения"
  };
  const idFor = id => "b" + id.replace("-а", "a");
  const link = id => '<a href="#' + idFor(id) + '">№ ' + id + '</a>';
  const links = v => split(v).map(link).join(" · ");
  const pages = s => split(String(s)).map(n => '<a class="source" href="' +
    (local ? "../index.html#p=" : pdf + "#page=") + n +
    '" target="_blank" rel="noopener" title="Открыть страницу ' + n + ' в новой вкладке">с. ' + n + ' ↗</a>').join(" ");
  const cell = s => "<td>" + (s || "—") + "</td>";
  const tr = cells => "<tr>" + cells.map(cell).join("") + "</tr>";
  const options = (id, values, names = {}) => {
    for (const v of new Set(values)) $(id).add(new Option(names[v] || v, v));
  };
  const fold = s => s.toLowerCase().replaceAll("ё", "е").replace(/[-–\s№]/g, "");
  const quote = (title, text, refs) => '<div class="part"><b>' + title + '</b><p>' + text +
    '</p>' + (refs ? pages(refs) : '') + '</div>';
  for (const el of document.querySelectorAll("[data-pages]")) el.innerHTML = pages(el.dataset.pages);
  options("rite", rows.map(r => r.rite), labels);
  options("tag", items.map(i => i[4]).sort());
  options("match", items.map(i => i[3]));
  const family = new Set(["76","77","77-а","79","82"]);
  let active = "95";

  function show(r) {
    const checked = split(r.items).map(k => itemIndex.get(k));
    const cross = checked.map(([k,n,b,m,t,term]) => tr([k,term === "—" ? t : term,b ? link(b) : "",m,pages(n)])).join("");
    const related = args.filter(a => split(a.cases).includes(r.id));
    const other = r.related ? '<p>Сопоставить с ' + links(r.related) + '</p>' : '';
    const outside = related.map(a => '<a href="#argument-' + a.key + '">' + a.title + '</a>').join(" · ");
    const heading = '<div class="recHead"><h3>Погребение № ' + r.id + '</h3><span>' + labels[r.rite] + '</span></div>';
    const geo = '<dl>' + [["Яма или пятно · см",r.plan],["Глубина · см",r.depth],["Положение головы",r.head || "Не указано здесь"]]
      .map(([k,v]) => '<div><dt>' + k + '</dt><dd>' + v + '</dd></div>').join("") + '</dl>';
    let detail = quote("01 · Что зафиксировано",r.finds,r.pages) +
      quote("02 · Трактовка в отчёте",r.reading,Array.from(new Set(split(r.pages).concat(split(r.synthesis)))).join(",")) +
      quote("03 · Хронология",r.dating || "Отдельной даты для этого номера в разобранных фрагментах нет.",r.dating ? (r.synthesis || r.pages) : "") +
      quote("04 · Что остаётся открытым · DAR",r.limit,"");
    const refs = cross ? '<details open><summary>Сверка с описью · выбранные строки</summary><div class="scroll"><table><thead><tr><th>Опись</th><th>Ключевое слово</th><th>Под №</th><th>Основание</th><th>PDF</th></tr></thead><tbody>' + cross +
      '</tbody></table></div><small>Показаны опорные записи, включая спорные сопоставления. Номера в графе «Под №» следуют описи. Прочерк означает отсутствие надёжной привязки.</small></details>' :
      '<p class="limit">В описи не найдена явная ссылка на этот номер.</p>';
    const extra = r.id === "95" ? '<p class="limit"><a href="burial-95.html"><b>План погребения № 95 и все 26 строк описи ↗</b></a><br>Описание в деле № 135, чертёж и фотография в альбоме № 147</p>' : '';
    $("record").innerHTML = '<div class="panel dossier">' + heading + extra + geo + '<div class="parts">' + detail +
      '</div>' + (extra ? refs.replace("details open", "details").replace("выбранные строки","26 строк") : refs) + other + '<div class="links">' + outside + '</div></div>';
  }

  function draw() {
    const q = fold($("search").value);
    const kind = $("rite").value;
    const topic = $("topic").value;
    const selected = rows.filter(r => (!kind || kind === r.rite) &&
      (!topic || (topic === "family" ? family.has(r.id) : !!r[topic])) &&
      (!q || (/^\d+а?$/.test(q) ? fold(r.id).startsWith(q) :
        fold([r.finds,r.reading,r.limit,r.dating,r.plan,labels[r.rite]].join(" ")).includes(q))));
    $("count").textContent = "Показано " + selected.length + " из " + rows.length;
    if (selected.length && !selected.some(r => r.id === active)) active = selected[0].id;
    $("numbers").innerHTML = selected.map(r => '<a href="#' + idFor(r.id) + '"' +
      (active === r.id ? ' aria-current="true"' : '') + '>' + r.id + '</a>').join("");
    $("matrixBody").innerHTML = selected.map(r => tr([link(r.id),r.plan,r.depth,r.head,
      labels[r.rite],r.dating,pages(r.pages)])).join("");
    if (selected.length) show(byId.get(active));
    else $("record").textContent = "Совпадений нет. Измените запрос или сбросьте фильтры.";
    return selected;
  }

  $("threads").innerHTML = args.map(a =>
    '<details id="argument-' + a.key + '"><summary>' + a.title + '</summary>' +
    '<div class="steps">' + quote("Свидетельства",a.basis,"") + quote("Вывод отчёта",a.conclusion,"") +
    quote("Граница вывода · DAR",a.boundary,"") + '</div><p>' + links(a.cases) + '</p>' +
    '<div>' + pages(a.pages) + '</div></details>').join("");
  function inventory() {
    const q = fold($("item").value);
    const data = items.filter(([k,n,b,m,t,term]) => (!$("tag").value || $("tag").value === t) &&
      (!$("match").value || $("match").value === m) && (!$("pit").value || $("pit").value === b) &&
      (fold(k).startsWith(q) || fold(term).includes(q)));
    $("rowsCount").textContent = "Строк в выборке " + data.length + " из " + items.length;
    $("inventory").innerHTML = data.map(([k,n,b,m,t,term]) => tr([k,term,t,b ? link(b) : "",m,pages(n)])).join("");
    $("inventory").closest(".scroll").scrollTop = 0;
  }
  const filters = ["search","rite","topic"];
  options("pit",rows.map(r => r.id));
  const invFilters = ["tag","match","item","pit"];
  const clear = ids => ids.forEach(id => { $(id).value = ""; });
  $("reset").onclick = () => {clear(filters); draw();};
  $("clearItems").onclick = () => {clear(invFilters); inventory();};
  filters.forEach(id => { $(id).oninput = draw; });
  invFilters.forEach(id => { $(id).oninput = inventory; });
  function route(hash) {
    const dest = hash.slice(1);
    const row = rows.find(r => idFor(r.id) === dest);
    if (row) {
      active = row.id;
      if (!draw().some(r => r.id === row.id)) {
        clear(filters);
        active = row.id;
        draw();
      }
      $("numbers").scrollIntoView({block:"start"});
    } else if (dest.startsWith("argument-") && $(dest)) {
      $(dest).open = true;
      $(dest).scrollIntoView({block:"start"});
    }
  }
  window.addEventListener("hashchange", () => route(location.hash));
  document.addEventListener("click", e => {
    const a = e.target.closest("a");
    if (a && a.getAttribute("href") === location.hash && /^#(b\d|argument-)/.test(location.hash)) {
      e.preventDefault();
      route(location.hash);
    }
  });
  draw();
  inventory();
  route(location.hash);
})();
