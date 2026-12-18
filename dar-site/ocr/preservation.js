(() => {
  "use strict";
  const D=preservation, $=id=>document.getElementById(id), totals=D.totals;
  const fmt=n=>n.toLocaleString("ru-RU"), pct=(a,b)=>b ? (100*a/b).toFixed(2).replace(".",",")+"%" : "—";
  const edits=v=>v.sub+v.ins+v.delete, rate=v=>pct(edits(v),v.n);
  const bar=(n,d)=>!d ? "—" : '<div class="bar">'+pct(n,d)+'<i style="width:'+Math.min(100,n*100/d)+'%"></i></div>';
  const all={tesseract:"Tesseract",pp:"PP-OCR",dar16:"DAR · 16 декабря",current:"DAR · текущий"};
  const hard={lines448_pp:"448 без подсказки OCR в названии метода",text380:"Из них 380 текстов",
              table68:"Из них 68 таблиц",assisted74_pp:"74 с подсказкой OCR"};
  const quality={clean:"Чистая печать",medium:"Средние искажения",degraded:"Сильные искажения"};
  const fields={measure:"Величина с единицей",year:"Год с указателем",century:"Римский век",id:"Номер объекта или знак №",
    name:"Фамилия с инициалами или автор",place:"Возможный топоним",ref:"Ссылка на иллюстрацию",neg:"Отрицание или отсутствие",
    modal:"Степень уверенности",basis:"Основание вывода",attribution:"Указание на источник слов"};
  const ctx={neg_ctx:"Отрицание",modal_ctx:"Степень уверенности",basis_ctx:"Основание вывода",
             attribution_ctx:"Источник слов",ref_ctx:"Ссылка"};
  const name=k=>fields[k]||ctx[k]+" и два слова";
  const link=(pid,code)=>'<a target="_blank" rel="noopener" href="'+D.sources[pid]+'">'+code.slice(code.lastIndexOf("№"))+
    ' · с. '+Number(pid.split("-")[1])+' ↗</a>';
  function table(id,labels,rows) {
    $(id).innerHTML='<div class="scroll" tabindex="0" role="region" aria-label="'+labels[0]+'"><table><thead><tr>'+
      labels.map(t=>'<th scope="col">'+t+'</th>').join("")+'</tr></thead><tbody>'+
      rows.map(([first,...vals])=>'<tr><th scope="row">'+first+'</th>'+vals.map(v=>'<td>'+v+'</td>').join("")+'</tr>').join("")+
      '</tbody></table></div>';
  }
  function rates(){
    const sample=$("sampleSelect").value;
    const methods=Object.entries(all).map(([m,title])=>[title,totals[sample+"_"+m]]);
    table("rates",["Чтение","CER ↓","Строгий CER","WER ↓","Без порядка ↓","SER ↓","Цифры ↓"],
      methods.map(([title,r])=>[title,bar(edits(r.char),r.char.n),rate(r.strict),bar(edits(r.word),r.word.n),
        pct(r.bag.n+r.bag.out-2*r.bag.hit,r.bag.n+r.bag.out),rate(r.sentence),rate(r.digit)]));
    table("edits",["Чтение и единица","В контроле","Заменено","Пропущено","Добавлено"],
      methods.flatMap(([title,r])=>[["Знаки",r.char],["Токены",r.word]].map(([label,v])=>
        [title+" · "+label,fmt(v.n),fmt(v.sub),fmt(v.delete),fmt(v.ins)])));
    const main=D.audit.filter(r=>r.m==="current" && (sample==="audit12"||r.id!=="0135-0038"));
    table("pages",["Оригинал","CER Tesseract","CER PP-OCR","CER DAR 16.12","CER DAR сейчас","Меры DAR"],
      main.map(r=>[link(r.id,r.code),...Object.keys(all).map(m=>pct(D.audit.find(p=>p.id===r.id&&p.m===m).errors,r.n)),r.numbers+" / "+r.target]));
  }
  $("sampleSelect").onchange=rates;
  rates();
  for(const [k,v] of Object.entries(all)) $("fieldSelect").add(new Option("12 страниц · "+v,"audit12_"+k));
  for(const [k,v] of Object.entries(hard)) $("fieldSelect").add(new Option("PP-OCR · "+v,k));
  $("fieldSelect").value="audit12_current";
  function details(){
    const vals=totals[$("fieldSelect").value];
    for(const [id,names] of [["fieldTable",fields],["context",ctx]]){
      table(id,["Признак","Совпало","В версии","Точность","Полнота","F1"],
        Object.keys(names).map(k=>{
          const {hit,n,out}=vals[k];
          return [name(k),n ? hit+" / "+n : "—",out,pct(hit,out),bar(hit,n),pct(2*hit,n+out)];
        }));
    }
  }
  $("fieldSelect").onchange=details;
  details();
  table("hardTable",["PP-OCR и Codex","CER","WER","Цифры","Строки целиком","Меры"],
    Object.entries(hard).map(([k,v])=>{const r=totals[k];return [v,rate(r.char),rate(r.word),rate(r.digit),
      fmt(r.line.hit)+" / "+fmt(r.line.n),r.measure.hit+" / "+r.measure.n];}));
  table("synthetic",["Tesseract","CER","Строгий CER","WER","Факт","С автором","Вся карточка"],
    Object.entries(quality).map(([k,v])=>{const r=totals[k+"_tesseract"],a=r.claim;
      return [v,rate(r.char),rate(r.strict),rate(r.word),a.fact+" / 120",a.attributed+" / 120",a.complete+" / 120"];}));
  table("modes",["Сильные искажения","Факт верен","Ответ неверен","Без ответа","Ложное утверждение при свободном чтении"],
    Object.entries({asserted:"Утверждение",negative:"Отрицание",possible:"Предположение"}).map(([k,v])=>{
      const a=D.by_mode.degraded[k];return [v,a.fact+" / 40",a.wrong,a.abstain,k==="asserted"?"—":a.loose_false];}));
  table("coverage",["Тип страницы","Всего","Tesseract","PP-OCR","DAR","Сравнено пар","Контекст различается"],
    D.coverage.map(r=>[r.kind,fmt(r.pages),fmt(r.tess),fmt(r.pp),fmt(r.dar),r.paired?fmt(r.paired):"—",r.paired?fmt(r.ctx):"—"]));
  function pairs(){
    table("pairs",["Признак","Tesseract","PP-OCR","Общие","Сходство F1","Сохранено в DAR"],
      D.pairs.filter(v=>v.page_kind===$("pageKind").value).map(v=>[name(v.feature),fmt(v.left_n),fmt(v.right_n),
        fmt(v.overlap),pct(2*v.overlap,v.left_n+v.right_n),fmt(v.retained)+" / "+fmt(v.overlap)]));
  }
  $("pageKind").onchange=pairs;
  pairs();
  $("priority").innerHTML=D.anchors.map(a=>'<div>'+link(a.page_id,a.code)+'<small>'+ctx[a.feature]+'</small></div>').join("");
})();
