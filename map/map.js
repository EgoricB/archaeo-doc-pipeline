"use strict";

async function get(path) {
  const response = await fetch(path);
  if (!response.ok) throw Error(path);
  return response.json();
}
async function loadMap() {
  const [{ objects: data, frame: bounds }, base, boundaries, reports] =
    await Promise.all([
      get("../explore/places.json"),
      get("world.json"),
      get("../explore/boundaries.geojson"),
      get("../explore/reports.json"),
    ]);
  const objects = new Map(data.map((o) => [o.canonical_id, o]));
  for (const shape of boundaries.features) {
    const o = objects.get(shape.id);
    o.outline = shape.properties;
    o.shape = shape.geometry;
  }
  for (const o of data) {
    for (const r of o.reports) r.code = reports[r.serial].code;
  }

  const $ = (s) => document.getElementById(s),
    esc = (s) =>
      String(s ?? "").replace(
        /[&<>"']/g,
        (c) =>
          ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;",
          })[c],
      );
  const fold = (t) =>
    t
      .toLocaleLowerCase("ru")
      .replace(/ё/g, "е")
      .replace(/[\s.№,‑–—-]+/g, " ")
      .trim();
  const icons = {
    Городище: "M-6-6H6V6H-6Z",
    "Селище, поселение": "M0-6A6 6 0 1 1-.01-6Z",
    Стоянка: "M0-8L7 4H-7ZM0 8L7-4H-7Z",
    Могильник: "M-9-5L-7-1H-3L-1-5M1-5L3-1H7L9-5M-4 2L-2 6H2L4 2",
    "Курганная группа":
      "M-9 5A4 4 0 0 1-1 5ZM1 5A4 4 0 0 1 9 5ZM-4-1A4 4 0 0 1 4-1Z",
    Башня: "M-7 6H7M-4 6V-3L-6-5V-7H-3V-5H-1V-7H1V-5H3V-7H6V-5L4-3V6",
    "Храм, монастырь": "M-2-7H2V-3H6V1H2V7H-2V1H-6V-3H-2Z",
    "Линия укреплений":
      "M-7 0A7 4 0 1 0 7 0A7 4 0 1 0-7 0ZM-4-3L-6-6M0-4V-7M4-3L6-6M-4 3L-6 6M0 4V7M4 3L6 6M7 0H10M-7 0H-10",
    "Смешанный комплекс": "M-7-7H7V7H-7ZM0-3.5A3.5 3.5 0 1 1-.01-3.5Z",
    Фабрика: "M-7 6V-2L-2 1V-2L3 1V-7H6V6Z",
    Ориентир: "M-7 0H7M0-7V7",
    Пункт: "M0-3A3 3 0 1 1-.01-3Z",
    Контур: "M-9-4L-1-7L8-3L5 6L-4 5Z",
    Река: "M-8 5C-3-5 3 6 8-5",
  };
  const sites = Object.keys(icons).slice(0, 10),
    paths = Object.fromEntries(
      Object.entries(icons).map(([k, p]) => [k, new Path2D(p)]),
    );
  function icon(k) {
    return (
      '<svg viewBox="-11 -11 22 22" aria-hidden="true"><path d="' +
      icons[k] +
      '" fill="' +
      (k === "Контур" ? "#bad0c1" : k === "Пункт" ? "#162f2b" : "none") +
      '" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>'
    );
  }
  const anchor = (o) => o.anchor_lat != null,
    mode = (o) => (o.latitude != null ? "1" : anchor(o) ? "2" : "3"),
    est = (o) => o.position === "Расчётная точка";
  const isArea = (o) =>
    ["Административная единица", "Территория", "Водоём"].includes(o.category) ||
    (o.category === "Ландшафт" &&
      /полуостров|остров|тундра|низина|торфяник|танну|горы/i.test(o.canonical));
  const point = (o) => [
    o.longitude ?? o.anchor_lon,
    o.latitude ?? o.anchor_lat,
  ];
  const type = (o) =>
    o.site_type ||
    (o.category === "Река"
      ? "Река"
      : isArea(o) || o.shape
        ? "Контур"
        : "Пункт");
  function reverse(g) {
    if (g.type === "Polygon") {
      for (let a of g.coordinates) a.reverse();
    }
    if (g.type === "MultiPolygon") {
      for (let r of g.coordinates) for (let a of r) a.reverse();
    }
    if (g.type === "GeometryCollection") g.geometries.forEach(reverse);
  }

  const selected = Number(new URLSearchParams(location.search).get("report"));
  const report = reports[selected];
  const reportId = report?.parent_serial || selected;
  if (report) {
    $("scopeNote").hidden = false;
    $("scopeNote").textContent =
      report.code +
      (report.parent_serial
        ? " · Показаны места основного дела " + reports[reportId].code
        : " · Места по указателю дел");
    for (const [text, href] of [
      ["Страницы", "../#pages/" + selected],
      ["Персоналии", "../people/?report=" + selected],
      ["Связи", "../relations/?report=" + selected],
      ["Все дела", "./"],
    ]) {
      const a = document.createElement("a");
      a.textContent = text;
      a.href = href;
      $("scopeNote").append(a);
    }
    $("scope").disabled = true;
  }
  base.forEach(reverse);
  for (const o of data) {
    if (o.shape) reverse(o.shape);
    o.search = fold(
      [
        o.canonical,
        ...o.names,
        ...o.reports.map((r) => r.code),
        o.reference_name || "",
        ...o.variants,
      ].join(" "),
    );
  }
  data.sort((a, b) => a.canonical.localeCompare(b.canonical, "ru"));
  for (let s of [...new Set(data.map((o) => o.category))].sort((a, b) =>
    a.localeCompare(b, "ru"),
  ))
    $("cat").add(new Option(s, s));
  for (let t of sites) $("kind").add(new Option(t, t));
  const canvas = $("map"),
    ctx = canvas.getContext("2d"),
    proj = d3.geoOrthographic().clipAngle(90).precision(0.48),
    path = d3.geoPath(proj, ctx),
    earth = { type: "Sphere" },
    grid = d3.geoGraticule().step([10, 10])();
  const bar = document.createElement("div");
  bar.id = "scale";
  bar.title = "Масштаб по горизонтали в центре окна";
  canvas.parentNode.appendChild(bar);
  let list = [],
    markers = [],
    mapped = [],
    picked = null,
    cx = 58,
    cy = 23,
    scale = 600,
    w = 0,
    h = 0,
    ox = 0,
    oy = 0,
    drag = null,
    raf = 0,
    overview = true;
  const shown = (o) =>
    !!o.marker &&
    (!anchor(o) || $("anchors").checked) &&
    (!est(o) || $("estimate").checked);
  const withShapes = () => $("areas").checked || $("cat").value === "Памятник";
  // One geographic frame across all filters, including the OCR layer and hidden anchors.
  const frame = Object.freeze(bounds),
    mask = makeMask(frame);
  let whole = false;
  function makeMask([west, south, east, north]) {
    // D3 expects a clockwise ring. Densify parallels to keep their latitude
    // constant even when the box spans a large part of the hemisphere.
    const steps = Math.max(2, Math.ceil((east - west) / 0.1)),
      ring = [[west, south]];
    for (let i = 0; i <= steps; i++)
      ring.push([west + ((east - west) * i) / steps, north]);
    for (let i = steps; i >= 0; i--)
      ring.push([west + ((east - west) * i) / steps, south]);
    return { type: "Polygon", coordinates: [ring] };
  }
  function caption() {
    $("ll").textContent = "WGS 84";
    $("tip").hidden = true;
    $("full").setAttribute("aria-pressed", String(whole));
    const el = $("frameInfo");
    if (whole) {
      el.innerHTML =
        "<strong>Вся полусфера</strong><span>«Обзор» вернёт общий вид карты.</span>";
      return;
    }
    const [l, b, r, t] = frame;
    const lon = (x) =>
      x > 180 ? (360 - x).toFixed(5) + "° з. д." : x.toFixed(5) + "° в. д.";
    el.innerHTML =
      "<strong>Границы карты · запас 1′</strong><span>" +
      b.toFixed(5) +
      "° – " +
      t.toFixed(5) +
      "° с. ш.</span><span>" +
      lon(l) +
      " – " +
      lon(r) +
      "</span>";
  }
  function fit() {
    whole = false;
    overview = true;
    caption();
    const [l, b, r, t] = frame;
    cx = (l + r) / 2;
    cy = (b + t) / 2 - Math.min(11, (r - l) * 0.09);
    scale = 1000;
    ox = oy = 0;
    settings();
    const [[x0, y0], [x1, y1]] = d3.geoPath(proj).bounds(mask);
    const inset = Math.min(26, w * 0.05),
      top = 46,
      bottom = 37;
    const ratio = Math.min(
      (w - 2 * inset) / (x1 - x0),
      (h - top - bottom) / (y1 - y0),
    );
    scale *= ratio;
    ox = (w - ratio * (x0 + x1)) / 2;
    oy = (h + top - bottom - ratio * (y0 + y1)) / 2;
    draw();
  }
  function focus(o) {
    if (o.shape) {
      [cx, cy] = d3.geoCentroid(o.shape);
      scale = 400;
      ox = w / 2;
      oy = h / 2;
      settings();
      const [[u, v], [p, q]] = d3.geoPath(proj).bounds(o.shape);
      scale = Math.max(
        150,
        Math.min(80000, 400 * 0.81 * Math.min(w / (p - u), h / (q - v))),
      );
    } else if (shown(o)) {
      [cx, cy] = point(o);
      ox = w / 2;
      oy = h / 2;
      scale = Math.max(3100, Math.min(scale, 72000));
    } else {
      draw();
      return;
    }
    overview = false;
    draw();
  }
  function settings() {
    proj
      .scale(scale)
      .translate([ox, oy])
      .rotate([-cx, -cy, 0])
      .clipExtent(null);
  }
  function paint(shape, fill, line, width) {
    ctx.beginPath();
    path(shape);
    if (fill) {
      ctx.fillStyle = fill;
      ctx.fill("evenodd");
    }
    if (line) {
      ctx.strokeStyle = line;
      ctx.lineWidth = width;
      ctx.stroke();
    }
  }
  function draw() {
    settings();
    proj.clipExtent([
      [0, 0],
      [w, h],
    ]);
    ctx.fillStyle = "#102e36";
    ctx.fillRect(0, 0, w, h);
    const rim = whole ? earth : mask;
    ctx.save();
    ctx.beginPath();
    path(rim);
    ctx.clip();
    const sea = ctx.createRadialGradient(
      ox - 0.28 * scale,
      oy - 0.38 * scale,
      0,
      ox,
      oy,
      scale,
    );
    sea.addColorStop(0, "#e1f1f0");
    sea.addColorStop(0.8, "#a8cdd2");
    sea.addColorStop(1, "#80aab4");
    ctx.fillStyle = sea;
    ctx.fillRect(0, 0, w, h);
    paint(base[0], "#f4f1de", "#adbaa8", 0.8);
    paint(base[1], "#a4cad0", "#94bcc0", 0.7);
    paint(base[2], null, "#87b1bc", 0.85);
    paint(grid, null, "rgba(34,76,78,.15)", 0.6);
    mapped = [];
    if (withShapes()) {
      let polys = list
        .filter((o) => o.shape)
        .sort(
          (a, b) =>
            Number(a === picked) - Number(b === picked) ||
            Number(a.category === "Река") - Number(b.category === "Река") ||
            b.size - a.size,
        );
      for (let o of polys) {
        let poly = o.category !== "Река",
          sel = o === picked;
        let bg =
          o.outline.layer === "Район"
            ? "#36785838"
            : o.outline.layer === "Регион"
              ? "#7599713e"
              : ["Водоём", "Акватория"].includes(o.outline.layer)
                ? "#4196bc6b"
                : "#9c8b5933";
        if (o.outline.layer === "Населённый пункт") bg = "#b1926055";
        if (o.site_type) bg = "#77472255";
        paint(
          o.shape,
          poly ? (sel ? "#dda94780" : bg) : null,
          sel ? "#ad5915" : poly ? "#466859a3" : "#357b9a",
          sel ? 2.3 : poly ? 0.85 : 1.55,
        );
        mapped.push(o);
      }
    }
    const shade = ctx.createRadialGradient(ox, oy, 0.62 * scale, ox, oy, scale);
    shade.addColorStop(0, "rgba(24,56,70,0)");
    shade.addColorStop(0.8, "rgba(24,56,70,.045)");
    shade.addColorStop(1, "rgba(24,56,70,.21)");
    ctx.fillStyle = shade;
    ctx.fillRect(0, 0, w, h);
    ctx.restore();
    proj.clipExtent(null);
    paint(rim, null, "#c6ebeb", 1.15);
    markers = [];
    const order = (o) =>
      o === picked ? 5 : anchor(o) ? 1 : o.site_type ? 4 : 2;
    for (let o of list.filter(shown).sort((a, b) => order(a) - order(b))) {
      const p = point(o);
      if (d3.geoDistance([cx, cy], p) > Math.PI / 2) continue;
      const [x, y] = proj(p);
      if (x < -11 || x > w + 11 || y < -11 || y > h + 11) continue;
      markers.push({ o, x, y });
      const k = anchor(o) ? "Ориентир" : o.site_type || "Пункт",
        sign = paths[k];
      ctx.save();
      ctx.translate(x, y);
      if (picked === o) {
        ctx.beginPath();
        ctx.arc(0, 0, 14, 0, Math.PI * 2);
        ctx.fillStyle = "#fff0c1";
        ctx.fill();
        ctx.strokeStyle = "#ad5915";
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      const unit =
        scale < 1250 && !$("only").matches("[aria-pressed=true]") ? 0.78 : 1;
      ctx.scale(unit, unit);
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.strokeStyle = "#fffdf5";
      ctx.lineWidth = k === "Пункт" ? 3 : 4;
      ctx.stroke(sign);
      ctx.fillStyle = k === "Пункт" ? "#263c37" : "#fffcf4";
      if (
        ["Пункт", "Городище", "Селище, поселение", "Храм, монастырь"].includes(
          k,
        )
      )
        ctx.fill(sign);
      ctx.strokeStyle = "#0f2726";
      ctx.lineWidth = 1.65;
      ctx.stroke(sign);
      if (est(o)) {
        ctx.setLineDash([2, 3]);
        ctx.lineWidth = 1.15;
        ctx.beginPath();
        ctx.arc(0, 0, 11, 0, 2 * Math.PI);
        ctx.stroke();
      }
      ctx.restore();
    }
    $("visible").textContent = "Знаков в окне · " + markers.length;
    const a = inverse(w / 2 - 45, h / 2),
      b = inverse(w / 2 + 45, h / 2);
    if (a && b) {
      const km = 6371 * d3.geoDistance(a, b),
        n =
          [
            0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500,
            1000, 2000,
          ]
            .filter((v) => v <= km)
            .pop() || 0.01;
      bar.innerHTML =
        '<i style="width:' +
        Math.round((n / km) * 90) +
        'px"></i>' +
        (n < 1 ? Math.round(n * 1000) + " м" : n.toLocaleString("ru") + " км");
    } else bar.textContent = "";
  }
  function schedule() {
    if (!raf)
      raf = requestAnimationFrame(() => {
        raf = 0;
        draw();
      });
  }
  function resize() {
    const r = canvas.getBoundingClientRect(),
      d = Math.min(window.devicePixelRatio || 1, 2);
    const oldW = w,
      oldH = h;
    w = r.width;
    h = r.height;
    canvas.width = Math.round(w * d);
    canvas.height = Math.round(h * d);
    ctx.setTransform(d, 0, 0, d, 0, 0);
    if (overview) {
      fit();
      return;
    }
    ox += (w - oldW) / 2;
    oy += (h - oldH) / 2;
    draw();
  }
  function spherePoint(x, y) {
    return Math.hypot(x - ox, y - oy) > scale ? null : proj.invert([x, y]);
  }
  function inverse(x, y) {
    const p = spherePoint(x, y);
    if (!p || whole) return p;
    const lon = (p[0] + 360) % 360;
    return lon >= frame[0] &&
      lon <= frame[2] &&
      p[1] >= frame[1] &&
      p[1] <= frame[3]
      ? p
      : null;
  }
  function zoom(f, x = w / 2, y = h * 0.5) {
    let p = inverse(x, y);
    if (!p) {
      x = w / 2;
      y = h / 2;
      p = spherePoint(x, y) || [cx, cy];
    }
    const z = Math.max(0.38 * Math.min(w, h), Math.min(5000000, scale * f));
    if (overview) {
      const a = spherePoint(w / 2, h / 2) || [cx, cy];
      cx = a[0];
      cy = a[1];
      ox = w / 2;
      oy = h / 2;
      overview = false;
    }
    scale = z;
    settings();
    if (Math.hypot(x - ox, y - oy) < scale * 0.95)
      for (let i = 0; i < 4; i++) {
        const a = spherePoint(x, y);
        if (!a) break;
        cx += ((p[0] - a[0] + 540) % 360) - 180;
        cy = Math.max(-87, Math.min(87, cy + p[1] - a[1]));
        settings();
      }
    schedule();
  }
  $("plus").onclick = () => zoom(1.7);
  $("minus").onclick = () => zoom(0.59);
  $("fit").onclick = fit;
  $("full").onclick = () => {
    if (whole) {
      fit();
      return;
    }
    whole = true;
    cx = 55;
    cy = 45;
    ox = w / 2;
    oy = h / 2;
    scale = Math.min(w, h) * 0.47;
    overview = false;
    caption();
    draw();
  };
  canvas.onwheel = (e) => {
    e.preventDefault();
    zoom(e.deltaY < 0 ? 1.32 : 1 / 1.32, e.offsetX, e.offsetY);
  };
  canvas.onkeydown = (e) => {
    if (["+", "=", "-"].includes(e.key)) zoom(e.key === "-" ? 0.65 : 1.54);
    else if (e.key.startsWith("Arrow")) {
      e.preventDefault();
      cx += (({ ArrowLeft: -1, ArrowRight: 1 }[e.key] || 0) * 5000) / scale;
      cy = Math.max(
        -87,
        Math.min(
          87,
          cy + (({ ArrowUp: 1, ArrowDown: -1 }[e.key] || 0) * 5000) / scale,
        ),
      );
      schedule();
    }
  };
  function nearby(e) {
    const p = inverse(e.offsetX, e.offsetY);
    let m = markers
      .map((k) => ({ o: k.o, d: Math.hypot(k.x - e.offsetX, k.y - e.offsetY) }))
      .filter((a) => a.d <= 10)
      .sort((a, b) => a.d - b.d)
      .map((v) => v.o);
    if (p)
      for (let o of [...mapped].reverse()) {
        const [[l, b], [r, t]] = o.ext;
        if (
          m.includes(o) ||
          o.category === "Река" ||
          p[1] < b ||
          p[1] > t ||
          (l < r && (p[0] < l || p[0] > r))
        )
          continue;
        if (d3.geoContains(o.shape, p)) m.push(o);
      }
    return m;
  }
  canvas.onpointerdown = (e) => {
    drag = [e.offsetX, e.offsetY, cx, cy];
    canvas.setPointerCapture(e.pointerId);
    $("tip").hidden = true;
  };
  canvas.onpointermove = (e) => {
    const a = inverse(e.offsetX, e.offsetY);
    $("ll").textContent = a
      ? "WGS 84   " + a[1].toFixed(4) + "°,  " + a[0].toFixed(4) + "°"
      : "WGS 84";
    if (drag) {
      cx =
        drag[2] -
        ((e.offsetX - drag[0]) * 57.3) /
          scale /
          Math.max(0.35, Math.cos((drag[3] * Math.PI) / 180));
      cy = Math.max(
        -88,
        Math.min(88, drag[3] + ((e.offsetY - drag[1]) * 57.3) / scale),
      );
      schedule();
      return;
    }
    let hit = nearby(e),
      el = $("tip");
    el.hidden = !hit.length;
    canvas.style.cursor = el.hidden ? "grab" : "pointer";
    if (hit.length) {
      el.textContent =
        (anchor(hit[0]) && !hit[0].shape ? "Ориентир · " : "") +
        hit[0].canonical +
        (hit.length > 1 ? " · ещё " + (hit.length - 1) : "");
      el.style.left = Math.max(4, Math.min(e.offsetX + 12, w - 240)) + "px";
      el.style.top = Math.max(4, e.offsetY - 46) + "px";
    }
  };
  canvas.onpointerup = (e) => {
    if (drag && Math.hypot(e.offsetX - drag[0], e.offsetY - drag[1]) < 5) {
      const hit = nearby(e);
      if (hit.length) choose(hit[(hit.indexOf(picked) + 1) % hit.length], true);
    }
    drag = null;
  };
  canvas.onpointercancel = () => (drag = null);
  canvas.onpointerleave = () => ($("tip").hidden = true);

  function link(u, t) {
    if (!/^https:\/\//.test(u)) return esc(t);
    return (
      '<a target="_blank" rel="noopener" href="' +
      esc(u) +
      '">' +
      esc(t) +
      "</a>"
    );
  }
  const noOutline = (o) => isArea(o) && !o.shape;
  function details(o) {
    const el = $("detail");
    if (!o) {
      el.innerHTML = "";
      return;
    }
    const a = anchor(o),
      digits = est(o) ? 3 : 5;
    const txt =
      mode(o) === "3"
        ? "Координаты не установлены"
        : (a ? "Только ориентир · " : est(o) ? "Оценка · " : "") +
          (o.latitude ?? o.anchor_lat).toFixed(digits) +
          "° с. ш., " +
          (o.longitude ?? o.anchor_lon).toFixed(digits) +
          "° в. д.";
    let t =
      '<button id="close" aria-label="Закрыть">×</button><div class="eyebrow">' +
      esc(o.site_type || o.category) +
      "</div><h2>" +
      esc(o.canonical) +
      "</h2>";
    if (o.shape || o.marker)
      t += '<p><button id="focusObject">Приблизить на карте</button></p>';
    if (o.names.join() != o.canonical && o.names.length)
      t += "<p>В делах · " + esc(o.names.join(", ")) + "</p>";
    if (o.outline) {
      const g = o.outline;
      t +=
        "<p><b>" +
        esc(g.layer) +
        "</b> · " +
        esc(g.shape_name) +
        "</p><p>" +
        esc(g.notes) +
        "</p>" +
        link(g.source_url, g.source);
    } else if (noOutline(o)) {
      t +=
        "<p><b>Границы не установлены.</b> Объект доступен в списке. Точка не заменяет полигон.</p>";
    }
    t +=
      '<p class="coords">' +
      txt +
      "</p><p>" +
      esc(o.method || o.position) +
      " · достоверность точки <b>" +
      esc(o.confidence.toLowerCase()) +
      "</b></p><p>" +
      esc(
        o.shape
          ? o.reason.replace(
              "Показана справочная точка, исторические границы не восстановлены.",
              "Координата из справочника хранится отдельно от контура.",
            )
          : o.reason,
      ) +
      "</p>";
    if (o.evidence)
      t +=
        "<details open><summary>Источники уточнения</summary>" +
        o.evidence.map((s) => link(s.url, s.title)).join("<br>") +
        "</details>";
    else if (o.source_url)
      t +=
        "<p>" +
        link(o.source_url, (o.reference_name || "") + " · " + o.source) +
        (o.check_url
          ? " &nbsp; " +
            link(o.check_url, "GeoNames") +
            " · расхождение " +
            o.delta_km +
            " км"
          : "") +
        "</p>";

    const reference = (r) =>
      '<a href="../#pages/' +
      r.serial +
      (r.pdf_page ? "/" + r.pdf_page : "") +
      '">' +
      esc(reports[r.serial].code) +
      (r.pdf_page ? " · с. " + r.pdf_page : "") +
      "</a>";
    const linked = o.reports.filter((r) => !report || r.serial === reportId);
    if (linked.length)
      t +=
        "<details open><summary>Привязки к делам · " +
        linked.length +
        "</summary><ol>" +
        linked
          .map(
            (r) =>
              "<li>" +
              reference(r) +
              " · " +
              esc(r.role) +
              "<br><small>" +
              esc(reports[r.serial].title) +
              '</small><br><a href="../people/?report=' +
              r.serial +
              '">Персоналии</a> · <a href="../relations/?report=' +
              r.serial +
              '">Связи</a></li>',
          )
          .join("") +
        "</ol></details>";
    if (o.n)
      t +=
        "<details><summary>Возможные совпадения OCR · " +
        o.n +
        "</summary>" +
        o.examples
          .map((r) => reference(r) + " · " + esc(r.cleaned))
          .join("<br>") +
        "</details>";
    el.innerHTML = t;
    el.scrollTop = 0;
    $("close").onclick = () => {
      picked = null;
      details(null);
      highlight();
      draw();
    };
    if ($("focusObject"))
      $("focusObject").onclick = () => {
        reveal(o);
        focus(o);
        if (innerWidth < 851) canvas.scrollIntoView({ block: "center" });
      };
  }
  function highlight() {
    for (let b of $("results").children)
      b.setAttribute("aria-pressed", String(b.id === picked?.canonical_id));
  }
  function reveal(o) {
    if (anchor(o) && !o.shape && !isArea(o)) $("anchors").checked = true;
    if (est(o)) $("estimate").checked = true;
    if (o.shape) $("areas").checked = true;
  }
  function choose(o, fromMap = false) {
    picked = o;
    details(o);
    highlight();
    reveal(o);
    if (fromMap) {
      const b = $(o.canonical_id);
      $("results").scrollTop =
        b.offsetTop - $("results").firstElementChild.offsetTop;
    }
    draw();
    if (innerWidth < 851) $("detail").scrollIntoView({ block: "nearest" });
  }
  for (let o of data) {
    o.size = o.shape ? d3.geoArea(o.shape) : 0;
    if (o.shape) o.ext = d3.geoBounds(o.shape);
  }
  function update() {
    const term = fold($("q").value),
      sole = $("cat").value === "Памятник",
      scope = $("scope").value,
      modeFilter = $("mode").value;
    picked = null;
    details(null);
    $("only").setAttribute("aria-pressed", String(sole));
    $("areaControl").hidden = sole;
    const filtered = data.filter(
      (o) =>
        (!report || o.reports.some((r) => r.serial === reportId)) &&
        o.scope === scope &&
        (!$("level").value || o.confidence === $("level").value) &&
        (!modeFilter ||
          (modeFilter === "4"
            ? o.shape
            : modeFilter === "5"
              ? est(o)
              : mode(o) === modeFilter)) &&
        (!term || o.search.includes(term)),
    );
    list = filtered.filter(
      (o) =>
        (!$("cat").value || o.category === $("cat").value) &&
        (!$("kind").value || o.site_type === $("kind").value),
    );
    $("notice").textContent = sole
      ? "На карте показаны только памятники. Пунктир вокруг знака отмечает расчётную точку. Знак «+» обозначает внешний ориентир."
      : $("scope").selectedIndex
        ? "Справочные объекты из текста. Совпадение названия требует проверки."
        : "Полигоны показывают справочные границы разных лет. В карточке указан источник и год, если он известен. Объекты без контура доступны в списке.";
    const totals = sole
      ? [
          [list.length, "Памятников"],
          [
            list.filter((o) => o.latitude != null && !est(o)).length,
            "По источнику",
          ],
          [list.filter(est).length, "Расчётных"],
          [list.filter(anchor).length, "Ориентиров"],
          [list.filter((o) => mode(o) === "3").length, "Без точки"],
        ]
      : [
          [list.length, "Объектов"],
          [
            list.filter((o) => o.shape && o.category !== "Река").length,
            "Полигонов",
          ],
          [
            list.filter((o) => o.shape && o.category === "Река").length,
            "Русел",
          ],
          [list.filter((o) => o.site_type).length, "Памятников"],
        ];
    $("counts").innerHTML = totals
      .map(([n, s]) => "<div><b>" + n + "</b><small>" + s + "</small></div>")
      .join("");
    $("legend").innerHTML =
      "<b>Памятники</b>" +
      sites
        .map(
          (k, i) =>
            '<button data-type="' +
            i +
            '" aria-pressed="' +
            String($("kind").value === k) +
            '">' +
            icon(k) +
            esc(k) +
            " · " +
            filtered.filter((o) => o.site_type === k).length +
            "</button>",
        )
        .join("");
    $("legend")
      .querySelectorAll("button")
      .forEach(
        (b) =>
          (b.onclick = () => {
            let t = sites[Number(b.dataset.type)];
            $("kind").value = $("kind").value === t ? "" : t;
            $("cat").value = "Памятник";
            update();
          }),
      );
    $("total").textContent = "Названия · " + list.length;
    $("results").innerHTML =
      list
        .map(
          (o) =>
            '<button class="item" id="' +
            o.canonical_id +
            '">' +
            icon(type(o)) +
            "<span>" +
            esc(o.canonical) +
            "<small>" +
            esc(o.site_type || o.category) +
            (o.shape
              ? " · " +
                (o.outline.year ||
                  (o.outline.layer === o.category ? "контур" : o.outline.layer))
              : noOutline(o)
                ? " · без контура"
                : anchor(o)
                  ? " · только ориентир"
                  : est(o)
                    ? " · расчёт"
                    : mode(o) === "3"
                      ? " · без точки"
                      : "") +
            "</small></span></button>",
        )
        .join("") || '<p style="padding:15px">Совпадений нет</p>';
    list.forEach((o) => ($(o.canonical_id).onclick = () => choose(o)));
    $("results").scrollTop = 0;
    $("tip").hidden = true;
    draw();
  }
  $("q").oninput = update;
  ["level", "scope", "cat", "kind", "mode"].forEach(
    (s) =>
      ($(s).onchange = () => {
        if (s === "cat") $("kind").value = "";
        if (s === "kind" && $("kind").value) $("cat").value = "Памятник";
        if (s === "scope") $("kind").value = "";
        if ($("mode").value === "2") $("anchors").checked = true;
        if ($("mode").value === "4") $("areas").checked = true;
        if ($("mode").value === "5") $("estimate").checked = true;
        update();
      }),
  );
  $("only").onclick = () => {
    const v = $("cat").value !== "Памятник";
    $("cat").value = v ? "Памятник" : "";
    $("kind").value = "";
    $("q").value = "";
    $("level").value = "";
    $("mode").value = "";
    $("scope").selectedIndex = 0;
    $("anchors").checked = false;
    $("estimate").checked = true;
    update();
  };
  ["areas", "anchors", "estimate"].forEach((k) => ($(k).onchange = draw));
  $("clear").onclick = () => {
    document.querySelectorAll("select").forEach((s) => (s.selectedIndex = 0));
    $("q").value = "";
    $("anchors").checked = false;
    $("areas").checked = $("estimate").checked = true;
    update();
  };
  if (location.hash === "#sites") $("cat").value = "Памятник";
  window.addEventListener("hashchange", () => {
    if (location.hash === "#sites" && $("cat").value !== "Памятник")
      $("only").click();
  });
  resize();
  update();
  window.addEventListener("resize", resize);
}
loadMap().catch((error) => {
  console.error(error);
  document.getElementById("notice").textContent =
    "Не удалось загрузить карту. Обновите страницу или откройте каталог DAR.";
});
