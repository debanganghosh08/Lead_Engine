"use strict";
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const el = (t, p = {}, ...kids) => { const e = document.createElement(t); for (const k in p) k in e && k !== "list" ? e[k] = p[k] : e.setAttribute(k, p[k]); e.append(...kids.filter(k => k != null)); return e; };
const CSSV = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const COL = { L0: CSSV("--l0"), L1: CSSV("--l1"), L2: CSSV("--l2"), L3: CSSV("--fit"), ink: CSSV("--ink"), line: CSSV("--line"), slate: CSSV("--slate"), paper: CSSV("--paper") };
const LEVEL = { L0: "Open data only", L1: "Website is live and theirs", L2: "Phone or email read on their site", L3: "Fits your request" };
const STOP = { "queue empty": "every website was asked", "page limit": "page limit reached", "time limit": "time limit reached" };
const calm = matchMedia("(prefers-reduced-motion:reduce)").matches;
const post = (u, b) => fetch(u, { method: "POST", headers: { "content-type": "application/json", "x-lead-engine": "1" }, body: JSON.stringify(b || {}) });
let run = null, mode = "find", timer = 0, shown = 100, lastTotal = -1, wasRunning = false;

/* ---------------------------------------------------------------- the request, read back before it starts */
let readT = 0, readSeq = 0;
function showMode(m) {
  mode = m; $("#mode").value = m;
  $$("#reading [data-for]").forEach(e => e.hidden = !e.dataset.for.split(" ").includes(m));
  $("#readingWords").textContent = { find: "I will look for", grow: "I will grow a graph of", jobs: "I will read the live jobs of", page: "I will read the rows on" }[m];
}
async function understand() {
  const text = $("#text").value, seq = ++readSeq;
  if (!text.trim()) { $("#reading").hidden = true; return null; }
  const u = await (await post("/api/understand", { text })).json();
  if (seq !== readSeq) return u;
  $("#reading").hidden = false; showMode(u.mode || "find");
  $("#niche").value = u.niche || ""; $("#city").value = u.city || ""; $("#url").value = u.url || ""; $("#limit").value = u.limit;
  problem(""); return u;
}
const problem = t => { $("#problem").textContent = t; $("#problem").hidden = !t; };
$("#text").addEventListener("input", () => { clearTimeout(readT); readT = setTimeout(understand, 220); });
$("#mode").addEventListener("change", e => showMode(e.target.value));
$("#ask").addEventListener("submit", async e => {
  e.preventDefault(); clearTimeout(readT);
  if ($("#reading").hidden) await understand();
  if (!$("#text").value.trim() && !$("#niche").value && !$("#url").value) return problem("Type what you want, for example: dentists in Kochi");
  $("#go").disabled = true;
  const r = await post("/api/runs", { mode, niche: $("#niche").value, city: $("#city").value, url: $("#url").value, limit: +String($("#limit").value).replace(/\D/g, "") || 100 });
  $("#go").disabled = false;
  const j = await r.json();
  if (!r.ok) return problem(j.detail || "The run did not start. Check the words above and press Start again.");
  problem(""); await listRuns(j.id); open(j.id);
});

/* ---------------------------------------------------------------- runs */
async function listRuns(sel) {
  const rs = await (await fetch("/api/runs")).json(), s = $("#runs");
  s.replaceChildren(el("option", { value: "" }, rs.length ? "Choose a run" : "None yet"),
    ...rs.map(r => el("option", { value: r.id }, (r.running ? "Running: " : "") + (r.niche ? r.niche + (r.city ? " in " + r.city : "") : (r.url || r.id).replace(/^https?:\/\//, "").slice(0, 40)) + ", " + new Date(r.at * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }))));
  if (sel) s.value = sel;
  return rs;
}
$("#runs").addEventListener("change", e => e.target.value && open(e.target.value));
$("#stop").addEventListener("click", async () => { await post(`/api/runs/${run}/stop`); $("#status").textContent = "Stopping"; tick(); });
function open(id) {
  run = id; shown = 100; lastTotal = -1; wasRunning = true; T.nodes.clear(); T.user = false; $("#empty").hidden = false;
  history.replaceState(null, "", "#" + id); clearTimeout(timer); tick();
}
const nf = n => Number(n || 0).toLocaleString("en-IN");
const dur = s => s < 60 ? `${Math.round(s)} s` : s < 3600 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min`;
async function tick() {
  clearTimeout(timer); if (!run) return;
  const id = run; let s;
  try { const r = await fetch(`/api/runs/${id}`); if (!r.ok) throw 0; s = await r.json(); } catch { $("#status").textContent = "The engine is not answering. Start it again with: lead_engine app"; timer = setTimeout(tick, 4000); return; }
  if (id !== run) return;
  const lead = s.mode === "find" || s.mode === "grow";
  $("#ladder").hidden = !lead; $("main").classList.toggle("plain", !lead);
  const c = s.counts || {}, at = k => ["L0", "L1", "L2", "L3"].slice(k).reduce((a, l) => a + (c[l] || 0), 0);
  $$("#ladder li").forEach(li => { const k = +li.dataset.l; li.firstElementChild.textContent = nf(k === 0 ? Math.max(s.sites || 0, at(0)) : at(k)); });
  $("#ladder li[data-l='0'] span").textContent = s.mode === "grow" ? "companies seen in the graph" : "found in open data";
  $("#status").textContent = s.running ? "Working" : s.stop_reason ? "Finished: " + (STOP[s.stop_reason] || s.stop_reason) : (at(0) || s.rows_total != null) ? "Finished" : "Stopped";
  $("#stop").hidden = !s.running;
  const st = (s.steps || []).at(-1), facts = [];
  if (lead) {
    facts.push(["Pages read", nf(s.pages)], ["Addresses asked", nf(s.requests)]);
    if (s.running && st) facts.push(["At the same time", nf(st.parallel)], ["Pages a minute", nf(Math.round(st.pages * 3))]);
    if (s.waiting) facts.push(["Pages waiting", nf(s.waiting)]);
    if (s.hubs != null) facts.push(["Hubs found", nf(s.hubs)]);
  } else facts.push(["How it was read", s.method || "Not read yet"], ["Rows", nf(s.rows_total)]);
  if (s.at) facts.push([s.running ? "Running for" : "Started", s.running ? dur(Date.now() / 1000 - s.at) : new Date(s.at * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })]);
  $("#facts").replaceChildren(...facts.flatMap(([a, b]) => [el("dt", {}, a), el("dd", {}, String(b))]));
  $("#log").textContent = (s.log || "") + (s.notes ? "\n" + [].concat(s.notes).join("\n") : "");
  curve(s); T.take(s.nodes || []);
  $("#empty").hidden = (s.nodes || []).length > 1;
  $("#empty").textContent = lead ? (s.running ? "Reading open data. The first companies appear in a few seconds." : "This run found no companies. Try another word for the kind of company, or a bigger place.")
    : s.running ? "Reading the page." : `${nf(s.rows_total)} rows. They are in the table below.`;
  const total = lead ? at(0) : (s.rows_total ?? 0);
  if (total !== lastTotal || wasRunning !== s.running) { lastTotal = total; await rows(); }
  if (wasRunning && !s.running) listRuns(run);
  wasRunning = s.running;
  timer = setTimeout(tick, s.running ? 1500 : 60000);
}

/* ---------------------------------------------------------------- yield curve */
function curve(s) {
  const pts = s.curve || [], box = $("#chartbox"); box.hidden = pts.length < 3; if (box.hidden) return;
  const NS = "http://www.w3.org/2000/svg", g = (t, a, txt) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (txt != null) e.textContent = txt; return e; };
  const W = 320, H = 120, L = 34, B = 20, xs = pts.map(p => p[0]), a = pts.map(p => p[1]), b = pts.map(p => p[2]);
  const mx = Math.max(...xs, 1), my = Math.max(...a, ...b, 1), X = v => L + (W - L - 6) * v / mx, Y = v => 8 + (H - B - 8) * (1 - v / my);
  const line = v => v.map((y, i) => `${i ? "L" : "M"}${X(xs[i]).toFixed(1)} ${Y(y).toFixed(1)}`).join("");
  $("#chart").replaceChildren(
    g("line", { x1: L, x2: W - 6, y1: Y(0), y2: Y(0), stroke: COL.line }), g("line", { x1: L, x2: W - 6, y1: Y(my), y2: Y(my), stroke: COL.line, "stroke-dasharray": "2 4" }),
    g("text", { x: L - 6, y: Y(my) + 4, "text-anchor": "end", "font-size": 11, fill: COL.slate }, nf(my)), g("text", { x: L - 6, y: Y(0) + 4, "text-anchor": "end", "font-size": 11, fill: COL.slate }, "0"),
    g("text", { x: W - 6, y: H - 4, "text-anchor": "end", "font-size": 11, fill: COL.slate }, s.curve_x === "requests" ? nf(mx) + " requests" : dur(mx)),
    ...(s.mode === "grow" ? [] : [g("path", { d: line(a), fill: "none", stroke: COL.L0, "stroke-width": 2 })]),
    g("path", { d: line(s.mode === "grow" ? a : b), fill: "none", stroke: COL.L2, "stroke-width": 2.5 }));
  $("#chartcap").textContent = s.mode === "grow" ? "New companies per 100 requests" : "Blue: companies with a phone or email. Grey: companies read.";
}

/* ---------------------------------------------------------------- the tree: rings are steps away from the seed */
const T = {
  nodes: new Map(), k: 1, x: 0, y: 0, user: false, cv: $("#tree"), rings: [], raf: 0,
  take(list) {
    if (!list.length) { this.nodes.clear(); this.draw(); return; }
    const kids = new Map(), by = new Map(list.map(n => [n.id, n])); let root = null;
    for (const n of list) { if (n.p == null || !by.has(n.p) || n.p === n.id) { root = root || n; if (n !== root) n.p = root.id; else continue; } (kids.get(n.p) || kids.set(n.p, []).get(n.p)).push(n); }
    const w = new Map(), seen = new Set(), size = n => { if (seen.has(n.id)) return 0; seen.add(n.id); const k = kids.get(n.id) || []; const s = k.length ? k.reduce((a, c) => a + size(c), 0) + .6 : 1; w.set(n.id, s); return s; };
    size(root);
    const perRing = []; const depth = (n, d) => { perRing[d] = (perRing[d] || 0) + 1; (kids.get(n.id) || []).forEach(c => w.has(c.id) && depth(c, d + 1)); }; depth(root, 0);
    this.rings = [0]; for (let d = 1; d < perRing.length; d++) this.rings[d] = Math.max(this.rings[d - 1] + 110, perRing[d] * 11 / (2 * Math.PI) / (perRing[d] > 60 ? 2.2 : 1));
    const next = new Map(), place = (n, a0, a1, d, i) => {
      const a = (a0 + a1) / 2, stagger = perRing[d] > 60 && !(kids.get(n.id) || []).length ? (i % 3 - 1) * 20 : 0, r = this.rings[d] + (d ? stagger : 0);
      const o = this.nodes.get(n.id), P = o || this.nodes.get(n.p) || next.get(n.p) || { x: 0, y: 0 };
      next.set(n.id, { ...n, tx: r * Math.cos(a), ty: r * Math.sin(a), x: calm ? r * Math.cos(a) : P.x, y: calm ? r * Math.sin(a) : P.y, d, n: (kids.get(n.id) || []).length, a });
      let s = a0; const W = (kids.get(n.id) || []).reduce((q, c) => q + (w.get(c.id) || 0), 0) || 1;
      (kids.get(n.id) || []).forEach((c, j) => { if (next.has(c.id)) return; const e = s + (a1 - a0) * (w.get(c.id) || 0) / W; place(c, s, e, d + 1, j); s = e; });
    };
    place(root, -Math.PI / 2, Math.PI * 1.5, 0, 0);
    this.nodes = next; if (!this.user) this.fit(); this.go();
  },
  fit() { const R = (this.rings.at(-1) || 60) + 60, b = this.cv.getBoundingClientRect(); this.goal = { k: Math.min(b.width, b.height) / (2 * R), x: 0, y: 0 }; if (calm || this.nodes.size < 3) Object.assign(this, this.goal); this.go(); },
  go() { if (!this.raf) this.raf = requestAnimationFrame(() => this.step()); },
  step() {
    this.raf = 0; let move = false;
    if (this.goal) { for (const q of ["k", "x", "y"]) { const d = this.goal[q] - this[q]; this[q] += d * .12; if (Math.abs(d) > .002 * (q === "k" ? 1 : 200)) move = true; } if (!move) { Object.assign(this, this.goal); this.goal = null; } }
    for (const n of this.nodes.values()) { const dx = n.tx - n.x, dy = n.ty - n.y; if (dx * dx + dy * dy > .3) { n.x += dx * .13; n.y += dy * .13; move = true; } }
    this.draw(); if (move) this.go();
  },
  draw() {
    const cv = this.cv, b = cv.getBoundingClientRect(), r = devicePixelRatio || 1; if (cv.width !== Math.round(b.width * r)) cv.width = b.width * r; if (cv.height !== Math.round(b.height * r)) cv.height = b.height * r;
    const c = cv.getContext("2d"); c.setTransform(r, 0, 0, r, 0, 0); c.clearRect(0, 0, b.width, b.height);
    const k = this.k, ox = b.width / 2 + this.x, oy = b.height / 2 + this.y, rings = this.nodes.size > 1 ? this.rings : [0, 70, 140, 210, 280];
    c.lineWidth = 1; for (let i = 1; i < rings.length + (this.nodes.size > 1 ? 1 : 0); i++) {        /* growth rings, a little uneven like wood */
      const R = (rings[i] ?? rings.at(-1) + 90) * (this.nodes.size > 1 ? k : 1); c.strokeStyle = "rgba(111,163,199,.35)"; c.beginPath();
      for (let a = 0; a <= 72; a++) { const t = a / 72 * Math.PI * 2, q = R * (1 + .012 * Math.sin(3 * t + i) + .008 * Math.sin(7 * t + i * 2)); c[a ? "lineTo" : "moveTo"](ox + q * Math.cos(t), oy + q * Math.sin(t)); } c.stroke();
    }
    if (!this.nodes.size) return;
    c.lineCap = "round";
    for (const n of this.nodes.values()) { const p = this.nodes.get(n.p); if (!p) continue;
      c.strokeStyle = n.v === "L3" ? "rgba(229,154,0,.55)" : n.v === "L2" ? "rgba(31,106,165,.45)" : "rgba(82,105,123,.28)"; c.lineWidth = Math.max(.6, Math.min(7, .7 + Math.sqrt(n.n) * .7) * Math.min(1, k * 1.4));
      const mx = p.x + (n.x - p.x) * .5, my = p.y + (n.y - p.y) * .5, pr = Math.hypot(mx, my) || 1, bow = Math.hypot(p.x, p.y) < 1 ? 1 : (Math.hypot(p.x, p.y) + Math.hypot(n.x, n.y)) / 2 / pr;
      c.beginPath(); c.moveTo(ox + p.x * k, oy + p.y * k); c.quadraticCurveTo(ox + mx * bow * k, oy + my * bow * k, ox + n.x * k, oy + n.y * k); c.stroke(); }
    for (const n of this.nodes.values()) { const X = ox + n.x * k, Y = oy + n.y * k, s = this.size(n); c.beginPath(); c.arc(X, Y, s, 0, 7);
      if (n.k === "company") { c.fillStyle = n.v ? COL[n.v] : COL.paper; c.fill(); if (!n.v) { c.strokeStyle = COL.L0; c.lineWidth = 1.2; c.stroke(); } }
      else if (n.k === "hub") { c.fillStyle = COL.paper; c.fill(); c.strokeStyle = COL.ink; c.lineWidth = 2.5; c.stroke(); }
      else { c.fillStyle = n.k === "seed" ? COL.ink : COL.L1; c.fill(); } }
    c.font = `600 13px ${CSSV("--face")}`; c.fillStyle = COL.ink; c.textBaseline = "middle"; c.strokeStyle = COL.paper; c.lineWidth = 4; c.lineJoin = "round";
    const tags = [...this.nodes.values()].filter(n => n.k !== "company" || k > 1.6).sort((a, b) => (b.k === "seed") - (a.k === "seed") || b.n - a.n), put = [];
    for (const n of tags.slice(0, 90)) { const X = ox + n.x * k, Y = oy + n.y * k, t = (n.l || "").slice(0, 34), w = c.measureText(t).width, left = n.k !== "seed" && Math.cos(n.a) < 0, x = left ? X - w - this.size(n) - 5 : X + this.size(n) + 5;
      if (X < -50 || X > b.width + 50 || Y < 0 || Y > b.height || put.some(q => x < q[2] && x + w > q[0] && Math.abs(Y - q[1]) < 16)) continue; put.push([x, Y, x + w]); c.strokeText(t, x, Y); c.fillText(t, x, Y); }
  },
  size(n) { return n.k === "seed" ? 9 : n.k === "company" ? Math.max(2.4, Math.min(6.5, 5.5 * Math.sqrt(this.k))) + (n.v === "L3" ? 1 : 0) : Math.min(12, 4.5 + Math.sqrt(n.n) * .6); },
  at(X, Y) { const b = this.cv.getBoundingClientRect(), ox = b.width / 2 + this.x, oy = b.height / 2 + this.y; let best = null, bd = 196; for (const n of this.nodes.values()) { const d = (ox + n.x * this.k - X) ** 2 + (oy + n.y * this.k - Y) ** 2; if (d < bd) { bd = d; best = n; } } return best; },
  zoom(f, X = 0, Y = 0) { this.goal = null; this.user = true; const k = Math.max(.05, Math.min(8, this.k * f)); this.x = X - (X - this.x) * k / this.k; this.y = Y - (Y - this.y) * k / this.k; this.k = k; this.draw(); }
};
{ const cv = T.cv, ps = new Map(); let moved = 0, pinch = 0;
  const pos = e => { const b = cv.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  cv.addEventListener("pointerdown", e => { cv.setPointerCapture(e.pointerId); ps.set(e.pointerId, pos(e)); moved = 0; });
  cv.addEventListener("pointermove", e => { const p = pos(e), o = ps.get(e.pointerId), tip = $("#tip");
    if (o) { if (ps.size === 1) { T.goal = null; T.x += p[0] - o[0]; T.y += p[1] - o[1]; moved += Math.abs(p[0] - o[0]) + Math.abs(p[1] - o[1]); if (moved > 4) T.user = true; T.draw(); }
      ps.set(e.pointerId, p); if (ps.size === 2) { const [a, b] = [...ps.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]); if (pinch) T.zoom(d / pinch); pinch = d; } tip.hidden = true; return; }
    const n = T.at(...p); tip.hidden = !n; if (n) { tip.textContent = n.l + (n.k === "company" ? ". " + (n.v ? LEVEL[n.v] : "Waiting") : n.n ? `. ${nf(n.n)} companies` : ""); const w = cv.clientWidth; tip.style.left = Math.min(p[0] + 14, w - 290 > 0 ? w - 290 : 4) + "px"; tip.style.top = p[1] + 14 + "px"; } });
  const up = e => { ps.delete(e.pointerId); pinch = 0; if (moved < 4 && e.type === "pointerup") { const n = T.at(...pos(e)); if (n && n.k === "company") { $("#q").value = n.l; rows(); $("#results").scrollIntoView({ behavior: calm ? "auto" : "smooth" }); } } };
  cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up); cv.addEventListener("pointerleave", () => $("#tip").hidden = true);
  cv.addEventListener("wheel", e => { e.preventDefault(); const p = pos(e); T.zoom(Math.exp(-e.deltaY * .0014), p[0] - cv.clientWidth / 2, p[1] - cv.clientHeight / 2); }, { passive: false });
  cv.addEventListener("keydown", e => { const m = { ArrowLeft: [40, 0], ArrowRight: [-40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] }[e.key]; if (m) { e.preventDefault(); T.user = true; T.goal = null; T.x += m[0]; T.y += m[1]; T.draw(); } else if (e.key === "+") T.zoom(1.25); else if (e.key === "-") T.zoom(.8); });
  $("#zin").onclick = () => T.zoom(1.3); $("#zout").onclick = () => T.zoom(1 / 1.3); $("#zfit").onclick = () => { T.user = false; T.fit(); };
  new ResizeObserver(() => { if (!T.user) T.fit(); T.draw(); }).observe(cv); }

/* ---------------------------------------------------------------- table, filters, export */
const query = () => new URLSearchParams({ q: $("#q").value, city: $("#fcity").value, level: $("#flevel").value, phone: $("#fphone").checked, email: $("#femail").checked, mobiles: !$("#fmob").checked });
const link = u => /^https?:\/\//.test(u || "") ? el("a", { href: u, target: "_blank", rel: "noopener noreferrer", onclick: e => e.stopPropagation() }, u.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "").slice(0, 48)) : null;
const day = v => typeof v === "string" && /^20\d\d-\d\d-\d\dT\d\d:\d\d/.test(v) ? new Date(v).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "";
const words = s => (s || "").replace(/_/g, " ");
let seqR = 0;
async function rows() {
  if (!run) return; const seq = ++seqR, r = await fetch(`/api/runs/${run}/rows?${query()}&n=${shown}`); if (!r.ok || seq !== seqR) return; const d = await r.json(), lead = d.columns.includes("level");
  $("#results").hidden = false; $$("[data-lead]").forEach(e => e.hidden = !lead); $(".tablewrap").classList.toggle("lead", lead);
  $("#count").textContent = lead ? (d.total === 1 ? "1 company" : nf(d.total) + " companies") : nf(d.total) + " rows"; $("#more").hidden = d.total <= d.rows.length;
  const cols = lead ? ["Company", "Phone", "Email", "Place", "Why it is here"] : d.columns.filter(c => !c.startsWith("_")).slice(0, 8);
  $("#thead").replaceChildren(el("tr", {}, ...cols.map(c => el("th", { scope: "col" }, lead ? c : words(c)))));
  $("#tbody").replaceChildren(...d.rows.map(x => { const show = () => card(x, d.columns, lead);
    if (!lead) return el("tr", { onclick: show }, ...cols.map(c => el("td", {}, link(x[c]) || day(x[c]) || String(typeof x[c] === "object" && x[c] ? JSON.stringify(x[c]) : x[c] ?? "").slice(0, 220))));
    const dot = el("i", { className: "lv", title: LEVEL[x.level] }); dot.style.background = COL[x.level];
    return el("tr", { onclick: show }, el("td", { className: "co" }, el("div", { className: "who" }, dot, el("button", { className: "nm", type: "button" }, x.name || "No name")), el("small", {}, link(x.website))),
      el("td", { className: "nw" }, x.phone || "", x.phone ? el("small", {}, words(x.phone_type)) : null), el("td", { className: "em", title: x.email || "" }, x.email || ""),
      el("td", {}, [x.city, x.postcode].filter(Boolean).join(" ")), el("td", {}, LEVEL[x.level], el("small", {}, x.why || ""))); }));
}
function card(x, columns, lead) {
  const dl = el("dl"), add = (k, v) => v == null || v === "" || dl.append(el("dt", {}, k), el("dd", {}, ...[].concat(v)));
  const from = (u, t) => u ? [" from ", link(u), t ? ", seen " + new Date(t).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : ""] : [];
  if (lead) { add("Website", link(x.website)); if (x.phone) add("Phone", [`${x.phone} (${words(x.phone_type)})`, ...from(x.phone_source, x.phone_seen)]); add("More phones", x.more_phones);
    if (x.email) add("Email", [x.email, ...from(x.email_source, x.email_seen)]); add("More emails", x.more_emails); add("Address", [x.address, x.city, x.postcode].filter(Boolean).join(", ")); add("Kind", words(x.category));
    add("Careers page", link(x.careers_url)); add("Contact page", link(x.contact_url)); add("About", x.about); add("Level", LEVEL[x.level]); add("Why", x.why); add("Found by", x.found_by); add("First source", [x.source, x.licence].filter(Boolean).join(", licence ")); }
  else columns.forEach(c => add(words(c.replace(/^_/, "")), link(x[c]) || (x[c] == null ? "" : typeof x[c] === "object" ? JSON.stringify(x[c]) : String(x[c]))));
  $("#cardbody").replaceChildren(el("h3", {}, lead ? x.name : String(x.title || x.name || "Row")), dl); $("#card").showModal();
}
$("#cardx").onclick = () => $("#card").close(); $("#card").addEventListener("click", e => e.target === $("#card") && $("#card").close());
let qT = 0; for (const s of ["#q", "#fcity", "#flevel", "#fphone", "#femail", "#fmob"]) $(s).addEventListener("input", () => { clearTimeout(qT); qT = setTimeout(rows, 180); });
$("#more").onclick = () => { shown += 200; rows(); };
$$(".save button").forEach(b => b.onclick = () => { location.href = `/api/runs/${run}/export.${b.dataset.x}?${query()}`; });

listRuns().then(rs => { const h = location.hash.slice(1); const r = rs.find(x => x.id === h) || rs.find(x => x.running); if (r) { $("#runs").value = r.id; open(r.id); } });
T.fit();
