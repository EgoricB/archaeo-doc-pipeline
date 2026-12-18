(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const el = (tag, text) => {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  };
  const names = ["Погребение", ...z21.columns.map(c => c.label || "Подпись не установлена")];
  const modes = ["all", "trio", "marks"];
  const group = [2, 3, 18];
  const number = v => /^\d+$/.test(v);
  let mode = "all", selected = "Мал95";
  const head = $("head").insertRow();
  names.forEach((name, i) => {
    const th = el("th", i ? "" : "Погр.");
    th.scope = "col";
    if (i) {
      const btn = el("button", i);
      btn.title = name;
      btn.setAttribute("aria-label", i + ". " + name);
      btn.onclick = () => { $("column").value = i; render(); };
      th.append(btn);
    }
    head.append(th);
    $("column").add(new Option(i ? i + " · " + name : "Выбрать графу", i));
  });
  const matrix = z21.rows.map(row => {
    const tr = $("grid").insertRow();
    const label = el("th", "");
    label.scope = "row";
    const btn = el("button", row[0]);
    btn.onclick = () => { selected = row[0]; render(); $("reading").scrollIntoView({block:"nearest"}); };
    label.append(btn);
    tr.append(label);
    row.slice(1).forEach((value,i) => {
      const td = tr.insertCell();
      td.textContent = value;
      td.title = row[0] + " · " + names[i+1] + " · " + (value || "Нет записи");
      td.className = number(value) ? "num" : value ? "mark" : "";
    });
    return {row,tr,btn};
  });
  function render() {
    const col = Number($("column").value);
    const visible = matrix.filter(({row,tr}) => {
      const yes = mode === "all" || (mode === "trio" ? group.every(i => number(row[i])) :
        row.slice(1).some(v => v && !number(v)));
      tr.hidden = !yes;
      return yes;
    });
    const active = visible.find(({row}) => row[0] === selected) || visible[0];
    selected = active.row[0];
    for (const {row,tr,btn} of matrix) {
      btn.setAttribute("aria-pressed", row[0] === selected);
      tr.classList.toggle("selected", row[0] === selected);
      tr.classList.toggle("mal", row[0] === "Мал95");
    }
    [...head.cells].forEach((th,i) => {
      const on = col ? i === col : mode === "trio" && group.includes(i);
      th.classList.toggle("lit", on);
      for (const {tr} of visible) tr.cells[i].classList.toggle("lit", on);
    });
    $("count").textContent = "Строк " + visible.length + " из " + matrix.length;
    const dl = document.createElement("dl");
    active.row.slice(1).forEach((v,i) => {
      if (!v && col !== i+1) return;
      const pair = el("div", "");
      if (col === i+1) pair.className = "focus";
      pair.append(el("dt", (i+1) + " · " + names[i+1]), el("dd", v || "Нет записи"));
      dl.append(pair);
    });
    $("reading").replaceChildren(el("h3", "Строка " + selected), dl);
    modes.forEach(m => $(m).setAttribute("aria-pressed", m === mode));
  }
  modes.forEach(m => $(m).onclick = () => {
    mode = m; selected = "Мал95"; $("column").value = "0";
    $("grid").parentElement.parentElement.scrollTo(0,0);
    render();
  });
  $("column").onchange = () => {
    render();
    const cell = head.cells[Number($("column").value)];
    const box = $("grid").parentElement.parentElement;
    box.scrollLeft = cell.offsetLeft - box.clientWidth / 2;
  };
  render();
})();
