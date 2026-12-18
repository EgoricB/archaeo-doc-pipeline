"use strict";
const get = id => document.getElementById(id);
const names = {S:"Стратиграфия и глубины",N:"Числа и объекты",D:"Датировки",F:"Техническая правка",R:"Ссылки и реквизиты",K:"Без замены",U:"Спорное чтение"};
function add(parent, tag, text) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  parent.append(node);
  return node;
}
function render() {
  const group = get("kind").value, tier = get("tier").value;
  const query = get("search").value.trim().toLowerCase().replace(/^№\s*/,"");
  const results = get("results");
  results.replaceChildren();
  for (const [id,pid,code,page,k,old,value,note,selection,url] of science) {
    const number = code.split("№").pop().trim();
    if (group !== "all" && (group === "main" ? !"SDN".includes(k) : k !== group)) continue;
    if (tier && tier !== selection) continue;
    if (query && (/^\d+$/.test(query) ? number !== query : ![old,value,note].join(" ").toLowerCase().includes(query))) continue;
    const article = add(results,"article");
    article.id = "s"+id;
    const tag = add(article,"div"), detail = add(article,"div");
    const link = add(tag,"a","Дело № "+number+" · с. "+page+" ↗");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener";
    add(tag,"small",names[k]);
    add(tag,"small",selection==="rule" ? "По правилам" : "По контексту");
    if (location.protocol === "file:" && !location.pathname.includes("/ocr/")) {
      add(tag,"a","Текст в DAR").href = "index.html#page="+pid;
    }
    const pair = add(detail,"div");
    pair.className = "pair";
    const left = add(pair,"div"), right = add(pair,"div");
    add(left,"small","До проверки");
    left.append(old);
    add(right,"small", k==="U" ? "Решение" : "После сверки");
    if (k==="U") right.className="uncertain";
    right.append(k==="U" ? "Оставлено до уточнения" : value);
    add(detail,"p",note);
  }
  get("count").textContent = results.childElementCount ? "Показано решений — "+results.childElementCount : "Совпадений нет. Измените фильтры.";
}
function reset() {
  get("kind").value = "main";
  get("tier").value = get("search").value = "";
  render();
}
for (const key of ["kind","tier","search"]) get(key).addEventListener("input",render);
get("reset").addEventListener("click",reset);
function jump() {
  const key = location.hash.slice(1);
  if (!/^s\d+$/.test(key)) return;
  if (!get(key)) {
    reset();
    get("kind").value = "all";
    render();
  }
  get(key)?.scrollIntoView();
}
window.addEventListener("hashchange",jump);
render();
jump();
