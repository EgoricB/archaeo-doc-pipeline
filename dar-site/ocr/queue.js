"use strict";
const get = id => document.getElementById(id);
const names = {S:"Стратиграфия и глубины",N:"Числа и объекты",D:"Датировки",F:"Техническая правка",R:"Ссылки и реквизиты",K:"Без замены",U:"Спорное чтение",L:"Повторный сигнал"};
function add(parent, tag, text) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  parent.append(node);
  return node;
}
const {rows,info} = queueData;
const counts = info.counts, types=info.types;
const fmt = value => (value||0).toLocaleString("ru-RU");
const main = types.N+types.S+types.D;
const pending = (counts.unresolved||0)+(counts.unplaced||0)+(types.U||0);
for(const [n,label] of [[info.total,"сигналов обработано"],[rows.length,"сигналов проверено визуально"],[counts.fixed,"правок по сканам"],[info.changed,"страниц исправлено"]]){
  const block=add(get("summary"),"div");
  add(block,"b",fmt(n));
  block.append(label);
}
get("limits").textContent="После автоматической и выборочной визуальной сверки остались спорными "+fmt(pending)+" сигналов. Ещё в "+fmt(counts.single)+" случаях исходное чтение или его числовую часть поддержал один повторный проход. Эти группы сохранены в очереди.";
get("source").textContent="В очереди "+fmt(info.total)+" вариантов чтения на "+fmt(info.pages)+" страницах из "+info.sources+" дел. Различных позиций в исходном тексте — "+fmt(info.spans)+". Для повторных вариантов сохранена общая привязка.";
get("localization").textContent="Для "+fmt(info.localized)+" сигналов удалось вырезать область на увеличенном скане для PP-OCR. Это приблизительная привязка, которая сама может быть ошибочной. Вторую попытку поиска с другой разбивкой страницы сделали для "+fmt(info.retry)+" сигналов.";
const groups=[
  ["fixed","Исправлено по изображению"],
  ["kept","После визуальной сверки оставлено без изменения"],
  ["uncertain","Спорно после просмотра изображения"],
  ["format","Совпадение после нормализации записи"],
  ["artifact","Искажение знаков или единиц в альтернативном OCR, повторные чтения поддерживают DAR"],
  ["previous","Пересечение с предыдущей правкой"],
  ["related","Другой сигнал внутри уже исправленного фрагмента"],
  ["marks","Совпадают числа и выделенные маркеры, остальные слова различаются"],
  ["supported","Оба повторных чтения поддерживают DAR или не подтверждают вставку"],
  ["single","Одно повторное чтение поддерживает запись DAR или её числовую часть"],
  ["unresolved","Автоматическое сопоставление не дало однозначного результата"],
  ["unplaced","Спорный фрагмент не удалось надёжно локализовать"]
];
for (const [k,label] of groups){
  const row=add(get("breakdown"),"div");
  if (["uncertain","unresolved","unplaced"].includes(k)) row.className="warn";
  row.append(label);
  add(row,"strong",fmt(counts[k]));
  const bar=add(add(row,"span"),"i");
  bar.style.width=(100*(counts[k]||0)/info.total)+"%";
}
get("totals").textContent="Просмотрены фрагменты на "+fmt(info.checked_pages)+" страницах из "+info.checked_files+" дел. Чисел, дат и стратиграфии касаются "+fmt(main)+" правок. В них входят и уточнения записи, которые могли не повлиять на научный смысл.";
for (const [k,label] of Object.entries({main:"Числа, даты и слои",all:"Все решения",...names})){
  const amount=k==="main"?main:k==="all"?rows.length:types[k];
  get("kind").add(new Option(label+" · "+fmt(amount),k));
}
for (const id of [13099,52081,27478]){
  const r=rows.find(item=>item[0]===id);
  if (!r) continue;
  const card=add(get("examples"),"a");
  card.href="#q"+id;
  add(card,"span",r[2]+" · с. "+r[3]).className="label";
  add(card,"b",id===13099 ? "116 → 118 захоронений" : r[5]+" → "+r[6]);
  card.append(r[7]);
  add(add(card,"small"),"em","К решению ↓");
}
let limit=30;
function render(keep=false) {
  if(keep!==true)limit=30;
  let total=0;
  const group = get("kind").value;
  const query = get("search").value.trim().toLowerCase().replace(/^№\s*/,"");
  const results = get("results");
  results.replaceChildren();
  for (const [id,pid,code,page,k,old,value,note,url] of rows) {
    const number = code.split("№").pop().trim();
    if (group !== "all" && (group === "main" ? !"SDN".includes(k) : k !== group)) continue;
    if (query && (/^\d+$/.test(query) ? number !== query : ![old,value,note].join(" ").toLowerCase().includes(query))) continue;
    if (++total>limit)continue;
    const article = add(results,"article");
    article.id = "q"+id;
    const tag = add(article,"div"), detail = add(article,"div");
    const link = add(tag,"a","Дело № "+number+" · с. "+page+" ↗");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener";
    add(tag,"small",names[k]);
    if (location.protocol === "file:" && !location.pathname.includes("/ocr/")) {
      add(tag,"a","Текст в DAR").href = "index.html#page="+pid;
    }
    const pair = add(detail,"div");
    pair.className = "pair";
    const left = add(pair,"div"), right = add(pair,"div");
    add(left,"small","До проверки");
    left.append(old || "Пропуск в тексте");
    add(right,"small", k==="U" ? "Решение" : "После сверки");
    if (k==="U") right.className="uncertain";
    right.append(k==="U" ? "Оставлено до уточнения" : k==="L" ? "См. основную правку" :
      (value || (k==="K" ? "Вставка не подтверждена" : "Фрагмент удалён")));
    if (k==="L") add(detail,"a","К основной правке →").href="#q"+note.match(/\d+/)[0];
    add(detail,"p",note);
  }
  get("more").hidden = total<=limit;
  get("count").textContent = results.childElementCount ? "Показано решений — "+results.childElementCount+" из "+total : "Совпадений нет. Измените фильтры.";
}
function reset() {
  get("kind").value = "main";
  get("search").value = "";
  render();
}
for (const key of ["kind","search"]) get(key).addEventListener("input",render);
get("reset").addEventListener("click",reset);
function jump() {
  const key = location.hash.slice(1);
  if (!/^q\d+$/.test(key)) return;
  if (!get(key)) {
    const target = rows.find(row=>"q"+row[0]===key);
    if (!target) return;
    get("kind").value = target[4];
    get("search").value = target[2].split("№").pop().trim();
    limit = Math.max(30,rows.filter(row=>row[2]===target[2] && row[4]===target[4]).length);
    render(true);
  }
  for (const article of document.querySelectorAll("article.current")) article.classList.remove("current");
  get(key)?.classList.add("current");
  get(key)?.scrollIntoView();
}
get("more").addEventListener("click",()=>{limit+=30;render(true);});
window.addEventListener("hashchange",jump);
document.addEventListener("click",event=>{
  const link=event.target.closest('a[href^="#q"]');
  if(!link || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  if (link.hash!==location.hash) history.pushState(null,"",link.hash);
  jump();
});
render();
jump();
