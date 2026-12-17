"use strict";
// The entity snapshot stays fixed when a user opens a different local OCR edition.
const entityAnalytics = (() => {
  let pending, revision = 0;
  const number = n => typeof n === "number" ? fmt(n) : n;
  const percent = (n, d) => d ? fmt(100 * n / d) + " %" : "—";
  const set = (id, value) => { $(id).textContent = value; };

  function figures(id, pairs) {
    $(id).replaceChildren(...pairs.map(([label, count]) => {
      const item = el("div", "");
      item.append(el("strong", fmt(count)), el("span", label));
      return item;
    }));
  }

  function table(id, title, columns, rows) {
    const grid = el("table", "", "entityTable");
    grid.setAttribute("aria-label", title);
    const head = el("thead", ""), body = el("tbody", "");
    for (const [i, values] of [columns, ...rows].entries()) {
      const tr = el("tr", "");
      values.forEach((value, j) => {
        const cell = el(i && j ? "td" : "th", number(value));
        if (!i || !j) cell.scope = i ? "row" : "col";
        tr.append(cell);
      });
      (i ? body : head).append(tr);
    }
    grid.append(head, body);
    $(id).replaceChildren(grid);
  }

  function renderSelection(data, serials) {
    const docs = serials.map(id => data.docs[id]);
    const date = new Date(data.snapshot).toLocaleDateString("ru-RU", {timeZone:"Europe/Moscow"});
    set("entityStatus", "Выбрано PDF без повторов — " + fmt(docs.length) +
      ". Разметка от " + date + ". Позднейшие правки OCR, включая дело № 135, в неё не входят.");
    const kinds = Object.keys(data.kinds).map(key => {
      const counts = docs.map(d => d.counts[key]).filter(Boolean);
      return {key, label:data.kinds[key], reports:counts.length,
        n:sum(counts.map(c => c[0])), kept:sum(counts.map(c => c[1]))};
    }).sort((a,b) => b.n - a.n || a.label.localeCompare(b.label,"ru"));
    const total = sum(kinds.map(k => k.n)), kept = sum(kinds.map(k => k.kept));
    const people = kinds.find(k => k.key === "PERSON");
    const profiles = new Set(docs.flatMap(d => d.profiles));
    const linked = sum(docs.map(d => d.linked));
    figures("personStats", [["упоминаний", people.n], ["профилей", profiles.size], ["дел", people.reports]]);
    $("linkedShare").style.width = (people.n ? 100 * linked / people.n : 0) + "%";
    set("personCoverage", people.n ? "С профилем связано " + fmt(linked) + " из " +
      fmt(people.n) + " (" + percent(linked, people.n) + "). Без профиля — " + fmt(people.n - linked) + "."
      : "В выбранных делах упоминаний людей нет.");

    const links = docs.flatMap(d => d.pairs);
    const distinct = rows => new Set(rows.map(r => r[0])).size;
    const evidence = rows => sum(rows.map(r => r[2]));
    const named = sum(links.map(r => r[3]));
    figures("relationStats", [["направленных пар", distinct(links)], ["свидетельств", evidence(links)],
      ["дел", docs.filter(d => d.pairs.length).length]]);
    table("relationTable", "Виды связей", ["Вид связи","Пар","Свидетельств"],
      ["Руководство","Передача находок","Сообщение сведений"].map(kind => {
        const rows = links.filter(r => r[1] === kind);
        return [kind, distinct(rows), evidence(rows)];
      }));
    set("relationBasis", "Именных свидетельств — " + fmt(named) +
      ", по составу и ролям — " + fmt(evidence(links) - named) +
      ". Пара учитывается один раз для каждого вида и направления связи. Работа в одной группе не доказывает личного контакта.");

    const objects = [...new Set(docs.flatMap(d => d.places))].map(id => data.places[id]);
    const registry = objects.filter(o => o[0] === "Указатель дел");
    const sites = registry.filter(o => o[1] === "Памятник");
    figures("placeStats", [["объектов указателя", registry.length], ["из них памятников", sites.length],
      ["дополнительно в тексте", objects.length - registry.length]]);
    set("placeCoverage", "Положение памятников из указателя дел");
    bars("sitePositions", ["Памятник или комплекс","Расчётная точка","Внешний ориентир","Нет координат"]
      .map(label => [label, sites.filter(o => o[2] === label).length]));

    figures("mentionStats", [["совпадений",total],["в основной выборке",kept],["на проверку",total-kept]]);
    set("mentionCoverage", "Типов в выборке — " + kinds.filter(k => k.n).length +
      " из " + kinds.length + ". Доля отбора не измеряет точность.");
    bars("frequentKinds", kinds.filter(k => k.n).slice(0, 5).map(k => [k.label, k.n]));
    table("kindTable", "Упоминания по типам", ["Тип","Всего","Основная выборка","На проверку","Дел"],
      kinds.map(k => [k.label, k.n, k.kept, k.n - k.kept, k.reports]));
  }

  function renderQuality(data) {
    const {windows, reports, references, scores} = data.evaluation;
    set("personSample", "Контрольных фрагментов — " + windows + " из " + reports +
      " дел. Codex отметил упоминания без подсветки предсказаний. В контрольном чтении их " + references + ".");
    table("scoreTable", "Контроль границ имён", ["Версия","Точность","Полнота","F1"],
      ["v1","auto_v2"].map(key => {
        const [tp, fp, fn] = scores[key];
        return [key === "v1" ? "v1" : "Авто v2", percent(tp,tp+fp), percent(tp,tp+fn),
          percent(2*tp, 2*tp+fp+fn)];
      }));
    const [tp, fp, fn] = scores.auto_v2;
    set("scoreNote", "В автоматической версии v2 совпадений — " + tp +
      ", лишних упоминаний — " + fp + ", пропусков — " + fn + ".");
    const verdicts = ["Видно на скане","Границы исправлены","Исключено","Нужен контекст","Неясное чтение"];
    const rows = Object.entries(data.audit).map(([key, counts]) =>
      [data.kinds[key], ...verdicts.map(v => counts[v] || 0)]);
    const results = verdicts.map((v,i) => [v, sum(rows.map(r => r[i+1]))]);
    set("auditOverview", "До доработки правил Codex сверил чтение и тип для " +
      sum(results.map(r => r[1])) + " примеров по " + rows.length + " типам сущностей.");
    bars("auditBars", results);
    table("auditTable", "Проверка по сканам до настройки правил", ["Тип", ...verdicts], rows);
  }

  async function show(serials) {
    const token = ++revision;
    try {
      pending ??= window.offlineEntities || fetch("data/entities.json").then(response => {
        if (!response.ok) throw Error("entities.json");
        return response.json();
      });
      const data = await pending;
      if (token !== revision) return;
      renderSelection(data, serials);
      if ($("entityContent").hidden) renderQuality(data);
      $("entityContent").hidden = false;
    } catch (error) {
      if (token !== revision) return;
      pending = null;
      $("entityContent").hidden = true;
      set("entityStatus", "Данные об извлечении недоступны. Обновите страницу для повторной загрузки.");
      console.error(error);
    }
  }
  return {show};
})();
