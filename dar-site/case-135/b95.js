(() => {
  "use strict";
  const {sources, finds, claims} = case95;
  const $ = id => document.getElementById(id);
  const local = document.documentElement.dataset.local === "yes";
  const s = new Map(sources.map(p => [p.ref, p]));
  const zones = {vessel:"В головах",head:"Головной убор",left:"Левый висок",right:"Правый висок",
    neck:"Шея",chest:"Грудь и кисти",waist:"Пояс",knife:"Нож",belt:"Боковой ремень",
    rfoot:"Правая нога",lfoot:"Левая нога"};
  const order = ["Согласуется","Вероятно","Группа","Открыто"];
  const colors = value => "level" + order.indexOf(value);
  const label = r => r.item ? "№ " + r.item : "Горшок";
  const attr = r => '<a href="#find-' + r.key + '">' + label(r) + '</a>';
  const list = x => x ? x.split(",") : [];
  const esc = text => String(text).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll('"',"&quot;");
  function cite(ref) {
    const p = s.get(ref);
    const href = local && p.archive === 135 ? "../index.html#p=" + p.page : p.url;
    return '<a class="source" href="' + href + '" target="_blank" rel="noopener" title="' + esc(p.title) + '">№ ' +
      p.archive + ' · с. ' + p.page + ' ↗</a>';
  }
  const citations = refs => [...new Set(refs)].map(cite).join(" ");
  const field = (k,v) => '<div><dt>' + k + '</dt><dd>' + (v || "Нет сведений") + '</dd></div>';
  for (const el of document.querySelectorAll("[data-cite]")) el.innerHTML = citations(list(el.dataset.cite));
  function description(r) {
    return citations(list(r.paragraph).map(x => Number(x) <= 11 ? "135-35" : "135-36"));
  }
  const display = r => r.item ? cite("135-" + r.inv_page) : description(r);
  for (const [k,v] of Object.entries(zones)) $("zone").add(new Option(v,k));
  for (const v of order) $("status").add(new Option(v,v));
  $("totals").innerHTML = order.map(v => '<div class="' + colors(v) + '">' + v +
    '<b>' + finds.filter(r => r.item && r.match === v).length + '</b></div>').join("");
  const byKey = new Map(finds.map(r => [r.key,r]));
  const parts = document.querySelectorAll("#map95 [data-zone]");
  let active;
  function show(key) {
    const r = byKey.get(key);
    if (!r) return;
    active = r;
    for (const part of parts) part.setAttribute("aria-pressed",String(part.dataset.zone === r.zone));
    $("zoneTitle").textContent = zones[r.zone] + " · " + (r.item ? "опись № " + r.item : "по описанию");
    $("near").innerHTML = finds.filter(t => t.zone === r.zone).map(t =>
      '<button data-key="' + t.key + '" aria-pressed="' + (t === r) + '">' + label(t) + '</button>').join("");
    const num = r.item ? "№ " + r.item + " · " + (r.attribution === "номер" ? "явная запись № 95" : "повтор номера погребения") : "Строка не установлена";
    const hint = r.item ? "" : '<p>Проверить кандидата ' + cite("135-64") + '</p>';
    $("object").innerHTML = '<h3>' + r.name + '</h3><span class="status ' + colors(r.match) + '">' + r.match + '</span>' +
      '<dl>' + field("Описание", "Пункт " + r.paragraph.replace(",", ", ") + " · " + description(r)) +
      field("Позиция по тексту", (r.mark || "Без номера") + " · " + cite("147-27")) +
      field("Опись",num + (r.item ? " " + display(r) : "")) + field("Место",r.location) + field("Количество",r.amount) +
      field("Материал",r.material) + field("Размер",r.size) + field("Сохранность",r.condition) + '</dl>' +
      '<p><b>Основание связи.</b> ' + r.reason + '</p>' + hint + '<p><b>Фото, слева.</b> ' + r.photo + " " + cite("147-38") + '</p>' +
      (r.plates ? '<small>Ссылка в описании на таблицы рисунков · ' + r.plates + '</small>' : '') +
      '<p class="links"><a href="#find-' + r.key + '">Ссылка на запись</a><a href="#list">Весь реестр ↓</a></p>';
  }
  function choose(key) {
    show(key);
    history.replaceState(null,"","#find-" + key);
  }
  $("near").onclick = e => { if (e.target.dataset.key) choose(e.target.dataset.key); };
  for (const el of parts) {
    const z = el.dataset.zone;
    el.setAttribute("role","button");
    el.setAttribute("tabindex","0");
    el.setAttribute("aria-label",zones[z]);
    function select() {
      choose(finds.find(r => r.zone === z).key);
      if (window.innerWidth <= 780) $("zoneTitle").scrollIntoView({block:"start"});
    }
    el.onclick = select;
    el.onkeydown = e => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(); }
    };
  }
  for (const [id,delta] of [["prev",-1],["next",1]]) {
    $(id).onclick = () => choose(finds[(finds.indexOf(active) + delta + finds.length) % finds.length].key);
  }
  const fold = x => x.toLowerCase().replaceAll("ё","е").replace(/[№\s-]/g,"");
  function render() {
    const q = fold($("query").value);
    const rows = finds.filter(r => (!$("zone").value || $("zone").value === r.zone) &&
      (!$("status").value || r.match === $("status").value) &&
      (!q || (/^\d+$/.test(q) ? r.item.startsWith(q) : fold([r.name,r.location,r.material,r.reason,r.condition].join(" ")).includes(q))));
    $("found").textContent = "Строк описи в выборке " + rows.filter(r => r.item).length +
      (rows.some(r => !r.item) ? " · дополнительно горшок без привязки" : "");
    $("results95").innerHTML = rows.map(r => "<tr><td>" + attr(r) + '</td><td><a href="#find-' + r.key + '">' +
      r.name + "</a></td><td>" + (r.mark || "—") + "</td><td>" + r.amount +
      '</td><td class="' + colors(r.match) + '">' + r.match + "</td><td>" + display(r) + "</td></tr>").join("");
    $("results95").closest(".scroll").scrollTop = 0;
  }
  const filters = ["query","zone","status"];
  for (const k of filters) $(k).oninput = render;
  $("clear").onclick = () => { filters.forEach(k => $(k).value = ""); render(); };
  $("reasoning").innerHTML = claims.map(a => '<details id="claim-' + a.id + '"' +
    (a.id === "chest" || a.id === "history" ? " open" : "") + '><summary>' + a.subject +
    '</summary><div class="columns"><div><b>Свидетельства</b><p>' + a.evidence + '</p></div><div><b>Интерпретация</b><p>' +
    a.interpretation + '</p></div><div><b>Ограничения</b><p>' + a.limits + '</p></div></div><div class="links">' +
    list(a.records).map(k => attr(byKey.get(k))).join(" ") + '</div><div>' + citations(list(a.pages)) + '</div></details>').join("");
  const books = new Map(case95.literature.map((b,i) => [b.id, {...b, n:i+1}]));
  const short = {p57:"№ 57", early:"Даты № 57", ch7:"Чулковское № 7", p154:"Монеты № 154",
    oka8:"Правобережье № 8", oka11:"Правобережье № 11", status:"Парадный убор",
    tradition:"Жгуты", type:"Типология", mal95:"Строка Мал95", synthesis:"Сводка 1987 года"};
  const studies = new Map(case95.parallels.map((v,i) => [v.id, {...v, n:i+1}]));
  const paper = (url, name) => '<a target="_blank" rel="noopener" href="' + esc(url) + '">' + esc(name) + ' ↗</a>';
  $("assessment95").innerHTML = case95.assessment.map(v =>
    '<article><div class="label">' + esc(v.question) + '</div><h3>' + esc(v.verdict) + '</h3><p>' + esc(v.reason) +
    '</p><div class="links">' + list(v.parallels).map(k => '<a href="#compare-' + k + '" title="' +
      esc(studies.get(k).title) + '">' + short[k] + '</a>').join("") +
    '</div><div>' + citations(list(v.refs)) + '</div></article>').join("");
  $("parallels95").innerHTML = [...studies.values()].map(v => {
    const b = books.get(v.work);
    return '<details id="compare-' + v.id + '"' + (v.id === "p57" ? " open" : "") + '><summary>' +
      v.n + '. ' + esc(v.title) + ' · ' + esc(v.role) + '</summary><div class="columns"><div><b>В публикации</b><p>' +
      esc(v.observation) + '</p></div><div><b>В погребении № 95</b><p>' + esc(v.comparison) +
      '</p></div><div><b>Ограничения</b><p>' + esc(v.limits) + '</p></div></div><p>' +
      paper(v.url, '[' + b.n + '] ' + b.author + ', ' + b.year + '. ' + v.locator) + '</p><div class="links">' +
      list(v.records).map(k => attr(byKey.get(k))).join("") + '</div>' + citations(list(v.refs)) + '</details>';
  }).join("");
  $("literature95").innerHTML = case95.literature.map(b =>
    '<li>' + esc(b.author) + ' (' + b.year + '). ' + paper(b.url, b.title) + '. ' + esc(b.edition) +
    (b.doi ? ' · DOI ' + esc(b.doi) : '') + '</li>').join("");
  function route() {
    const hash = location.hash.slice(1);
    if (hash.startsWith("find-") && byKey.has(hash.slice(5))) {
      show(hash.slice(5));
      $(innerWidth <= 780 ? "zoneTitle" : "map95").scrollIntoView({block:"start"});
    }
    if ((hash.startsWith("claim-") || hash.startsWith("compare-") || hash === "typology") && $(hash)) {
      $(hash).open = true;
      $(hash).scrollIntoView({block:"start"});
    }
  }
  document.addEventListener("click", e => {
    const a = e.target.closest("a");
    if (a && /^#(find|compare)-/.test(location.hash) && a.getAttribute("href") === location.hash) {
      e.preventDefault(); route();
    }
  });
  window.addEventListener("hashchange",route);
  if (local) {
    const panel = $("privateAlbum");
    panel.hidden = false;
    panel.innerHTML = '<details><summary>Посмотреть страницы альбома на этом компьютере</summary>' +
      [3,27,38].map(n => '<p>С. ' + n + ' · ' + s.get("147-"+n).title + '</p><a href="album147-' + n +
        '.png" target="_blank"><img loading="lazy" src="album147-' + n + '.png" alt="Страница ' + n + ' альбома № 147"></a>').join("") + '</details>';
    panel.querySelectorAll("img").forEach(pic => {pic.onerror = () => {panel.hidden = true;};});
  }
  render();
  show("333");
  route();
})();
