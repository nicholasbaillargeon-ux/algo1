/* Signal Desk — client. Vanilla JS + TradingView Lightweight Charts v4. All API paths are relative so the
   app works mounted under a prefix (e.g. behind combined-showcase's nginx). */
"use strict";
const $ = (id) => document.getElementById(id);
const LW = window.LightweightCharts;
const C = {
  s1: "#338ced", s2: "#e76624", s3: "#00a888", s4: "#d28e05", s5: "#e24d8b", s6: "#0aac23", s7: "#9887ef", s8: "#eb6263",
  pos: "#338ced", neg: "#eb6263", mid: "#383838", text: "#e8ebf1", text2: "#94a0b2", muted: "#5f6b7d",
  line: "#222a37", line2: "#2c3545", surface: "#11151c", surface2: "#161b24", warn: "#fbb315", good: "#0aac23",
};
const ICON = {
  lock: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#7cb8f7" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>',
  warn: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#fbb315" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17h.01"/></svg>',
};
const CATS = [C.s1, C.s2, C.s3, C.s4, C.s5, C.s6, C.s7, C.s8];
const CLASS_ORDER = ["US Equity", "Factor", "Intl Equity", "Sector", "Rates", "Credit", "Commodity", "Real Estate"];
const PARAM_KEYS = ["w_trend", "w_revert", "w_rank", "top_n", "threshold", "target_vol", "max_weight", "max_gross", "band", "cost_bps", "holdout_months"];

// ------------------------------------------------------------------ formatting
const pct = (x, d = 1) => (x == null || !isFinite(x) ? "—" : (x * 100).toFixed(d) + "%");
const spct = (x, d = 1) => (x == null || !isFinite(x) ? "—" : (x > 0 ? "+" : "") + (x * 100).toFixed(d) + "%");
const num = (x, d = 2) => (x == null || !isFinite(x) ? "—" : Number(x).toFixed(d));
const usd = (x, d = 0) => (x == null || !isFinite(x) ? "—" : (x < 0 ? "−$" : "$") + Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
const cls = (x) => (x > 0 ? "pos" : x < 0 ? "neg" : "");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtFact = (f) => (f.fmt === "pct" ? spct(f.value, 2) : typeof f.value === "number" ? num(f.value, Math.abs(f.value) >= 100 ? 1 : 3) : esc(f.value));

function hex2rgb(h) { const n = parseInt(h.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
function mix(a, b, t) { const A = hex2rgb(a), B = hex2rgb(b); return `rgb(${A.map((v, i) => Math.round(v + (B[i] - v) * t)).join(",")})`; }
/** diverging: gray midpoint -> blue (positive) / red (negative) */
function divColor(v, maxAbs) {
  if (v == null || !isFinite(v)) return C.surface2;
  const t = Math.min(Math.abs(v) / (maxAbs || 1), 1) ** 0.75;
  return mix(C.mid, v >= 0 ? C.pos : C.neg, t);
}

// ------------------------------------------------------------------ infra
async function api(path, body, method) {
  const opt = body !== undefined ? { method: method || "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const r = await fetch(path, opt);
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail || m; } catch (_) {} throw new Error(m); }
  return r.json();
}
function toast(msg, kind = "") {
  const d = document.createElement("div"); d.className = "toast " + kind; d.innerHTML = msg; $("toast").appendChild(d);
  setTimeout(() => d.remove(), kind === "err" ? 7000 : 3800);
}
const tipEl = $("tip");
function showTip(html, x, y) {
  tipEl.innerHTML = html; tipEl.classList.add("on");
  const r = tipEl.getBoundingClientRect();
  let left = x + 14, top = y + 14;
  if (left + r.width > innerWidth - 8) left = x - r.width - 14;
  if (top + r.height > innerHeight - 8) top = y - r.height - 14;
  tipEl.style.left = left + "px"; tipEl.style.top = top + "px";
}
const hideTip = () => tipEl.classList.remove("on");
document.addEventListener("mousemove", (e) => {
  const t = e.target.closest?.("[data-tip]");
  if (t) showTip(t.getAttribute("data-tip"), e.clientX, e.clientY);
  else if (!e.target.closest?.("[data-tip-own]")) hideTip();
});

// ------------------------------------------------------------------ state
const S = {
  meta: null, params: {}, bt: null, sig: null, unseal: false, multipliers: {}, view: "strategy",
  charts: {}, lastDebate: null, rerender: {},
};
const saved = JSON.parse(localStorage.getItem("sd.params") || "null");
S.multipliers = JSON.parse(localStorage.getItem("sd.mult") || "{}");

function chartBase(el, extra = {}) {
  return LW.createChart(el, Object.assign({
    autoSize: true,
    layout: { attributionLogo: false, background: { type: "solid", color: "transparent" }, textColor: C.text2, fontFamily: "JetBrains Mono, SF Mono, ui-monospace, Menlo, monospace", fontSize: 11 },
    grid: { vertLines: { color: "rgba(34,42,55,.45)" }, horzLines: { color: "rgba(34,42,55,.45)" } },
    rightPriceScale: { borderColor: C.line },
    timeScale: { borderColor: C.line, rightOffset: 2, minBarSpacing: 0.02 },
    crosshair: { mode: 0, vertLine: { color: "#5f6b7d", width: 1, style: 3, labelBackgroundColor: "#1c2230" }, horzLine: { color: "#5f6b7d", width: 1, style: 3, labelBackgroundColor: "#1c2230" } },
    handleScroll: { mouseWheel: false, pressedMouseMove: true }, handleScale: { mouseWheel: true, pinch: true },
  }, extra));
}

// ------------------------------------------------------------------ tabs
function setView(v) {
  S.view = v;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.v === v));
  document.querySelectorAll(".view").forEach((s) => s.classList.toggle("active", s.id === "view-" + v));
  history.replaceState(null, "", "#" + v);
  requestAnimationFrame(() => (S.rerender[v] || []).forEach((f) => f()));
  if (v === "signals" && !S.sig) loadSignals();
  if (v === "chart" && !S.chartSym) loadChart($("chart-sym").value || "SPY");
  if (v === "paper") loadPaper();
  if (v === "risk") { loadCorr(); }
  if (v === "agents") loadHistory();
}
$("tabs").addEventListener("click", (e) => { const b = e.target.closest(".tab"); if (b) setView(b.dataset.v); });
document.addEventListener("keydown", (e) => {
  if (e.target.matches("input,select,textarea")) return;
  const views = ["strategy", "signals", "chart", "agents", "paper", "risk", "toolbox"];
  if (e.key >= "1" && e.key <= "7") setView(views[+e.key - 1]);
  if (e.key.toLowerCase() === "r" && !e.metaKey && !e.ctrlKey) runBacktest();
});
let resizeT; addEventListener("resize", () => { clearTimeout(resizeT); resizeT = setTimeout(() => (S.rerender[S.view] || []).forEach((f) => f()), 120); });
function onShow(view, fn) { (S.rerender[view] = S.rerender[view] || []).push(fn); }

// ------------------------------------------------------------------ rail (params)
const FMT = {
  w_trend: (v) => num(v, 2), w_revert: (v) => num(v, 2), w_rank: (v) => num(v, 2), top_n: (v) => v, threshold: (v) => num(v, 2),
  target_vol: (v) => pct(v, 0), max_weight: (v) => pct(v, 0), max_gross: (v) => num(v, 1) + "×", band: (v) => pct(v, 1),
  cost_bps: (v) => v + " bps", holdout_months: (v) => v + " mo", rebalance_days: (v) => v + (v == 1 ? " day" : " days"),
};
function paintRail() {
  PARAM_KEYS.forEach((k) => { $(k).value = S.params[k]; $("v-" + k).textContent = FMT[k](S.params[k]); });
  $("v-rebalance_days").textContent = FMT.rebalance_days(S.params.rebalance_days);
  document.querySelectorAll("#seg-rebal button").forEach((b) => b.classList.toggle("on", +b.dataset.v === S.params.rebalance_days));
  const w = [S.params.w_trend, S.params.w_revert, S.params.w_rank], tot = w.reduce((a, b) => a + b, 0) || 1;
  const names = ["Trend", "Revert", "Rank"];
  $("mixbar").innerHTML = w.map((x, i) => `<span style="flex-grow:${x / tot};background:${CATS[i]}" data-tip="${names[i]} ${pct(x / tot, 0)} of the composite"></span>`).join("");
  $("mixlegend").innerHTML = names.map((n, i) => `<span><i style="background:${CATS[i]}"></i>${n} ${pct(w[i] / tot, 0)}</span>`).join("");
  const uni = S.params.universe || [];
  const groups = {};
  S.meta.available.forEach((s) => (groups[S.meta.universe[s]] = groups[S.meta.universe[s]] || []).push(s));
  $("universe").innerHTML = CLASS_ORDER.filter((g) => groups[g]).map((g) => `<div class="chip-group"><div class="lbl">${g}</div><div class="chips">${groups[g]
    .map((s) => `<span class="chip ${uni.length && !uni.includes(s) ? "off" : ""}" data-s="${s}">${s}</span>`).join("")}</div></div>`).join("");
}
function markDirty() { $("run").classList.add("primary"); $("run-note").textContent = "Parameters changed — run to see the effect (logged as a new trial)."; localStorage.setItem("sd.params", JSON.stringify(S.params)); }
PARAM_KEYS.forEach((k) => $(k).addEventListener("input", (e) => { S.params[k] = k === "top_n" || k === "holdout_months" || k === "cost_bps" ? +e.target.value : parseFloat(e.target.value); paintRail(); markDirty(); }));
$("seg-rebal").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; S.params.rebalance_days = +b.dataset.v; paintRail(); markDirty(); });
$("universe").addEventListener("click", (e) => {
  const c = e.target.closest(".chip"); if (!c) return;
  let u = S.params.universe && S.params.universe.length ? [...S.params.universe] : [...S.meta.available];
  u = u.includes(c.dataset.s) ? u.filter((x) => x !== c.dataset.s) : [...u, c.dataset.s];
  if (u.length < 3) return toast("Keep at least three ETFs in the universe.", "warn");
  S.params.universe = u.length === S.meta.available.length ? [] : u; paintRail(); markDirty();
});
$("run").addEventListener("click", () => runBacktest());
$("reset-params").addEventListener("click", () => { S.params = structuredClone(S.meta.defaults); paintRail(); markDirty(); runBacktest(); });

// ------------------------------------------------------------------ backtest
async function runBacktest() {
  const btn = $("run"); btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> Running…`;
  try {
    const bt = await api("api/backtest", { params: S.params, unseal: S.unseal });
    S.bt = bt; S.sig = null; S.chartSym = null;
    renderStrategy(); renderRisk(); refreshPills();
    $("run-note").textContent = `Trial logged · ${bt.dsr.trials} distinct configs tried so far.`;
    if (S.view === "signals") loadSignals();
    if (S.view === "chart") loadChart($("chart-sym").value);
  } catch (e) { toast("Backtest failed: " + esc(e.message), "err"); }
  btn.disabled = false; btn.innerHTML = `<span>▶</span> Run backtest <span class="kbd" style="color:#dfe9f7;border-color:#5ea6f3">R</span>`;
}

function renderStrategy() {
  const bt = S.bt, m = bt.metrics.is, o = bt.metrics.oos, b = bt.metrics.bench_is, d = bt.dsr;
  // banner
  const isYears = (new Date(bt.boundary) - new Date(bt.start)) / 3.156e10, hoYears = (new Date(bt.end) - new Date(bt.boundary)) / 3.156e10;
  const tl = `<div class="timeline" data-tip="In-sample ${bt.start} → ${bt.boundary}<br>Holdout ${bt.boundary} → ${bt.end}"><div class="ho" style="width:${(100 * hoYears) / (isYears + hoYears)}%"></div></div>`;
  $("banner").className = "banner" + (bt.sealed ? "" : " unsealed");
  $("banner").innerHTML = bt.sealed
    ? `<div class="ic">${ICON.lock}</div><div><div class="t">Holdout sealed · ${bt.params.holdout_months} months hidden</div><div class="s">You are tuning on ${bt.start} → ${bt.boundary}. The tail stays out of every chart and metric until you unseal it.</div>${tl}</div>
       <div class="right"><span class="dim" style="font-size:11.5px">${bt.peeks} peek${bt.peeks === 1 ? "" : "s"} this session</span><button class="btn sm" id="unseal">Unseal holdout</button></div>`
    : `<div class="ic">${ICON.warn}</div><div><div class="t">Holdout unsealed · ${bt.my_peeks} peek${bt.my_peeks === 1 ? "" : "s"} at this config, ${bt.peeks} total</div><div class="s">Anything you tune after seeing ${bt.boundary} → ${bt.end} turns the holdout into in-sample. Change parameters and it no longer measures anything.</div>${tl}</div>
       <div class="right"><button class="btn sm" id="reseal">Re-seal</button></div>`;
  $("unseal")?.addEventListener("click", () => {
    if (!confirm(`Unseal the ${bt.params.holdout_months}-month holdout?\n\nThis peek gets logged. Once you've looked, any further tuning is fitted to the holdout too, so it stops being out-of-sample evidence.`)) return;
    S.unseal = true; runBacktest();
  });
  $("reseal")?.addEventListener("click", () => { S.unseal = false; runBacktest(); });

  const oosLine = (k, f) => (o ? `<div class="oos" data-tip="Out-of-sample (holdout) value">holdout ${f(o[k])}</div>` : "");
  const dsrPct = d.dsr;
  const dsrColor = dsrPct >= 0.95 ? C.good : dsrPct >= 0.8 ? C.warn : C.neg;
  const tiles = [
    { l: "CAGR", v: spct(m.cagr), s: `SPY ${spct(b.SPY?.cagr)} · 60/40 ${spct(b["60/40"]?.cagr)}`, o: oosLine("cagr", spct) },
    { l: "Sharpe", v: num(m.sharpe), s: `SPY ${num(b.SPY?.sharpe)} · 60/40 ${num(b["60/40"]?.sharpe)}`, o: oosLine("sharpe", num), hero: 1, tip: "Annualized, rf = 0, in-sample" },
    { l: "Deflated Sharpe", v: pct(dsrPct, 1), s: `${d.trials} trials · SR* ${num(d.sr_star_ann)}`, meter: dsrPct, mc: dsrColor,
      tip: `Probability the true Sharpe beats the best you'd expect from ${d.trials} tries of pure luck (Bailey & López de Prado). PSR vs 0: ${pct(d.psr, 1)}. ≥95% is the usual bar.` },
    { l: "Max drawdown", v: pct(m.max_dd), s: `SPY ${pct(b.SPY?.max_dd)} · 60/40 ${pct(b["60/40"]?.max_dd)}`, o: oosLine("max_dd", pct) },
    { l: "Volatility", v: pct(m.vol), s: `target ${pct(bt.params.target_vol, 0)}`, o: oosLine("vol", pct) },
    { l: "Turnover / yr", v: num(m.turnover, 1) + "×", s: `${bt.params.cost_bps} bps/side → ${pct(m.turnover * 2 * bt.params.cost_bps / 1e4, 2)}/yr drag`, tip: "One-way turnover: sum of |trades| / 2 per year" },
    { l: "Avg gross", v: pct(m.gross, 0), s: `hit rate ${pct(m.hit_rate, 1)} days up` },
  ];
  $("kpis").innerHTML = tiles.map((t) => `<div class="kpi ${t.hero ? "hero" : ""}"><div class="l">${t.l}${t.tip ? ` <span class="info" data-tip="${esc(t.tip)}">i</span>` : ""}</div>
    <div class="v">${t.v}</div>${t.meter != null ? `<div class="meter"><span style="width:${Math.max(2, t.meter * 100)}%;background:${t.mc}"></span></div>` : ""}<div class="s">${t.s}</div>${t.o || ""}</div>`).join("");

  drawEquity(); drawRollingSharpe(); drawAlloc(); drawHeat();
}

function drawEquity() {
  const bt = S.bt;
  if (!S.charts.eq) {
    const ch = chartBase($("c-equity"), { rightPriceScale: { borderColor: C.line, mode: 1 } });
    const shade = ch.addHistogramSeries({ priceScaleId: "shade", color: "rgba(251,179,21,.07)", priceLineVisible: false, lastValueVisible: false });
    ch.priceScale("shade").applyOptions({ scaleMargins: { top: 0, bottom: 0 }, visible: false });
    const mk = (color, w) => ch.addLineSeries({ color, lineWidth: w, priceLineVisible: false, lastValueVisible: true, crosshairMarkerRadius: 4, crosshairMarkerBorderColor: C.surface, crosshairMarkerBorderWidth: 2 });
    const s = { strat: mk(C.s1, 2), spy: mk(C.s2, 2), sixty: mk(C.s3, 2) };
    S.charts.eq = { ch, shade, s };
    ch.subscribeCrosshairMove((p) => eqLegend(p));
    $("logscale").addEventListener("change", (e) => ch.priceScale("right").applyOptions({ mode: e.target.checked ? 1 : 0 }));
  }
  const { ch, shade, s } = S.charts.eq;
  s.strat.setData(bt.equity); s.spy.setData(bt.bench.SPY || []); s.sixty.setData(bt.bench["60/40"] || []);
  shade.setData(bt.sealed ? [] : bt.equity.filter((p) => p.time >= bt.boundary).map((p) => ({ time: p.time, value: 1 })));
  s.strat.setMarkers(bt.sealed ? [] : [{ time: bt.equity.find((p) => p.time >= bt.boundary).time, position: "aboveBar", color: C.warn, shape: "arrowDown", text: "holdout" }]);
  ch.timeScale().fitContent();
  $("eq-sub").textContent = `Growth of $1 · ${bt.start} → ${bt.sealed ? bt.boundary : bt.end} · net of ${bt.params.cost_bps} bps/side · decide at close, fill next open · cash earns 0`;
  eqLegend(null);
}
function eqLegend(p) {
  const bt = S.bt, { s } = S.charts.eq;
  const val = (ser, arr) => { const d = p && p.seriesData && p.seriesData.get(ser); return d ? d.value : arr.length ? arr[arr.length - 1].value : null; };
  const items = [["Strategy", C.s1, val(s.strat, bt.equity)], ["SPY", C.s2, val(s.spy, bt.bench.SPY || [])], ["60/40", C.s3, val(s.sixty, bt.bench["60/40"] || [])]];
  $("eq-legend").innerHTML = items.map(([n, c, v]) => `<span><span class="sw" style="background:${c}"></span>${n}<span class="val">${v == null ? "—" : "$" + num(v, 2)}</span></span>`).join("")
    + `<span class="dim" style="margin-left:auto;font-family:var(--mono)">${p && p.time ? p.time : "latest"}</span>`;
}

function drawRollingSharpe() {
  if (!S.charts.rs) {
    const ch = chartBase($("c-rsharpe"));
    const s = ch.addBaselineSeries({ baseValue: { type: "price", price: 0 }, topLineColor: C.pos, topFillColor1: "rgba(51,140,237,.28)", topFillColor2: "rgba(51,140,237,.02)",
      bottomLineColor: C.neg, bottomFillColor1: "rgba(235,98,99,.02)", bottomFillColor2: "rgba(235,98,99,.28)", lineWidth: 2, priceLineVisible: false });
    S.charts.rs = { ch, s };
    ch.subscribeCrosshairMove((p) => { const d = p.seriesData && p.seriesData.get(s); $("rs-read").textContent = d ? `${p.time} · Sharpe ${num(d.value)}` : ""; });
  }
  S.charts.rs.s.setData(S.bt.rolling_sharpe); S.charts.rs.ch.timeScale().fitContent();
}

function drawAlloc() {
  const a = S.bt.alloc, el = $("c-alloc");
  const W = el.clientWidth, H = el.clientHeight; if (!W) return;
  const classes = CLASS_ORDER.filter((c) => a.classes.includes(c)).concat(a.classes.filter((c) => !CLASS_ORDER.includes(c)));
  const ci = classes.map((c) => a.classes.indexOf(c));
  const n = a.dates.length, pad = { l: 34, r: 6, t: 6, b: 18 };
  const x = (i) => pad.l + (i / Math.max(n - 1, 1)) * (W - pad.l - pad.r);
  const ymax = Math.max(1, ...a.values.map((r) => r.reduce((s, v) => s + v, 0)));
  const y = (v) => pad.t + (1 - v / ymax) * (H - pad.t - pad.b);
  let paths = "", base = new Array(n).fill(0);
  classes.forEach((c, k) => {
    const top = base.map((b0, i) => b0 + (a.values[i][ci[k]] || 0));
    let d = `M${x(0)},${y(top[0])}`;
    for (let i = 1; i < n; i++) d += `L${x(i)},${y(top[i])}`;
    for (let i = n - 1; i >= 0; i--) d += `L${x(i)},${y(base[i])}`;
    paths += `<path d="${d}Z" fill="${CATS[k % 8]}" fill-opacity=".85" stroke="${C.surface}" stroke-width=".6"/>`;
    base = top;
  });
  const ticks = [0, 0.25, 0.5, 0.75, 1].filter((t) => t <= ymax).map((t) => `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(t)}" y2="${y(t)}" stroke="${C.line}" stroke-dasharray="2 3"/><text x="${pad.l - 5}" y="${y(t) + 3}" fill="${C.muted}" font-size="10" text-anchor="end" font-family="var(--mono)">${t * 100}%</text>`).join("");
  const yrs = []; let last = "";
  a.dates.forEach((dt, i) => { const yy = dt.slice(0, 4); if (yy !== last && i > 0) { yrs.push(`<text x="${x(i)}" y="${H - 4}" fill="${C.muted}" font-size="10" font-family="var(--mono)" text-anchor="middle">${yy}</text>`); } last = yy; });
  el.innerHTML = `<svg width="${W}" height="${H}" data-tip-own="1">${ticks}${paths}${yrs.filter((_, i, arr) => arr.length < 12 || i % 2 === 0).join("")}<line id="al-guide" y1="${pad.t}" y2="${H - pad.b}" stroke="${C.text2}" stroke-width="1" opacity="0"/><rect x="${pad.l}" y="0" width="${W - pad.l - pad.r}" height="${H}" fill="transparent" id="al-hit"/></svg>`;
  $("alloc-legend").innerHTML = classes.map((c, k) => `<span><span class="sw" style="background:${CATS[k % 8]};height:8px;width:8px;border-radius:2px"></span>${c}</span>`).join("");
  const hit = $("al-hit"), guide = $("al-guide");
  hit.addEventListener("mousemove", (e) => {
    const r = hit.getBoundingClientRect(), i = Math.round(((e.clientX - r.left) / r.width) * (n - 1));
    guide.setAttribute("x1", x(i)); guide.setAttribute("x2", x(i)); guide.setAttribute("opacity", ".6");
    const row = a.values[i], tot = row.reduce((s, v) => s + v, 0);
    showTip(`<div class="t">${a.dates[i].slice(0, 7)} average</div>` + classes.map((c, k) => row[ci[k]] > 0.001 ? `<div><span style="color:${CATS[k % 8]}">■</span> ${c} <b style="float:right;margin-left:14px">${pct(row[ci[k]], 1)}</b></div>` : "").join("") + `<div class="dim">cash ${pct(Math.max(0, 1 - tot), 1)}</div>`, e.clientX, e.clientY);
  });
  hit.addEventListener("mouseleave", () => { guide.setAttribute("opacity", "0"); hideTip(); });
}
onShow("strategy", () => S.bt && drawAlloc());
// Charts first sized inside a hidden tab have zero width: refit them whenever their tab is shown.
const refit = (...ks) => () => ks.forEach((k) => S.charts[k] && S.charts[k].ch.timeScale().fitContent());
onShow("strategy", refit("eq", "rs"));
onShow("risk", refit("dd"));

function drawHeat() {
  const rows = S.bt.monthly; if (!rows.length) return;
  const by = {}; rows.forEach((r) => ((by[r.y] = by[r.y] || {})[r.m] = r.r));
  const years = Object.keys(by).map(Number).sort();
  const maxAbs = Math.max(0.02, ...rows.map((r) => Math.abs(r.r))) * 0.7;
  const mn = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  let h = `<div class="heat" style="grid-template-columns:46px repeat(12,1fr) 8px 64px"><div></div>${mn.map((m) => `<div class="h">${m}</div>`).join("")}<div></div><div class="h">Year</div>`;
  years.forEach((y) => {
    let comp = 1; h += `<div class="y">${y}</div>`;
    for (let m = 1; m <= 12; m++) { const v = by[y][m]; if (v != null) comp *= 1 + v;
      h += v == null ? `<div></div>` : `<div class="c" style="background:${divColor(v, maxAbs)}" data-tip="${mn[m - 1]} ${y}: <b>${spct(v, 2)}</b>">${(v * 100).toFixed(1)}</div>`; }
    h += `<div></div><div class="c" style="background:${divColor(comp - 1, maxAbs * 3)};font-weight:600" data-tip="${y} total: <b>${spct(comp - 1, 2)}</b>">${spct(comp - 1, 1)}</div>`;
  });
  $("heat").innerHTML = h + "</div>";
}

// ------------------------------------------------------------------ risk
function renderRisk() {
  const m = S.bt.metrics.is, bt = S.bt;
  const t = [
    ["VaR 95% (1d)", pct(m.var95, 2), "historical, in-sample"], ["CVaR 95% (1d)", pct(m.cvar95, 2), "mean loss beyond VaR"],
    ["Sortino", num(m.sortino), "downside-deviation Sharpe"], ["Calmar", num(m.calmar), "CAGR / max drawdown"],
    ["Skew", num(m.skew), m.skew < 0 ? "left tail heavier" : "right tail heavier"], ["Kurtosis", num(m.kurt, 1), "normal = 3"],
  ];
  $("rk-kpis").innerHTML = t.map(([l, v, s]) => `<div class="kpi"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("");
  if (!S.charts.dd) {
    const ch = chartBase($("c-dd"));
    const s = ch.addAreaSeries({ lineColor: C.neg, topColor: "rgba(235,98,99,.05)", bottomColor: "rgba(235,98,99,.35)", lineWidth: 2, priceLineVisible: false, invertFilledArea: true,
      priceFormat: { type: "custom", formatter: (v) => (v * 100).toFixed(1) + "%" } });
    S.charts.dd = { ch, s };
    ch.subscribeCrosshairMove((p) => { const d = p.seriesData && p.seriesData.get(s); $("dd-read").textContent = d ? `${p.time} · ${pct(d.value, 2)} below peak` : ""; });
  }
  S.charts.dd.s.setData(bt.drawdown); S.charts.dd.ch.timeScale().fitContent();
  drawCost(); drawHist(); drawStress();
}
onShow("risk", () => S.bt && (drawCost(), drawHist()));

function drawCost() {
  const el = $("c-cost"), W = el.clientWidth || 0; if (!W) return;
  const H = 220, pad = { l: 36, r: 10, t: 14, b: 26 }, rows = S.bt.costs, cur = S.bt.params.cost_bps;
  const spy0 = S.bt.metrics.bench_is.SPY?.sharpe ?? 0;
  const max = Math.max(0.2, spy0 * 1.08, ...rows.map((r) => r.sharpe)), min = Math.min(0, ...rows.map((r) => r.sharpe));
  const bw = (W - pad.l - pad.r) / rows.length;
  const y = (v) => pad.t + ((max - v) / (max - min)) * (H - pad.t - pad.b);
  const spy = S.bt.metrics.bench_is.SPY?.sharpe;
  let g = [0, max / 2, max].map((v) => `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="${C.line}" stroke-dasharray="2 3"/><text x="${pad.l - 5}" y="${y(v) + 3}" font-size="10" fill="${C.muted}" text-anchor="end" font-family="var(--mono)">${num(v, 1)}</text>`).join("");
  rows.forEach((r, i) => {
    const x0 = pad.l + i * bw + 6, w = bw - 12, top = y(Math.max(r.sharpe, 0)), h = Math.abs(y(r.sharpe) - y(0));
    const col = r.sharpe >= 0 ? C.s1 : C.neg, on = r.bps === cur;
    g += `<rect x="${x0}" y="${r.sharpe >= 0 ? top : y(0)}" width="${w}" height="${Math.max(h, 1)}" rx="4" fill="${col}" fill-opacity="${on ? 1 : 0.55}" data-tip="${r.bps} bps/side → Sharpe <b>${num(r.sharpe)}</b>"/>`;
    g += `<text x="${x0 + w / 2}" y="${(r.sharpe >= 0 ? top : y(r.sharpe)) - 4}" text-anchor="middle" font-size="10.5" fill="${C.text}" font-family="var(--mono)">${num(r.sharpe)}</text>`;
    g += `<text x="${x0 + w / 2}" y="${H - 8}" text-anchor="middle" font-size="10.5" fill="${on ? C.text : C.muted}" font-family="var(--mono)">${r.bps}bp${on ? " ●" : ""}</text>`;
  });
  if (spy != null) g += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(spy)}" y2="${y(spy)}" stroke="${C.s2}" stroke-width="1.5" stroke-dasharray="5 4"/><text x="${W - pad.r}" y="${y(spy) - 4}" font-size="10" fill="${C.text2}" text-anchor="end">SPY buy &amp; hold ${num(spy)}</text>`;
  el.innerHTML = `<svg width="${W}" height="${H}">${g}</svg>`;
}

function drawHist() {
  const el = $("c-hist"), W = el.clientWidth || 0; if (!W) return;
  const H = 220, pad = { l: 8, r: 8, t: 8, b: 24 }, bins = S.bt.returns_hist, n = bins.length, max = Math.max(...bins);
  const var95 = S.bt.metrics.is.var95, bw = (W - pad.l - pad.r) / n;
  let g = "";
  bins.forEach((c, i) => {
    const lo = -0.05 + i * 0.002, h = (c / max) * (H - pad.t - pad.b), tail = lo + 0.002 <= var95;
    g += `<rect x="${pad.l + i * bw + 1}" y="${H - pad.b - h}" width="${Math.max(bw - 2, 1)}" height="${Math.max(h, c ? 1 : 0)}" rx="2" fill="${tail ? C.neg : C.s1}" fill-opacity="${tail ? 0.9 : 0.7}" data-tip="${spct(lo, 1)} to ${spct(lo + 0.002, 1)}: <b>${c}</b> days"/>`;
  });
  [-0.04, -0.02, 0, 0.02, 0.04].forEach((v) => { const x = pad.l + ((v + 0.05) / 0.1) * (W - pad.l - pad.r); g += `<text x="${x}" y="${H - 7}" font-size="10" fill="${C.muted}" text-anchor="middle" font-family="var(--mono)">${spct(v, 0)}</text>`; });
  const xv = pad.l + ((var95 + 0.05) / 0.1) * (W - pad.l - pad.r);
  g += `<line x1="${xv}" x2="${xv}" y1="${pad.t}" y2="${H - pad.b}" stroke="${C.text2}" stroke-dasharray="3 3"/><text x="${xv - 4}" y="${pad.t + 10}" font-size="10" fill="${C.text2}" text-anchor="end">VaR95 ${pct(var95, 2)}</text>`;
  el.innerHTML = `<svg width="${W}" height="${H}">${g}</svg>`;
}

function drawStress() {
  const rows = S.bt.stress, maxAbs = Math.max(0.05, ...rows.flatMap((r) => [r.strategy, r.SPY, r["60/40"]].filter((v) => v != null).map(Math.abs)));
  const cell = (v) => v == null ? `<td class="r dim">—</td>` : `<td class="r"><span style="display:inline-flex;align-items:center;gap:6px"><span style="display:inline-block;width:${Math.round((Math.abs(v) / maxAbs) * 34)}px;height:6px;border-radius:3px;background:${v >= 0 ? C.pos : C.neg}"></span><span class="num ${cls(v)}" style="min-width:52px;text-align:right">${spct(v, 1)}</span></span></td>`;
  $("stress").innerHTML = `<table><thead><tr><th>Window</th><th class="r">Strategy</th><th class="r">SPY</th><th class="r">60/40</th></tr></thead><tbody>${rows.map((r) => r.sealed
    ? `<tr><td>${r.name}<div class="cls num">${r.start.slice(0, 7)} → ${r.end.slice(0, 7)}</div></td><td colspan="3" class="r dim">inside the sealed holdout</td></tr>`
    : `<tr><td data-tip="${r.start} → ${r.end}">${r.name}<div class="cls num">${r.start.slice(0, 7)} → ${r.end.slice(0, 7)}</div></td>${cell(r.strategy)}${cell(r.SPY)}${cell(r["60/40"])}</tr>`).join("")}</tbody></table>`;
}

async function loadCorr() {
  if (S.corr) return drawCorr();
  try { S.corr = await api("api/risk"); drawCorr(); } catch (e) { toast("Correlation load failed: " + esc(e.message), "err"); }
}
function drawCorr() {
  const { symbols, corr, classes } = S.corr, n = symbols.length;
  let h = `<div class="heat" style="grid-template-columns:44px repeat(${n}, minmax(24px,1fr));min-width:${44 + n * 26}px"><div></div>${symbols.map((s) => `<div class="h" style="writing-mode:vertical-rl;transform:rotate(180deg);height:40px">${s}</div>`).join("")}`;
  symbols.forEach((a, i) => {
    h += `<div class="y">${a}</div>`;
    symbols.forEach((b, j) => { const v = corr[i][j];
      h += `<div class="c" style="background:${i === j ? C.surface2 : divColor(v, 1)};padding:5px 0;font-size:9.5px" data-tip="${a} (${classes[i]}) × ${b} (${classes[j]})<br>ρ = <b>${num(v, 2)}</b>">${i === j ? "" : Math.round(v * 100)}</div>`; });
  });
  $("corr").innerHTML = h + "</div>";
}

// ------------------------------------------------------------------ signals
async function loadSignals() {
  $("sig-table").innerHTML = `<tr><td class="dim"><span class="spinner"></span> computing signals…</td></tr>`;
  try { S.sig = await api("api/signals", { params: S.params }); renderSignals(); } catch (e) { toast("Signals failed: " + esc(e.message), "err"); }
}
function dbar(v) {
  if (v == null) return `<span class="dim">—</span>`;
  const w = Math.min(Math.abs(v), 1) * 50;
  return `<span class="dbar" data-tip="${num(v, 2)}"><span style="left:${v >= 0 ? 50 : 50 - w}%;width:${w}%;background:${v >= 0 ? C.pos : C.neg}"></span></span>`;
}
function spark(arr, w = 84, h = 22) {
  if (!arr || arr.length < 2) return "";
  const mn = Math.min(...arr), mx = Math.max(...arr), rng = mx - mn || 1;
  const pts = arr.map((v, i) => `${((i / (arr.length - 1)) * w).toFixed(1)},${(h - 2 - ((v - mn) / rng) * (h - 4)).toFixed(1)}`).join(" ");
  const up = arr[arr.length - 1] >= arr[0];
  return `<svg width="${w}" height="${h}" style="vertical-align:middle"><polyline points="${pts}" fill="none" stroke="${up ? C.pos : C.neg}" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
}
function renderSignals() {
  const d = S.sig, held = d.rows.filter((r) => r.weight > 0);
  const top = held.slice().sort((a, b) => b.weight - a.weight)[0];
  $("sig-kpis").innerHTML = [
    ["Gross exposure", pct(d.gross, 1), `target vol ${pct(S.params.target_vol, 0)}`], ["Positions", held.length, `max ${S.params.top_n}`],
    ["Cash", pct(1 - d.gross, 1), "earns 0 in the backtest"], ["Largest weight", top ? `${top.symbol} ${pct(top.weight, 0)}` : "—", `cap ${pct(S.params.max_weight, 0)}`],
    ["Paper equity", usd(d.equity), "sizes the tickets"],
  ].map(([l, v, s]) => `<div class="kpi"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("");
  $("sig-sub").textContent = `As of the ${d.as_of} close · sorted by composite · highlighted rows are held · trades at the next open`;
  const maxW = Math.max(0.01, ...d.rows.map((r) => r.weight));
  $("sig-table").innerHTML = `<thead><tr><th>ETF</th><th class="r">Last</th><th class="r">1D</th><th class="r">1M</th><th class="r">12M</th><th>3M</th><th>Trend</th><th>Revert</th><th>Rank</th><th class="r">Composite</th><th>Target weight</th><th></th></tr></thead><tbody>${d.rows.map((r) => `
    <tr class="${r.weight > 0 ? "held" : ""}" style="${r.in_universe ? "" : "opacity:.4"}">
      <td><div class="sym">${r.symbol}</div><div class="cls">${r.asset_class}</div></td>
      <td class="r num">${num(r.close)}</td><td class="r num ${cls(r.chg_1d)}">${spct(r.chg_1d, 2)}</td><td class="r num ${cls(r.ret_1m)}">${spct(r.ret_1m, 1)}</td><td class="r num ${cls(r.ret_12m)}">${spct(r.ret_12m, 1)}</td>
      <td>${spark(r.spark)}</td><td>${dbar(r.trend)}</td><td>${dbar(r.revert)}</td><td>${dbar(r.rank)}</td>
      <td class="r num" style="font-weight:600">${num(r.score, 2)}</td>
      <td><span class="wbar"><span style="width:${(r.weight / maxW) * 100}%"></span></span><span class="num">${r.weight > 0 ? pct(r.weight, 1) : "—"}</span></td>
      <td class="r"><button class="btn sm ghost" data-chart="${r.symbol}" data-tip="Open chart">◫</button> <button class="btn sm ghost" data-debate="${r.symbol}" data-tip="Send to the agent desk">⚖</button></td>
    </tr>`).join("")}</tbody>`;
  $("tickets").innerHTML = d.plans.length ? d.plans.map(ticket).join("") : `<div class="card empty">No positions — every score is under the entry threshold.</div>`;
}
document.addEventListener("click", (e) => {
  const c = e.target.closest("[data-chart]"); if (c) { $("chart-sym").value = c.dataset.chart; setView("chart"); loadChart(c.dataset.chart); }
  const d = e.target.closest("[data-debate]"); if (d) { $("ag-sym").value = d.dataset.debate; setView("agents"); }
});
function ladder(p) {
  const lo = p.stop - (p.entry - p.stop) * 0.15, hi = p.target + (p.target - p.entry) * 0.08, W = 240;
  const x = (v) => ((v - lo) / (hi - lo)) * W;
  return `<svg viewBox="0 0 ${W} 26" width="100%" height="26" preserveAspectRatio="none">
    <rect x="${x(p.stop)}" y="10" width="${x(p.entry) - x(p.stop)}" height="6" rx="3" fill="${C.neg}" fill-opacity=".75"/>
    <rect x="${x(p.entry)}" y="10" width="${x(p.target) - x(p.entry)}" height="6" rx="3" fill="${C.pos}" fill-opacity=".75"/>
    <line x1="${x(p.entry)}" x2="${x(p.entry)}" y1="4" y2="22" stroke="${C.text}" stroke-width="2"/></svg>`;
}
function ticket(p) {
  const mult = S.multipliers[p.ticker];
  return `<div class="ticket ${p.signal === "LONG" ? "" : "pass"}">
    <div class="hd"><span class="t">${p.ticker}</span><span class="tag ${p.signal === "LONG" ? "long" : "pass"}">${p.signal}</span></div>
    ${p.signal === "LONG" ? ladder(p) : ""}
    <div class="row"><span class="k">ENTRY</span><span>${num(p.entry)} <span class="dim">${p.entry_type}</span></span></div>
    <div class="row"><span class="k">STOP</span><span class="neg">${num(p.stop)} <span class="dim">−${p.stop_atr}×ATR</span></span></div>
    <div class="row"><span class="k">TARGET</span><span class="pos">${num(p.target)} <span class="dim">R:R ${p.rr}</span></span></div>
    <div class="row"><span class="k">SIZE</span><span>${p.shares} sh · ${usd(p.notional)} · ${pct(p.pct_account, 1)}</span></div>
    <div class="row"><span class="k">RISK</span><span>${usd(p.risk_usd)} · ${pct(p.risk_pct, 2)}</span></div>
    <div class="row"><span class="k">BINDS</span><span class="dim">${p.binding}</span></div>
    <div class="row"><span class="k">ADV 30D</span><span class="${p.liquidity_ok ? "" : "neg"}">${usd(p.adv_usd / 1e6, 0)}M ${p.liquidity_ok ? "✓ 10×" : "✗"}</span></div>
    ${mult != null && mult !== 1 ? `<div class="row"><span class="k">DESK</span><span style="color:var(--warning)">agent desk: size ×${mult}</span></div>` : ""}
    <div style="margin-top:6px;color:var(--text-secondary);font-family:var(--sans);font-size:11.5px">${esc(p.notes)}</div></div>`;
}

// ------------------------------------------------------------------ chart
function initPriceCharts() {
  if (S.charts.px) return;
  const px = chartBase($("c-price"), { rightPriceScale: { borderColor: C.line, scaleMargins: { top: 0.06, bottom: 0.22 } } });
  const candles = px.addCandlestickSeries({ upColor: C.pos, downColor: C.neg, borderUpColor: C.pos, borderDownColor: C.neg, wickUpColor: "#5f8fc4", wickDownColor: "#b66a6b", priceLineVisible: false });
  const vol = px.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: false });
  px.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 }, visible: false });
  const sma50 = px.addLineSeries({ color: C.s2, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
  const sma200 = px.addLineSeries({ color: C.s3, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
  const rsiC = chartBase($("c-rsi"), { timeScale: { visible: false, borderColor: C.line, minBarSpacing: 0.02 } });
  const rsi = rsiC.addLineSeries({ color: C.s7, lineWidth: 2, priceLineVisible: false });
  [30, 70].forEach((v) => rsi.createPriceLine({ price: v, color: C.line2, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "" }));
  const wC = chartBase($("c-weight"));
  const wt = wC.addAreaSeries({ lineColor: C.s1, topColor: "rgba(51,140,237,.35)", bottomColor: "rgba(51,140,237,.02)", lineWidth: 2, priceLineVisible: false,
    priceFormat: { type: "custom", formatter: (v) => (v * 100).toFixed(0) + "%" } });
  const all = [px, rsiC, wC];
  let syncing = false;
  all.forEach((c) => c.timeScale().subscribeVisibleLogicalRangeChange((r) => {
    if (syncing || !r) return; syncing = true; all.forEach((o) => o !== c && o.timeScale().setVisibleLogicalRange(r)); syncing = false;
  }));
  px.subscribeCrosshairMove((p) => {
    const d = p.seriesData && p.seriesData.get(candles);
    const s5 = p.seriesData && p.seriesData.get(sma50), s2 = p.seriesData && p.seriesData.get(sma200);
    const last = S.chartData && S.chartData.candles[S.chartData.candles.length - 1];
    const k = d || last; if (!k) return;
    $("chart-legend").innerHTML = `<span class="mono dim">${p.time || "last"}</span><span class="mono">O ${num(k.open)} H ${num(k.high)} L ${num(k.low)} C <b>${num(k.close)}</b></span>
      <span><span class="sw" style="background:${C.s2}"></span>SMA50<span class="val">${s5 ? num(s5.value) : ""}</span></span><span><span class="sw" style="background:${C.s3}"></span>SMA200<span class="val">${s2 ? num(s2.value) : ""}</span></span>`;
  });
  S.charts.px = { px, candles, vol, sma50, sma200, rsiC, rsi, wC, wt, lines: [] };
}
async function loadChart(sym) {
  initPriceCharts(); S.chartSym = sym;
  try {
    const d = await api("api/chart/" + sym, { params: S.params }); S.chartData = d;
    const c = S.charts.px;
    c.candles.setData(d.candles);
    c.vol.setData(d.volume.map((v) => ({ time: v.time, value: v.value, color: v.up ? "rgba(51,140,237,.28)" : "rgba(235,98,99,.28)" })));
    c.sma50.setData(d.sma50); c.sma200.setData(d.sma200); c.rsi.setData(d.rsi); c.wt.setData(d.weight);
    c.candles.setMarkers(d.markers.map((m) => m.kind === "entry"
      ? { time: m.time, position: "belowBar", color: C.pos, shape: "arrowUp", text: "in" }
      : { time: m.time, position: "aboveBar", color: C.text2, shape: "arrowDown", text: "out" }));
    c.lines.forEach((l) => c.candles.removePriceLine(l)); c.lines = [];
    if (d.plan.signal === "LONG") {
      c.lines.push(c.candles.createPriceLine({ price: d.plan.stop, color: C.neg, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "stop" }));
      c.lines.push(c.candles.createPriceLine({ price: d.plan.target, color: C.pos, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "target" }));
    }
    c.px.timeScale().setVisibleLogicalRange({ from: d.candles.length - 260, to: d.candles.length + 2 });
    $("chart-title").textContent = `${d.symbol} · ${d.asset_class}`;
    $("chart-sub").textContent = `Daily candles, unadjusted · ▲ strategy entries · ▼ exits · dashed: today's ATR stop & 2R target`;
    const s = d.signal;
    $("chart-signal").innerHTML = s ? `<table><tbody>
      ${[["Trend", s.trend, "1/3/6/12-month momentum, vol-scaled"], ["Mean reversion", s.revert, "5-day oversold z + IBS; bullish only above 200d"], ["Cross-sectional rank", s.rank, "12-1 momentum rank in the universe"], ["Composite", s.score, "weighted by the rail's signal mix"]]
        .map(([n, v, h]) => `<tr><td>${n}<div class="cls">${h}</div></td><td>${dbar(v)}</td><td class="r num">${num(v, 2)}</td></tr>`).join("")}
      <tr><td>Target weight</td><td><span class="wbar"><span style="width:${Math.min(s.weight / S.params.max_weight, 1) * 100}%"></span></span></td><td class="r num">${pct(s.weight, 1)}</td></tr></tbody></table>` : `<div class="dim">Not enough history.</div>`;
    $("chart-plan").innerHTML = ticket(d.plan);
    c.px.timeScale().applyOptions({}); // trigger legend
  } catch (e) { toast("Chart failed: " + esc(e.message), "err"); }
}
$("chart-sym").addEventListener("change", (e) => loadChart(e.target.value));

// ------------------------------------------------------------------ agent desk
const STAGES = ["Evidence pack", "Opening · bull ∥ bear", "Rebuttal · bull ∥ bear", "Consensus check", "Execution Trader"];
function paintPipeline(state) {
  $("pipeline").innerHTML = STAGES.map((s, i) => `${i ? '<span class="arrow"></span>' : ""}<span class="stage ${state === "done" ? "done" : state === "run" ? "run" : ""}"><span class="n">${i + 1}</span>${s}</span>`).join("");
}
paintPipeline("");
$("ag-run").addEventListener("click", async () => {
  const sym = $("ag-sym").value, btn = $("ag-run"); btn.disabled = true;
  paintPipeline("run"); const t0 = Date.now();
  const tick = setInterval(() => (btn.innerHTML = `<span class="spinner"></span> ${((Date.now() - t0) / 1000).toFixed(1)}s`), 100);
  $("ag-body").innerHTML = `<div class="card empty"><div class="spinner" style="width:28px;height:28px"></div><div style="margin-top:12px">The desk is debating ${sym}… five model calls, the two sides in parallel.</div></div>`;
  try { const d = await api("api/debate/" + sym, { params: S.params }); renderDebate(d); paintPipeline("done"); loadHistory(); }
  catch (e) { paintPipeline(""); $("ag-body").innerHTML = `<div class="card empty"><div class="big">⚠</div>${esc(e.message)}</div>`; toast("Agent desk failed: " + esc(e.message), "err"); }
  clearInterval(tick); btn.disabled = false; btn.textContent = "Convene desk";
});
function evChips(keys, facts) {
  return (keys || []).map((k) => { const f = facts[k]; return `<span class="ev" data-tip="${f ? `${esc(f.label)}<br><b>${fmtFact(f)}</b>` : k}">${k}</span>`; }).join("");
}
function sideHtml(name, side, facts, color) {
  const o = side.open, r = side.rebut, fin = r.probability_up ?? o.probability_up;
  const pts = (arr) => (arr || []).map((p) => `<div class="pt"><div>${esc(p.claim)}<div style="margin-top:3px">${evChips(p.evidence, facts)}</div></div></div>`).join("");
  const badges = (x) => `${x.abstain ? '<span class="tag pass">ABSTAINED</span>' : ""}${x.dropped_uncited ? `<span class="tag pass" data-tip="Claims without a valid evidence key are dropped">${x.dropped_uncited} uncited dropped</span>` : ""}`;
  return `<div class="side ${name}"><div class="hdr"><span class="who" style="color:${color}">${name.toUpperCase()}</span><span class="dim" style="font-size:11.5px">P(up, 20d)</span>
      <span class="prob" style="color:${color}">${pct(fin, 0)}</span></div>
    <div class="round"><div class="rl">Round 1 · opening <span class="num">${pct(o.probability_up, 0)}</span> ${badges(o)}</div><div class="thesis">${esc(o.thesis)}</div>${pts(o.points)}
      ${o.weakest_part_of_my_case ? `<div class="concede" style="border-left-color:${C.muted}"><span class="dim">Weakest part of my case:</span> ${esc(o.weakest_part_of_my_case)}</div>` : ""}</div>
    <div class="round"><div class="rl">Round 2 · rebuttal <span class="num">${pct(r.probability_up, 0)}</span> ${badges(r)}</div><div class="thesis" style="font-size:12.5px">${esc(r.rebuttal)}</div>${pts(r.points)}
      ${r.concede ? `<div class="concede"><span class="dim">Concedes:</span> ${esc(r.concede)}</div>` : ""}</div></div>`;
}
function gauge(d) {
  const W = 280, H = 118, x = (p) => 14 + p * (W - 28);
  const bo = d.bull.open.probability_up, bf = d.bull.rebut.probability_up, ro = d.bear.open.probability_up, rf = d.bear.rebut.probability_up;
  let g = `<rect x="14" y="54" width="${W - 28}" height="6" rx="3" fill="${C.line2}"/>`;
  [0, 0.25, 0.5, 0.75, 1].forEach((t) => (g += `<text x="${x(t)}" y="76" font-size="9.5" fill="${C.muted}" text-anchor="middle" font-family="var(--mono)">${t * 100}</text>`));
  if (d.base_rate != null) g += `<line x1="${x(d.base_rate)}" x2="${x(d.base_rate)}" y1="44" y2="70" stroke="${C.text2}" stroke-dasharray="2 2"/><text x="${x(d.base_rate)}" y="92" font-size="10" fill="${C.text2}" text-anchor="middle">base ${pct(d.base_rate, 0)}</text>`;
  const arrow = (a, b, y, col) => (a == null || b == null ? "" : `<line x1="${x(a)}" x2="${x(b)}" y1="${y}" y2="${y}" stroke="${col}" stroke-width="2" stroke-opacity=".6"/><circle cx="${x(a)}" cy="${y}" r="4.5" fill="${C.surface}" stroke="${col}" stroke-width="2" data-tip="opening ${pct(a, 0)}"/><circle cx="${x(b)}" cy="${y}" r="5.5" fill="${col}" stroke="${C.surface}" stroke-width="2" data-tip="final ${pct(b, 0)}"/>`);
  g += arrow(bo, bf, 30, C.pos) + arrow(ro, rf, 40, C.neg);
  if (d.p_aggregate != null) g += `<path d="M${x(d.p_aggregate)},50 l6,7 l-6,7 l-6,-7z" fill="${C.text}" stroke="${C.surface}" stroke-width="2" data-tip="log-odds aggregate ${pct(d.p_aggregate, 1)}"/><text x="${x(d.p_aggregate)}" y="${108}" font-size="10.5" fill="${C.text}" text-anchor="middle" font-family="var(--mono)">◆ ${pct(d.p_aggregate, 0)}</text>`;
  g += `<text x="14" y="14" font-size="10" fill="${C.pos}">● bull</text><text x="58" y="14" font-size="10" fill="${C.neg}">● bear</text><text x="${W - 14}" y="14" font-size="10" fill="${C.muted}" text-anchor="end">○ open → ● final</text>`;
  return `<svg viewBox="0 0 ${W} ${H}" width="100%">${g}</svg>`;
}
function renderDebate(d) {
  S.lastDebate = d;
  const facts = Object.fromEntries((d.evidence?.facts || []).map((f) => [f.key, f]));
  const cons = d.consensus;
  const t = d.trader, plan = d.plan;
  $("ag-body").innerHTML = `<div class="debate">
    ${sideHtml("bull", d.bull, facts, "#6fb1f7")}
    <div class="center">
      <div class="card"><h3>Probability gap · ${d.symbol}</h3><div class="sub">P(20-day return &gt; 0) · ${d.as_of} close</div><div class="gauge-wrap">${gauge(d)}</div>
        <div style="display:flex;gap:8px;justify-content:center;margin-top:4px;flex-wrap:wrap">
          <span class="pill"><span class="dot ${cons ? "good" : "warn"}"></span>${cons ? "consensus" : "no consensus"} <b>${d.gap_final != null ? Math.round(d.gap_final * 100) + "pp" : "—"}</b></span>
          <span class="pill" data-tip="Gap at the opening round">opened <b>${d.gap_open != null ? Math.round(d.gap_open * 100) + "pp" : "—"}</b></span></div>
        <div class="dim" style="font-size:11px;margin-top:8px;text-align:center">A narrower gap means the two sides converged, not that either is right (ML4T ch.24).</div></div>
      <div class="verdict ${t.verdict}"><div class="dim" style="font-size:10.5px;letter-spacing:.12em">EXECUTION TRADER</div><div class="v">${t.verdict}</div>
        <div class="mono" style="font-size:12px">size ×${t.size_multiplier} → ${Math.floor((plan.shares || 0) * t.size_multiplier)} sh</div>
        <div style="font-size:12px;color:var(--text-secondary);margin:8px 0">${esc(t.note)}</div><div>${evChips(t.evidence, facts)}</div>
        ${plan.signal === "LONG" ? `<button class="btn sm" style="margin-top:10px" id="apply-mult">Apply ×${t.size_multiplier} to the paper rebalance</button>` : ""}</div>
      <div class="card" style="margin-top:12px"><h3>Evidence pack</h3><div class="sub">The only facts the agents may cite</div>
        <div style="max-height:260px;overflow-y:auto"><table><tbody>${(d.evidence?.facts || []).map((f) => `<tr><td class="mono" style="font-size:10.5px;color:var(--text-secondary)">${f.key}</td><td class="r num">${fmtFact(f)}</td></tr>`).join("")}</tbody></table></div></div>
    </div>
    ${sideHtml("bear", d.bear, facts, "#f28a8b")}
  </div>`;
  $("apply-mult")?.addEventListener("click", () => {
    S.multipliers[d.symbol] = t.size_multiplier; localStorage.setItem("sd.mult", JSON.stringify(S.multipliers));
    toast(`${d.symbol}: the paper rebalance will now size this position at ×${t.size_multiplier}.`);
  });
  $("ag-trace").innerHTML = `<table><thead><tr><th>Role</th><th>Model</th><th class="r">ms</th><th class="r">Tokens</th><th class="r">Cost</th><th></th></tr></thead><tbody>${d.traces.map((x) => `
    <tr><td class="mono">${x.role}</td><td class="mono dim" style="font-size:11px">${x.model}</td><td class="r num">${x.ms}</td><td class="r num">${x.tokens ?? "—"}</td><td class="r num">${x.cost ? "$" + x.cost.toFixed(5) : "—"}</td>
    <td>${x.cached ? `<span class="tag status-SHADOW" data-tip="Proxy cache hit: identical prompt, replayed answer">CACHED</span> ` : ""}${x.ok ? `<span class="tag status-FILLED" data-tip="${esc((x.raw || "").slice(0, 600))}">OK</span>` : `<span class="tag status-REJECTED" data-tip="${esc(x.error)}">FAIL</span>`}</td></tr>`).join("")}
    <tr><td colspan="2" class="dim">total</td><td class="r num">${d.latency_ms}</td><td></td><td class="r num">$${d.cost.toFixed(5)}</td><td></td></tr></tbody></table>`;
}
async function loadHistory() {
  try {
    const h = await api("api/debates");
    $("ag-hist").innerHTML = h.length ? `<table><tbody>${h.map((d, i) => `<tr style="cursor:pointer" data-h="${i}"><td class="sym">${d.symbol}</td><td class="dim num" style="font-size:11px">${new Date(d.ts * 1000).toLocaleString()}</td>
      <td class="r num">${pct(d.p_aggregate, 0)}</td><td><span class="tag ${d.trader.verdict === "EXECUTE" ? "long" : "pass"}">${d.trader.verdict}</span></td></tr>`).join("")}</tbody></table>` : `<div class="dim">No sessions yet.</div>`;
    $("ag-hist").onclick = (e) => { const r = e.target.closest("[data-h]"); if (r) renderDebate(h[+r.dataset.h]); };
  } catch (_) {}
}

// ------------------------------------------------------------------ paper
const LIMIT_LABELS = { max_position_pct: ["Max position (% equity)", "pct"], max_order_notional: ["Max order ($)", "usd"], max_daily_loss_pct: ["Daily loss → kill (%)", "pct"], max_orders_per_day: ["Max orders / day", "n"], slippage_bps: ["Sim slippage bps", "n"] };
async function loadPaper() {
  try { S.paper = await api("api/paper"); renderPaper(); refreshPills(); } catch (e) { toast("Paper book failed: " + esc(e.message), "err"); }
  loadTrack(S.trackRun);
}

// ---- long-term track record
const TR_SERIES = [["live", "Paper book", C.s1, 3, 0], ["SPY", "SPY", C.s2, 2, 0], ["60/40", "60/40", C.s3, 2, 0], ["Backtest", "Backtest, same dates", C.s7, 2, 1]];
async function loadTrack(run) {
  try { S.track = await api("api/paper/track" + (run ? "?run=" + run : "")); renderTrack(); }
  catch (e) { $("tr-note").textContent = "Track record failed: " + e.message; }
}
function renderTrack() {
  const t = S.track;
  const sel = $("tr-run");
  sel.style.display = t.runs.length > 1 ? "" : "none";
  sel.innerHTML = t.runs.slice().reverse().map((r) => `<option value="${r.run}" ${r.run === t.run ? "selected" : ""}>Run ${r.run}${r.run === t.current ? " (current)" : ""} · ${r.first_day || "no marks"}${r.last_day && r.last_day !== r.first_day ? " → " + r.last_day : ""}</option>`).join("");
  sel.onchange = () => { S.trackRun = +sel.value === t.current ? null : +sel.value; loadTrack(S.trackRun); };

  if (!S.charts.tr) {
    const ch = chartBase($("c-track"), { localization: { priceFormatter: (v) => usd(v) } });
    const cone = {};
    for (const k of ["hi", "mid", "lo"]) cone[k] = ch.addLineSeries({ color: k === "mid" ? "rgba(152,135,239,.6)" : "rgba(152,135,239,.45)", lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    const s = {};
    for (const [k, , c, w, dash] of TR_SERIES) s[k] = ch.addLineSeries({ color: c, lineWidth: w, lineStyle: dash ? 1 : 0, priceLineVisible: false, lastValueVisible: k === "live", crosshairMarkerRadius: 4, crosshairMarkerBorderColor: C.surface, crosshairMarkerBorderWidth: 2 });
    S.charts.tr = { ch, s, cone };
    ch.subscribeCrosshairMove((p) => trLegend(p));
  }
  const { ch, s, cone } = S.charts.tr;
  if (t.empty) {
    for (const k in s) s[k].setData([]); for (const k in cone) cone[k].setData([]);
    $("tr-legend").innerHTML = ""; $("tr-stats").innerHTML = "";
    $("tr-sub").textContent = "Starts at the book's first trade, then gets one mark per daily close";
    $("tr-note").textContent = "No marks yet in this run. The 06:45 weekday job marks the book at each close, even with auto-rebalance off.";
    return;
  }
  s.live.setData(t.live);
  for (const [k] of TR_SERIES.slice(1)) s[k].setData(t.bench[k] || []);
  for (const k in cone) cone[k].setData(t.cone[k]);
  ch.timeScale().fitContent();
  const age = t.calendar_days >= 60 ? `${(t.calendar_days / 30.44).toFixed(1)} months` : `${t.calendar_days} day${t.calendar_days === 1 ? "" : "s"}`;
  $("tr-sub").textContent = `Run ${t.run} · since ${t.start} (${age}, ${t.marks} mark${t.marks === 1 ? "" : "s"} over ${t.trading_days} trading day${t.trading_days === 1 ? "" : "s"}) · everything starts at ${usd(t.start_equity)}`;
  trLegend(null);

  const e = t.expected, st = t.stats, enough = t.marks > t.ratios_after;
  const wait = `<span class="dim" data-tip="Needs ${t.ratios_after} daily returns; has ${Math.max(t.marks - 1, 0)}">after ${t.ratios_after}d</span>`;
  const row = (name, c, m, dash) => `<tr><td><span class="sw" style="display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:8px;vertical-align:3px;background:${c};${dash ? "opacity:.7" : ""}"></span>${name}</td>
    <td class="r num ${cls(m.total_return)}">${spct(m.total_return, 2)}</td><td class="r num">${m.sharpe != null ? num(m.sharpe) : wait}</td>
    <td class="r num">${m.vol != null ? pct(m.vol, 1) : wait}</td><td class="r num neg">${pct(m.max_dd, 1)}</td>
    <td class="r num ${cls(st.live.total_return - m.total_return)}">${m === st.live ? "" : spct(st.live.total_return - m.total_return, 2)}</td></tr>`;
  $("tr-stats").innerHTML = `<table><thead><tr><th></th><th class="r">Return</th><th class="r">Sharpe</th><th class="r">Vol</th><th class="r">Max DD</th><th class="r" data-tip="Paper book's return minus this line's">Book vs this</th></tr></thead><tbody>
    ${TR_SERIES.filter(([k]) => st[k]).map(([k, n, c, , d]) => row(n, c, st[k], d)).join("")}
    <tr><td><span class="sw" style="display:inline-block;width:14px;height:0;border-top:2px dashed rgba(152,135,239,.6);margin-right:8px;vertical-align:3px"></span>Backtest promise <span class="info" data-tip="In-sample backtest of the default strategy (holdout excluded). The dashed cone on the chart is its median path ±1σ from the start day.">i</span></td>
      <td class="r num dim">${spct(e.cagr, 1)}/yr</td><td class="r num dim">${num(e.sharpe)}</td><td class="r num dim">${pct(e.vol, 1)}</td><td class="r num dim">${pct(e.max_dd, 1)}</td><td></td></tr></tbody></table>`;

  const z = t.z_vs_promise;
  const verdict = z == null ? "" : Math.abs(z) <= 1 ? `Inside the ±1σ cone (z ${num(z, 2)}): consistent with the backtest so far.`
    : Math.abs(z) <= 2 ? `Outside the ±1σ cone (z ${num(z, 2)}): ${z < 0 ? "behind" : "ahead of"} the promise, still within normal luck.`
    : `More than 2σ ${z < 0 ? "below" : "above"} the promise (z ${num(z, 2)}): ${z < 0 ? "worth checking whether the live book still matches the backtest" : "luck, most likely; don't raise expectations on it"}.`;
  $("tr-note").innerHTML = [
    verdict,
    !enough ? `Sharpe and vol need ${t.ratios_after}+ daily returns; under a year of marks, every number here is mostly noise.` : t.years < 1 ? "Under a year of marks: treat every number here as mostly noise." : "",
    t.missed.length ? `<span style="color:var(--warn,#fbb315)">${t.missed.length} trading day${t.missed.length > 1 ? "s" : ""} without a mark (${t.missed.slice(-3).join(", ")}${t.missed.length > 3 ? ", …" : ""}); the line bridges them.</span>` : "",
    "Benchmarks are price returns (the paper book isn't credited dividends); the backtest line includes dividends, and fills at next open rather than at the close.",
  ].filter(Boolean).join(" ");
}
function trLegend(p) {
  const t = S.track, { s } = S.charts.tr;
  if (!t || t.empty) return;
  const last = (arr) => (arr && arr.length ? arr[arr.length - 1].value : null);
  const val = (k, arr) => { const d = p && p.seriesData && p.seriesData.get(s[k]); return d ? d.value : p && p.time ? null : last(arr); };
  $("tr-legend").innerHTML = TR_SERIES.map(([k, n, c]) => { const v = val(k, k === "live" ? t.live : t.bench[k]);
    return `<span><span class="sw" style="background:${c}"></span>${n}<span class="val">${v == null ? "—" : usd(v)}</span></span>`; }).join("")
    + `<span><span class="sw" style="background:rgba(152,135,239,.5)"></span>Promise ±1σ</span><span class="dim" style="margin-left:auto;font-family:var(--mono)">${p && p.time ? p.time : t.end}</span>`;
}
function renderFresh(fr) {
  const box = $("freshbox");
  const al = fr.alert, lj = fr.last_job;
  if (fr.level === "ok") { box.style.display = "none"; return; }
  const when = (ts) => new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  box.style.display = "";
  box.className = "killbox" + (fr.level === "crit" ? " tripped" : "");
  box.innerHTML = `<span class="dot ${fr.level === "crit" ? "crit" : "warn"}" style="width:12px;height:12px"></span>
    <div style="min-width:0"><div style="font-weight:600;color:${fr.level === "crit" ? "#f07374" : "#fbb315"}">Price data behind: ${esc(fr.summary)}</div>
      <div class="sub" style="margin:0">${fr.behind.map((b) => `<b>${b.symbol}</b> ${b.last ? "last " + b.last : "missing"}`).join(" · ")}</div>
      <div class="sub" style="margin:4px 0 0">Until every ETF has the ${fr.expected} bar, the 06:45 job skips the track-record mark and any rebalance rather than use an old price.
        ${lj && lj.refetch && lj.refetch.length ? ` Its last re-fetch: ${esc(lj.refetch[lj.refetch.length - 1].detail)}.` : ""}
        ${!fr.email ? " Email alerts are <b>not configured</b> (SD_SMTP_USER / SD_SMTP_PASSWORD in .env)." : al && al.open ? (al.sent ? ` Alert emailed to ${esc(al.to)} ${when(al.ts)}.` : ` Alert email failed: ${esc(al.reason)}.`) : " An email alert goes out at the next 06:45 run."}</div></div>`;
}
function renderPaper() {
  const p = S.paper, a = p.account, ks = a.kill_switch;
  renderFresh(p.freshness);
  const invested = a.market_value / a.equity;
  $("pp-kpis").innerHTML = [
    ["Equity", usd(a.equity, 2), `started ${usd(a.start_cash)}`], ["Cash", usd(a.cash, 2), pct(a.cash / a.equity, 1) + " of equity"],
    ["Day P&L", `<span class="${cls(a.day_pnl)}">${usd(a.day_pnl, 2)}</span>`, `vs ${usd(a.day_start_equity)} at day start`],
    ["Total P&L", `<span class="${cls(a.total_pnl)}">${usd(a.total_pnl, 2)}</span>`, spct(a.total_pnl / a.start_cash, 2)],
    ["Invested", pct(invested, 1), `${a.positions.length} positions · marks ${p.as_of}`],
  ].map(([l, v, s]) => `<div class="kpi"><div class="l">${l}</div><div class="v">${v}</div><div class="s">${s}</div></div>`).join("");
  $("killbox").className = "killbox" + (ks.tripped ? " tripped" : "");
  $("killbox").innerHTML = ks.tripped
    ? `<span class="dot crit" style="width:12px;height:12px"></span><div><div class="state" style="color:#f07374">KILL SWITCH TRIPPED</div><div class="sub" style="margin:0">${esc(ks.reason)} · risk-reducing sells only</div></div><button class="btn sm" style="margin-left:auto" id="ks-reset">Reset</button>`
    : `<span class="dot good" style="width:12px;height:12px"></span><div><div class="state">ARMED</div><div class="sub" style="margin:0">Trips on its own at a ${pct(a.limits.max_daily_loss_pct, 1)} daily loss</div></div>
       <div style="margin-left:auto;display:flex;gap:8px"><button class="btn sm danger" id="ks-trip">Trip</button><button class="btn sm danger" id="ks-flat">Trip + flatten</button></div>`;
  $("ks-reset")?.addEventListener("click", () => kill(false));
  $("ks-trip")?.addEventListener("click", () => kill(true, false));
  $("ks-flat")?.addEventListener("click", () => { if (confirm("Trip the kill switch and sell every position at the last close?")) kill(true, true); });
  $("shadow").classList.toggle("on", !!a.shadow_mode);
  const au = p.auto || {}, on = au.enabled !== false, lr = au.last_rebalance;
  const ago = (ts) => (ts ? new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "never");
  $("autobox").innerHTML = `<span class="dot ${!on ? "" : au.stale ? "crit" : "good"}" style="width:12px;height:12px"></span>
    <div style="min-width:0"><div style="font-weight:600">Auto-rebalance ${on ? "ON" : "OFF"}</div>
      <div class="sub" style="margin:0">Weekdays 06:45 after the nightly data update, the book trades to the default strategy on its own ${S.meta?.defaults?.rebalance_days ?? 10}-trading-day calendar. Same guards as a manual order; agent-desk multipliers are not applied.</div>
      <div class="sub" style="margin:4px 0 0">Last check ${ago(au.last_check)}${au.last_result ? ": " + esc(au.last_result) : ""}${au.next_bar ? ` · next decision bar: ${au.days_left ? `the ~${au.next_bar} close, ${au.days_left} trading day${au.days_left > 1 ? "s" : ""} on (orders go in the morning after)` : "the latest bar"}` : ""}${lr ? ` · last rebalance ${ago(lr.ts)} on the ${lr.as_of} bar (${lr.FILLED} filled${lr.REJECTED ? `, ${lr.REJECTED} rejected` : ""})` : ""}</div></div>
    <button class="switch ${on ? "on" : ""}" id="auto-sw" style="margin-left:auto" aria-label="toggle auto-rebalance"></button>`;
  $("auto-sw").addEventListener("click", async () => { await api("api/paper/auto", { enabled: !on }); toast(`Auto-rebalance ${on ? "off" : "on"}`); loadPaper(); });
  $("limits").innerHTML = Object.entries(LIMIT_LABELS).map(([k, [l, f]]) => `<div class="field"><label>${l}</label><input data-lim="${k}" type="number" step="any" value="${f === "pct" ? +(a.limits[k] * 100).toFixed(2) : a.limits[k]}"${f === "pct" ? ' title="percent"' : ""}></div>`).join("");
  $("pp-pos").innerHTML = a.positions.length ? `<table><thead><tr><th>ETF</th><th class="r">Qty</th><th class="r">Avg</th><th class="r">Last</th><th class="r">Value</th><th class="r">Weight</th><th class="r">Unreal. P&L</th></tr></thead><tbody>${a.positions.map((x) => `
    <tr><td class="sym">${x.symbol}</td><td class="r num">${x.qty}</td><td class="r num">${num(x.avg_px)}</td><td class="r num">${num(x.last)}</td><td class="r num">${usd(x.mv)}</td><td class="r num">${pct(x.pct, 1)}</td><td class="r num ${cls(x.upl)}">${usd(x.upl, 2)}</td></tr>`).join("")}</tbody></table>` : `<div class="dim" style="padding:14px 0">Flat. Use “Rebalance to strategy” to build the book.</div>`;
  $("pp-orders").innerHTML = p.orders.length ? `<table><thead><tr><th>#</th><th>Time</th><th>ETF</th><th>Side</th><th class="r">Qty</th><th class="r">Fill</th><th>Status</th><th>Source</th></tr></thead><tbody>${p.orders.map((o) => `
    <tr><td class="dim num">${o.id}</td><td class="dim num" style="font-size:11px">${new Date(o.ts * 1000).toLocaleTimeString()}</td><td class="sym">${o.symbol}</td><td class="${o.side === "BUY" ? "pos" : "neg"}">${o.side}</td><td class="r num">${o.qty}</td><td class="r num">${o.fill_px ? num(o.fill_px) : "—"}</td>
    <td><span class="tag status-${o.status}" data-tip="${esc(o.history.map((h) => `${h.from ? h.from + " → " : ""}${h.to}${h.reason ? " · " + h.reason : ""}`).join("<br>"))}">${o.status}</span>${o.reason ? `<div class="cls" style="white-space:normal;max-width:220px">${esc(o.reason)}</div>` : ""}</td><td class="dim" style="font-size:11px">${o.source}</td></tr>`).join("")}</tbody></table>` : `<div class="dim" style="padding:14px 0">No orders yet.</div>`;
  $("pp-audit").innerHTML = p.audit.map((x) => `<div><span class="ts">${new Date(x.ts * 1000).toLocaleString()}</span><span class="ev-n" style="color:${/TRIPPED|REJECTED/.test(x.event) ? "#f07374" : /FILLED/.test(x.event) ? "#47d062" : "inherit"}">${x.event}</span><span class="d" data-tip="${esc(JSON.stringify(x.detail))}">${esc(JSON.stringify(x.detail))}</span></div>`).join("");
}
async function kill(tripped, flatten) {
  try { const r = await api("api/paper/kill", { tripped, flatten, reason: "manual" }); toast(tripped ? `Kill switch tripped${flatten ? ` · ${r.flattened.length} sell orders` : ""}` : "Kill switch reset", tripped ? "warn" : ""); loadPaper(); }
  catch (e) { toast(esc(e.message), "err"); }
}
$("shadow").addEventListener("click", async () => { await api("api/paper/shadow", { on: !S.paper.account.shadow_mode }); loadPaper(); });
$("lim-save").addEventListener("click", async () => {
  const body = {}; document.querySelectorAll("[data-lim]").forEach((i) => { const k = i.dataset.lim; body[k] = LIMIT_LABELS[k][1] === "pct" ? +i.value / 100 : +i.value; });
  await api("api/paper/limits", body); toast("Risk limits saved (audited)."); loadPaper();
});
$("pp-reset").addEventListener("click", async () => { if (!confirm("Reset the paper account to $100,000 and clear positions? Orders, the audit log and the track record are kept; the track record starts a new run.")) return; await api("api/paper/reset", {}); S.trackRun = null; loadPaper(); });
async function manual(side) {
  const sym = $("mo-sym").value, qty = +$("mo-qty").value;
  try { const r = await api("api/paper/order", { symbol: sym, side, qty }); toast(`${side} ${qty} ${sym}: <b>${r.status}</b>${r.reason ? " · " + esc(r.reason) : r.fill_px ? " @ " + num(r.fill_px) : ""}`, r.status === "REJECTED" ? "err" : ""); loadPaper(); }
  catch (e) { toast(esc(e.message), "err"); }
}
$("mo-buy").addEventListener("click", () => manual("BUY")); $("mo-sell").addEventListener("click", () => manual("SELL"));
$("rb-preview").addEventListener("click", async () => {
  $("rb-body").innerHTML = `<span class="spinner"></span>`;
  try {
    const r = await api("api/paper/rebalance", { params: S.params, multipliers: S.multipliers, execute: false });
    S.preview = r.preview;
    $("rb-exec").disabled = !r.preview.length;
    $("rb-body").innerHTML = r.preview.length ? `<table><thead><tr><th>ETF</th><th>Side</th><th class="r">Qty</th><th class="r">Ref px</th><th class="r">Notional</th><th>Desk</th></tr></thead><tbody>${r.preview.map((o) => `
      <tr><td class="sym">${o.symbol}</td><td class="${o.side === "BUY" ? "pos" : "neg"}">${o.side}</td><td class="r num">${o.qty}</td><td class="r num">${num(o.ref_px)}</td><td class="r num">${usd(o.notional)}</td><td class="dim">${S.multipliers[o.symbol] != null ? "×" + S.multipliers[o.symbol] : ""}</td></tr>`).join("")}</tbody></table>
      <div class="dim" style="font-size:11px;margin-top:8px">Fills are simulated at the ${S.paper?.as_of || "last"} close ± slippage. The lake holds daily bars, so there is no live quote.</div>` : `<div class="dim">Already at target. Nothing to trade.</div>`;
  } catch (e) { $("rb-body").textContent = e.message; }
});
$("rb-exec").addEventListener("click", async () => {
  $("rb-exec").disabled = true;
  try {
    const r = await api("api/paper/rebalance", { params: S.params, multipliers: S.multipliers, execute: true });
    const by = r.results.reduce((m, x) => ((m[x.status] = (m[x.status] || 0) + 1), m), {});
    toast("Rebalance: " + Object.entries(by).map(([k, v]) => `${v} ${k}`).join(" · "), by.REJECTED ? "warn" : "");
    $("rb-body").innerHTML = `<div class="dim">Done. See the blotter for each order's state history.</div>`; loadPaper();
  } catch (e) { toast(esc(e.message), "err"); }
});

// ------------------------------------------------------------------ pills
function refreshPills() {
  const m = S.meta, bt = S.bt;
  const fr = (S.paper && S.paper.freshness) || m.freshness;
  if (fr) {
    const lv = { ok: "good", warn: "warn", crit: "crit" }[fr.level];
    $("p-data").innerHTML = `<span class="dot ${lv}"></span>data <b id="p-asof">${m.as_of}</b>${fr.level === "ok" ? "" : ` <b>· ${fr.behind.length} behind</b>`}`;
    $("p-data").setAttribute("data-tip", fr.level === "ok"
      ? `All ${Object.keys(m.universe).length} ETFs have the ${fr.expected} bar. market-lab refreshes the lake nightly at 02:15; the 06:45 job re-checks every ETF.`
      : `${esc(fr.summary)}.<br>No track-record marks or trades until fixed. ${fr.email ? "An email alert goes out from the 06:45 job." : "Email alerts are not configured."}`);
  } else $("p-asof").textContent = m.as_of;
  const l = m.llm;
  $("p-llm").innerHTML = `<span class="dot ${l.ok ? "good" : l.fallback_ok ? "warn" : "crit"}"></span>agents <b>${(l.model || "").split("/").pop()}</b>`;
  $("p-llm").setAttribute("data-tip", l.ok ? `${l.model} is in the proxy catalogue (${l.catalogue_size} models). Fallback: ${l.fallback}${l.fallback_ok ? " ✓" : " ✗"}` : `Primary model NOT served${l.error ? ": " + esc(l.error) : ""}. Fallback ${l.fallback} ${l.fallback_ok ? "is served" : "is not served either"}.`);
  if (bt) {
    $("p-trials").innerHTML = `<span class="dot ${bt.dsr.trials > 20 ? "crit" : "warn"}"></span>trials <b>${bt.dsr.trials}</b>`;
    $("p-seal").innerHTML = bt.sealed ? `<span class="dot good"></span>holdout <b>SEALED</b>` : `<span class="dot warn"></span>holdout <b>OPEN · ${bt.peeks} peeks</b>`;
  }
  if (S.paper) {
    const ks = S.paper.account.kill_switch;
    $("p-kill").innerHTML = ks.tripped ? `<span class="dot crit"></span>kill switch <b>TRIPPED</b>` : `<span class="dot good"></span>kill switch <b>ARMED</b>`;
  }
}

// ------------------------------------------------------------------ toolbox
const TOOLBOX = [
  { repo: "FinceptTerminal", url: "https://github.com/Fincept-Corporation/FinceptTerminal", lic: "AGPL-3.0", blurb: "C++20/Qt6 terminal with a large Python script layer: finagent_core agents, 400+ LEAN strategies and alphas, Qlib lab, broker adapters.",
    items: [
      ["Execution Trader protocol", "execution.trade_plan", "scripts/agents/finagent_core/configs/trading_agent.json: 1.5×ATR stop, 1% risk cap, 2:1 target, 10× ADV liquidity gate, tick rounding, 'never output a confidence'. Implemented in code so the numbers are reproducible."],
      ["IBS mean-reversion alpha", "strategy.revert", "strategies/alphas/GlobalEquityMeanReversionIBSAlpha: internal bar strength blended into the reversion signal."],
      ["Guardrails module", "agents._clean", "modules/guardrails_module.py validates agent output. Here: uncited claims dropped, probabilities clamped, trader verdict forced into {EXECUTE, REDUCE, PASS}."],
      ["Agent registry pattern", "agents.run_debate", "finagent_core's role-config agents (trading, portfolio, macro). Reshaped into fixed roles with typed JSON contracts."],
    ], skipped: "Not used: the investor-persona agents (named after real investors, and built for single-stock fundamentals, not ETFs), the LEAN regression algos (need the C# engine), the Qlib lab (heavy, and better as a separate ML track)." },
  { repo: "machine-learning-for-trading (3rd ed.)", url: "https://github.com/stefan-jansen/machine-learning-for-trading", lic: "MIT", blurb: "Jansen's 27-chapter rebuild around one research-to-production workflow, nine case studies, and the ml4t-* libraries.",
    items: [
      ["Evidence boundary", "sealed holdout", "Ch.1/6: separate exploration from confirmation. The holdout stays hidden, and every unseal is logged as a peek."],
      ["Deflated Sharpe Ratio", "backtest.deflated_sharpe", "Ch.7/16 (12_dsr_validation): every distinct config is a trial, and the in-sample Sharpe is deflated against E[max SR] of N trials."],
      ["Backtest protocol", "backtest.simulate", "Ch.16 01_backtest_first_principles: decide at close, fill next open, proportional costs, weight drift between rebalances."],
      ["Cost cliff, stress replay, VaR/CVaR", "Risk tab", "Ch.18 11_cost_cliff · Ch.19 01_var_cvar, 06_stress_testing."],
      ["Adversarial debate + abstention", "Agent Desk", "Ch.24 04_research_agent, 05_aggregation_math (log-odds pooling), 07_adversarial_debate (gap tracking, consensus)."],
      ["SafeBroker + order state machine", "paper.py", "Ch.25 03/04 (shadow mode, position/order/daily-loss limits, persisted risk state, kill switch) and 07_order_state_machine."],
      ["ETF case study", "config.UNIVERSE", "case_studies/etfs: a cross-asset daily universe. Here, 40 liquid ETFs from market-lab's lake, single countries and factors included."],
    ], skipped: "Libraries: ml4t-backtest / ml4t-live / ml4t-diagnostic carry these patterns as packages (ml4trading.io/libraries), and 61 agent skills live in github.com/ml4t/skills." },
  { repo: "awesome-quant", url: "https://github.com/wilsonfreitas/awesome-quant", lic: "list", blurb: "A curated index of 800+ quant libraries across languages. Used here as a shopping list.",
    items: [
      ["TradingView Lightweight Charts", "every time-series chart", "Visualization section. Apache-2.0, vendored v4.2.3, no CDN at runtime."],
      ["empyrical-reloaded / quantstats", "backtest.metrics", "Metric definitions (Sortino, Calmar, VaR/CVaR, turnover) follow these conventions."],
      ["TradingAgents", "Agent Desk design", "A multi-agent research framework with bull/bear researchers and a trader. Cross-checked against ML4T's debate design."],
      ["vectorbt · backtesting.py · nautilus_trader", "parity reference", "market-lab already proves vectorized ≡ event-driven to 1e-15. These are next for third-engine parity (ML4T ch.16 §18)."],
    ], skipped: "" },
];
const NEXT = [
  ["Alpaca paper API", "https://github.com/Lumiwealth/lumibot", "Real paper fills in place of last-close simulation. Lumibot or ml4t-live run the same strategy code in backtest and live. Needs Alpaca paper keys."],
  ["skfolio / Riskfolio-Lib", "https://github.com/skfolio/skfolio", "Hierarchical risk parity as an allocator to A/B test against score/vol weighting."],
  ["exitkit", "https://github.com/charlieyanhx/exitkit", "27 exit policies to test against the fixed 1.5×ATR stop, using MAE/MFE (ML4T ch.19)."],
  ["Evidence Deflator", "https://github.com/Beltran12138/evidence-deflator", "Checks how much of an LLM-informed backtest predates the model's training cutoff. Matters before ever backtesting the agent desk."],
  ["quantstats tearsheets", "https://github.com/ranaroussi/quantstats", "One-click HTML tearsheet export of the in-sample run."],
  ["talipp", "https://github.com/nardew/talipp", "Incremental indicators, for an intraday path when daily bars stop being enough."],
];
function renderToolbox() {
  $("toolbox").innerHTML = TOOLBOX.map((r) => `<div class="repo"><div class="hd"><h3><a href="${r.url}" target="_blank" rel="noopener">${r.repo} ↗</a></h3><span class="badge">${r.lic}</span></div>
    <div class="muted" style="font-size:12px">${r.blurb}</div><ul>${r.items.map(([w, where, why]) => `<li><span class="what">${w}</span><span class="where">${where}</span><div class="why">${why}</div></li>`).join("")}</ul>
    ${r.skipped ? `<div class="dim" style="font-size:11.5px;margin-top:8px;border-top:1px solid var(--line);padding-top:8px">${r.skipped}</div>` : ""}</div>`).join("")
    + `<div class="repo" style="grid-column:1/-1"><div class="hd"><h3>Next tools worth wiring in</h3><span class="badge">from awesome-quant</span></div><div class="grid g3" style="margin-top:10px">${NEXT.map(([n, u, w]) => `<div style="border:1px solid var(--line);border-radius:8px;padding:10px 12px;background:var(--surface-2)"><a href="${u}" target="_blank" rel="noopener" style="font-weight:600">${n} ↗</a><div class="muted" style="font-size:12px;margin-top:4px">${w}</div></div>`).join("")}</div></div>`;
}

// ------------------------------------------------------------------ boot
(async function boot() {
  try {
    S.meta = await api("api/meta");
    S.params = Object.assign(structuredClone(S.meta.defaults), saved || {});
    paintRail();
    const opts = S.meta.available.map((s) => `<option value="${s}">${s} · ${S.meta.universe[s]}</option>`).join("");
    $("chart-sym").innerHTML = opts; $("ag-sym").innerHTML = opts; $("mo-sym").innerHTML = S.meta.available.map((s) => `<option>${s}</option>`).join("");
    $("chart-sym").value = "SPY";
    renderToolbox(); refreshPills();
    api("api/paper").then((p) => { S.paper = p; refreshPills(); }).catch(() => {});
    await runBacktest();
    api("api/signals", { params: S.params }).then((d) => { S.sig = d; renderSignals(); const top = d.rows.find((r) => r.weight > 0); if (top) { $("ag-sym").value = top.symbol; } }).catch(() => {});
    const h = location.hash.slice(1); if (h && $("view-" + h)) setView(h);
  } catch (e) { toast("Boot failed: " + esc(e.message), "err"); }
})();
