/* The chart screen: candles, indicators, automatic zones, your drawings, and the panel beside it. */
import * as LWC from "/static/vendor/lightweight-charts.mjs";
import { $, fill, el, load, send, keep, status, color, price, fmt, usdt, inr, pct, rText, when, trend, call, badge, tile, note, muted, box, button, link, field, select, toast, busy, problem, mark, money, chips, pull, SETUPS, MARKETS, NA } from "/static/core.js";

const LAYERS = [["zones", "Support and resistance", "Areas where price turned more than once."], ["blocks", "Order blocks", "The last opposite candle before a strong break."], ["gaps", "Fair value gaps", "Gaps left by a fast move."],
  ["liquidity", "Liquidity levels", "Past highs and lows where stops probably sit."], ["sweeps", "Liquidity sweeps", "Price poked past a level and closed back."], ["events", "Structure breaks", "BOS: the trend goes on. CHoCH: a possible turn."],
  ["plans", "Signals and my positions", "Entry, stop and targets. Also your CoinSwitch futures and open orders."], ["volume", "Volume"], ["ema", "EMA 20 and 50"], ["vwap", "VWAP"], ["bb", "Bollinger Bands"], ["rsi", "RSI"], ["macd", "MACD"], ["atr", "ATR"]];
const START = { zones: 1, blocks: 1, gaps: 0, liquidity: 0, sweeps: 1, events: 1, plans: 1, volume: 1, ema: 1, vwap: 0, bb: 0, rsi: 1, macd: 0, atr: 0 };
const TOOLS = [["trend", "Trend line", 2], ["level", "Horizontal line", 1], ["box", "Rectangle", 2], ["fib", "Fibonacci", 2], ["text", "Text note", 1]];
const fade = (hex, a) => hex + Math.round(a * 255).toString(16).padStart(2, "0");

const FONT = '12.5px "Anek Latin", system-ui, sans-serif';

/* Everything drawn on top of the candles that the chart library does not have. */
class Overlay {
  constructor(state) {
    this.s = state;
    const view = (order, paint) => ({ zOrder: () => order, renderer: () => ({ draw: (target) => target.useMediaCoordinateSpace(({ context, mediaSize }) => paint(context, mediaSize)) }) });
    this.views = [view("bottom", (g, size) => this.areas(g, size)), view("top", (g, size) => this.lines(g, size))];
  }
  attached({ chart, series, requestUpdate }) { this.chart = chart; this.series = series; this.redraw = requestUpdate; }
  updateAllViews() {}
  paneViews() { return this.views; }
  x(t) {
    const c = this.s.data; let a = 0, b = c.length - 1;
    while (a < b) { const m = (a + b) >> 1; c[m][0] < t ? (a = m + 1) : (b = m); }
    return this.chart.timeScale().logicalToCoordinate(a);
  }
  y(p) { return this.series.priceToCoordinate(p); }
  say(g, text, x, y, ink) {
    g.font = FONT;
    const w = g.measureText(text).width + 8, r = [x, y - 8, x + w, y + 8];
    if (this.used.some((u) => r[0] < u[2] && r[2] > u[0] && r[1] < u[3] && r[3] > u[1])) return;
    this.used.push(r); g.fillStyle = fade(color("--page"), 0.8); g.fillRect(r[0], r[1], w, 16); g.fillStyle = ink; g.textBaseline = "middle"; g.fillText(text, x + 4, y + 0.5);
  }
  areas(g, { width }) {
    const { a, on } = this.s; this.tags = []; if (!a) return;
    const rect = (z, ink, alpha, text, edge) => {
      const x = Math.max(0, this.x(z.from) ?? 0), y1 = this.y(z.hi), y2 = this.y(z.lo); if (y1 == null || y2 == null || x > width) return;
      const h = Math.max(1.5, y2 - y1); g.fillStyle = fade(ink, alpha); g.fillRect(x, y1, width - x, h);
      if (edge) { g.save(); g.strokeStyle = fade(ink, 0.7); g.setLineDash(edge); g.strokeRect(x + 0.5, y1 + 0.5, width - x, h); g.restore(); }
      this.tags.push([text, y1 + h / 2]);
    };
    const up = color("--up"), down = color("--down"), soft = color("--soft");
    if (on.zones) for (const z of a.zones) rect(z, z.side === 1 ? up : down, 0.06 + z.strength / 700, `${z.side === 1 ? "Support" : "Resistance"} ${z.strength.toFixed(0)}`);
    if (on.blocks) for (const z of a.blocks) rect(z, z.side === 1 ? up : down, 0.05, `${z.side === 1 ? "Buy" : "Sell"} block, ${z.state}`, []);
    if (on.gaps) for (const z of a.gaps) rect(z, z.session ? soft : z.side === 1 ? up : down, 0.05, z.session ? "Overnight gap" : `Gap, ${z.state}`, [2, 3]);
  }
  lines(g, { width, height }) {
    const { a, on, draw, half, tool, mine } = this.s; if (!a) return;
    this.used = []; g.lineWidth = 1;
    const up = color("--up"), down = color("--down"), soft = color("--soft"), ink = color("--ink"), warn = color("--warn");
    const seg = (x1, y1, x2, y2, c, dash = [], w = 1) => { if ([x1, y1, x2, y2].some((v) => v == null)) return; g.save(); g.strokeStyle = c; g.lineWidth = w; g.setLineDash(dash); g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); g.restore(); };
    const plan = (name, p, c, dash) => { const y = this.y(p); if (y == null || y < 0 || y > height) return; seg(0, y, width, y, c, dash); this.say(g, `${name} ${price(p)}`, 12, y, c); };
    if (on.plans) {
      for (const s of a.signals.filter((x) => !x.done)) { const w = s.side === 1 ? "Buy" : "Sell"; plan(`${w} entry`, s.plan.entry, ink, []); plan(`${w} stop`, s.plan.stop, warn, [6, 4]); plan("Target 1", s.plan.t1, soft, [6, 4]); plan("Target 2", s.plan.t2, soft, [6, 4]); }
      for (const p of mine || []) { plan(`My ${p.side.toLowerCase()} on CoinSwitch`, p.entry, color("--accent"), [1, 3]); if (p.liquidation) plan("My liquidation", p.liquidation, warn, [1, 3]); }
      for (const o of this.s.orders || []) if (o.price) plan(`My ${o.side.toLowerCase()} order`, o.price, color("--accent"), [8, 3]);
    }
    if (on.liquidity) {
      for (const v of a.liquidity) { const y = this.y(v.price), x = Math.max(0, this.x(v.from) ?? 0); seg(x, y, width, y, fade(soft, 0.9), [3, 4]); if (y != null) this.tags.push([v.source === "swing" ? `Liquidity ${v.kind === "H" ? "above" : "below"}` : `${v.source[0].toUpperCase()}${v.source.slice(1)} ${v.kind === "H" ? "high" : "low"}`, y]); }
      for (const q of a.equals.filter((x) => x.state === "active")) { const y = this.y(q.price), x = this.x(q.from); seg(x, y, this.x(q.to), y, ink, [], 1.5); if (y != null && x != null) this.say(g, `Equal ${q.kind === "H" ? "highs" : "lows"}`, x, y + (q.kind === "H" ? -11 : 11), ink); }
    }
    if (on.events) for (const e of [...a.events].reverse()) { const y = this.y(e.price), x1 = this.x(e.from), x2 = this.x(e.time), c = e.side === 1 ? up : down; seg(x1, y, x2, y, c); if (y != null && x1 != null) this.say(g, `${e.kind} ${e.side === 1 ? "▲" : "▼"}`, x1, y + (e.side === 1 ? -10 : 10), c); }
    if (on.sweeps) for (const s of [...a.sweeps].reverse()) { const y = this.y(s.price), x = this.x(s.time); seg(this.x(s.from), y, x, y, fade(soft, 0.8), [2, 2]); if (y != null && x != null) this.say(g, `Sweep of ${s.kind === "H" ? "highs" : "lows"}`, x + 4, y + (s.kind === "H" ? -11 : 11), ink); }
    for (const [text, y] of this.tags) { g.font = FONT; this.say(g, text, width - g.measureText(text).width - 14, y, ink); }
    const all = half ? [...draw, half] : draw;
    for (const d of all) {
      const x1 = this.x(d.a.t), y1 = this.y(d.a.p), x2 = d.b && this.x(d.b.t), y2 = d.b && this.y(d.b.p), c = color("--accent");
      if (d.type === "level") { seg(0, y1, width, y1, c, [], 1.5); if (y1 != null) this.say(g, price(d.a.p), 12, y1, c); }
      if (d.type === "text" && y1 != null && x1 != null) this.say(g, d.text || "Note", x1, y1, c);
      if (d.type === "trend") seg(x1, y1, x2, y2, c, [], 1.5);
      if (d.type === "box" && [x1, y1, x2, y2].every((v) => v != null)) { g.fillStyle = fade(c, 0.12); g.fillRect(x1, y1, x2 - x1, y2 - y1); g.strokeStyle = c; g.strokeRect(x1, y1, x2 - x1, y2 - y1); }
      if (d.type === "fib" && d.b) for (const f of [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1]) { const p = d.b.p + (d.a.p - d.b.p) * f, y = this.y(p); seg(Math.min(x1, x2), y, Math.max(x1, x2), y, c); if (y != null) this.say(g, `${(f * 100).toFixed(1)}%  ${price(p)}`, Math.min(x1, x2), y, c); }
    }
  }
}

const STYLES = [["bars", "Bars"], ["candles", "Candles"], ["hollow", "Hollow candles"]];

export async function show(place, [market, symbol, tf, extra]) {
  const st = await status(), known = st.choices.watch;
  const last = keep.get("chart", null);
  if (!symbol) [market, symbol, tf] = last || [...(known.find(([m]) => m === "crypto") || known[0] || ["crypto", "BTCUSDT"]), "1h"];
  tf = st.timeframes.includes(tf) ? tf : "1h";
  const demo = extra === "demo";
  if (!demo) keep.set("chart", [market, symbol, tf]);
  const s = { on: { ...START, ...keep.get("layers", {}) }, draw: [], half: null, tool: null, a: null, data: [], mine: [], note: "" };
  const q = `market=${market}&symbol=${encodeURIComponent(symbol)}&tf=${tf}${demo ? "&demo=true" : ""}`, to = (m, x, t) => (location.hash = `#/chart/${m}/${encodeURIComponent(x)}/${t}${demo ? "/demo" : ""}`);
  const zone = { india: "Asia/Kolkata", us: "America/New_York" }[market];
  const plot = el("div", { className: "canvas" }), legend = el("div", { className: "legend" }), now = el("strong", { className: "now" }), moved = el("span", { className: "muted" }), state = el("span", {}, badge("Loading")), body = el("div", {}), pops = {};
  const options = known.some(([m, x]) => m === market && x === symbol) ? known : [[market, symbol], ...known];
  const pop = (name, build) => { const b = el("button", { type: "button", "aria-expanded": "false" }, name); b.onclick = () => { const was = pops.now; pops.node?.remove(); pops.now = null; for (const x of tools.querySelectorAll("[aria-expanded]")) x.setAttribute("aria-expanded", "false"); if (was !== name) { pops.now = name; pops.node = el("div", { className: "pop" }, build()); tools.append(pops.node); b.setAttribute("aria-expanded", "true"); } }; return b; };
  const shut = () => { pops.node?.remove(); pops.now = null; };
  const looks = select(STYLES, keep.get("style", "bars"), (v) => { keep.set("style", v); if (s.a) build(); }); looks.className = "style"; looks.setAttribute("aria-label", "Candle style");
  const tools = el("div", { className: "tools" }, select(options.map(([m, x]) => [`${m}|${x}`, `${x.split("|").pop()} · ${MARKETS[m]}`]), `${market}|${symbol}`, (v) => { const i = v.indexOf("|"); to(v.slice(0, i), v.slice(i + 1), tf); }),
    el("div", { className: "seg", role: "group", "aria-label": "Timeframe" }, st.timeframes.map((t) => el("button", { type: "button", "aria-pressed": String(t === tf), onclick: () => to(market, symbol, t) }, t))), el("span", { className: "grow" }), state, looks, pop("Layers", layers), pop("Draw", drawer), pop("Alert", alerter));
  let tab = "Signal";
  const tabs = el("div", { className: "tabs", role: "tablist" }, ["Signal", "Explain", "Risk"].map((t) => el("button", { type: "button", role: "tab", "aria-selected": String(t === tab), onclick: () => { tab = t; for (const b of tabs.children) b.setAttribute("aria-selected", String(b.textContent === t)); panel(); } }, t)));
  fill(place, el("div", { className: "work" }, el("div", { className: "stage" }, demo && el("p", { className: "demo-banner", style: "margin:0;border-radius:0" }, "DEMO. These prices are made up. ", link("Leave the demo", `#/chart/${market}/${encodeURIComponent(symbol)}/${tf}`, "")), tools, el("div", { className: "plot" }, plot, el("div", { className: "over" }, el("div", { className: "ticker" }, now, moved), legend))), el("aside", { className: "side", "aria-label": "Analysis" }, tabs, body)));
  body.append(busy("Reading prices and working out the zones…"));

  let chart = null, pointing = false, candles = null, volume = null, over = null, timer = null, gone = false, series = {};
  const clock = (t, o) => new Date(t * 1000).toLocaleString(undefined, { timeZone: zone, ...o });
  const bar = (c) => ({ time: c[0], open: c[1], high: c[2], low: c[3], close: c[4] }), vol = (c) => ({ time: c[0], value: c[5], color: fade(color(c[4] >= c[1] ? "--up" : "--down"), 0.35) });

  function build() {
    const range = chart?.timeScale().getVisibleLogicalRange(); chart?.remove();
    const a = s.a, up = color("--up"), down = color("--down"), soft = color("--soft"), grid = color("--grid"), digits = Math.max(2, Math.min(8, a.price >= 1 ? 2 : 3 - Math.floor(Math.log10(a.price))));
    chart = LWC.createChart(plot, { autoSize: true, layout: { background: { color: color("--page") }, textColor: soft, fontFamily: '"Anek Latin", system-ui, sans-serif', fontSize: 13, panes: { separatorColor: color("--line") } }, grid: { vertLines: { color: grid }, horzLines: { color: grid } }, crosshair: { mode: 0 },
      rightPriceScale: { borderColor: color("--line") }, timeScale: { borderColor: color("--line"), timeVisible: tf !== "1D", rightOffset: 8, tickMarkFormatter: (t, kind) => (kind < 3 ? clock(t, kind === 0 ? { year: "numeric" } : kind === 1 ? { month: "short" } : { day: "numeric", month: "short" }) : clock(t, { hour: "2-digit", minute: "2-digit", hour12: false })) },
      localization: { timeFormatter: (t) => clock(t, tf === "1D" ? { dateStyle: "medium" } : { dateStyle: "medium", timeStyle: "short" }) } });
    const style = keep.get("style", "bars"), priceFormat = { type: "price", precision: digits, minMove: 10 ** -digits };
    candles = style === "bars" ? chart.addSeries(LWC.BarSeries, { upColor: up, downColor: down, openVisible: true, thinBars: false, priceFormat })
      : chart.addSeries(LWC.CandlestickSeries, { upColor: style === "hollow" ? "transparent" : up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down, priceFormat });
    candles.setData(s.data.map(bar)); volume = null; series = {};
    candles.priceScale().applyOptions({ scaleMargins: { top: Math.min(0.32, 95 / Math.max(plot.clientHeight, 1)), bottom: 0.06 } });      // room for the price and OHLC text
    if (s.on.volume && a.has_volume) { volume = chart.addSeries(LWC.HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false }); volume.priceScale().applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } }); volume.setData(s.data.map(vol)); }
    const L = a.lines, pts = (v) => a.candles.map((c, i) => (v[i] == null ? { time: c[0] } : { time: c[0], value: v[i] }));
    const line = (v, c, pane = 0, more = {}) => { const x = chart.addSeries(LWC.LineSeries, { color: c, lineWidth: 1.5, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false, ...more }, pane); x.setData(pts(v)); return x; };
    if (s.on.ema) { line(L.ema_fast, "#d28e05"); line(L.ema_slow, "#9887ef"); }
    if (s.on.vwap && a.has_volume) line(L.vwap, "#e24d8b");
    if (s.on.bb) { line(L.bb_low, soft, 0, { lineStyle: 1 }); line(L.bb_high, soft, 0, { lineStyle: 1 }); }
    let pane = 1;
    if (s.on.rsi) { const x = line(L.rsi, color("--ink"), pane++); for (const p of [30, 70]) x.createPriceLine({ price: p, color: soft, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "" }); series.RSI = L.rsi; }
    if (s.on.macd) { const h = chart.addSeries(LWC.HistogramSeries, { lastValueVisible: false, priceLineVisible: false }, pane); h.setData(a.candles.map((c, i) => ({ time: c[0], value: L.macd_hist[i], color: fade(color(L.macd_hist[i] >= 0 ? "--up" : "--down"), 0.5) }))); line(L.macd, color("--ink"), pane); line(L.macd_signal, "#d28e05", pane++); series.MACD = L.macd; }
    if (s.on.atr) { line(L.atr, color("--ink"), pane++); series.ATR = L.atr; }
    chart.panes().forEach((p, i) => p.setStretchFactor(i ? 1 : 5));
    over = new Overlay(s); candles.attachPrimitive(over);
    chart.subscribeCrosshairMove((m) => { pointing = !!m.time; hover(m); if (s.half?.b && m.point) { s.half.b = spot(m); over.redraw(); } });
    range ? chart.timeScale().setVisibleLogicalRange(range) : chart.timeScale().setVisibleLogicalRange({ from: s.data.length - Math.min(160, plot.clientWidth / 6), to: s.data.length + 8 });
    hover({});
  }
  let shownPrice = null, calm = null;
  /* The live price. A change is shown by an arrow and a short highlight, not by colour alone. */
  function ticker(p, label, asked) {
    if (shownPrice != null && p !== shownPrice) {
      const up = p > shownPrice; now.className = `now ${up ? "up" : "down"} flash`; now.dataset.way = up ? "▲" : "▼";
      clearTimeout(calm); calm = setTimeout(() => now.classList.remove("flash"), 450);
    }
    shownPrice = p; now.textContent = price(p);
    moved.textContent = `${label} · ${new Date(asked * 1000).toLocaleTimeString()}`;
  }
  const spot = (m) => { const i = Math.max(0, Math.min(s.data.length - 1, Math.round(chart.timeScale().coordinateToLogical(m.point.x)))); return { t: s.data[i][0], p: candles.coordinateToPrice(m.point.y) }; };
  function hover(m) {
    const i = m.time ? s.data.findIndex((c) => c[0] === m.time) : s.data.length - 1, c = s.data[i]; if (!c) return;
    const ch = 100 * (c[4] / c[1] - 1), more = Object.entries(series).map(([k, v]) => (v[i] == null ? "" : `  ${k} ${v[i].toFixed(k === "RSI" ? 0 : 2)}`)).join("");
    legend.classList.toggle("idle", !m.time);
    fill(legend, el("b", {}, `${symbol.split("|").pop()} ${tf} `), clock(c[0], tf === "1D" ? { dateStyle: "medium" } : { dateStyle: "medium", timeStyle: "short" }), el("br"), `O ${price(c[1])}  H ${price(c[2])}  L ${price(c[3])}  C ${price(c[4])}  `, el("span", { className: `mark ${ch >= 0 ? "up" : "down"}` }, `${ch >= 0 ? "▲" : "▼"} ${pct(ch)}`), s.a.has_volume ? `  Vol ${fmt(c[5], { notation: "compact", maximumFractionDigits: 1 })}` : "", more);
  }

  /* drawing. The library treats two quick clicks as a double-click and drops one, so clicks are read directly. */
  let pressed = null;
  plot.addEventListener("pointerdown", (e) => (pressed = [e.clientX, e.clientY]));
  plot.addEventListener("click", (e) => { if (!pressed || Math.hypot(e.clientX - pressed[0], e.clientY - pressed[1]) > 6) return; const r = plot.getBoundingClientRect(); place1({ point: { x: e.clientX - r.left, y: e.clientY - r.top } }); });
  const store = () => send("/api/drawings", { market, symbol, items: s.draw });
  function place1(m) {
    if (!s.tool || !candles || m.point.y > chart.panes()[0].getHeight()) return;
    const at = spot(m), need = TOOLS.find((t) => t[0] === s.tool)[2];
    if (need === 1) { s.draw.push({ type: s.tool, a: at, text: s.note }); s.tool = null; store().catch((e) => toast(e.message, true)); }
    else if (!s.half) s.half = { type: s.tool, a: at, b: at };
    else { s.draw.push({ ...s.half, b: at }); s.half = null; s.tool = null; store().catch((e) => toast(e.message, true)); }
    plot.style.cursor = s.tool ? "crosshair" : ""; over.redraw();
  }
  function drawer() {
    const text = el("input", { placeholder: "Text for a note", value: s.note, oninput: () => (s.note = text.value) });
    return [el("h2", {}, "Draw on the chart"), muted("Choose a tool, then click the chart. Lines, rectangles and Fibonacci need two clicks. Drawings are saved for this symbol."), el("div", { className: "actions" }, TOOLS.map(([k, n, c]) => button(n, () => { s.tool = k; s.half = null; plot.style.cursor = "crosshair"; shut(); toast(`${n}: click ${c === 1 ? "once" : "two points"} on the chart.`); }))), field("Note text", text),
      s.draw.length ? el("ul", {}, s.draw.map((d, i) => el("li", {}, `${TOOLS.find((t) => t[0] === d.type)[1]}${d.text ? `: ${d.text}` : ""} at ${price(d.a.p)} `, button("Remove", async () => { s.draw.splice(i, 1); await store(); over.redraw(); shut(); })))) : muted("No drawings yet.")];
  }
  function layers() {
    return [el("h2", {}, "Show on the chart"), LAYERS.map(([k, n, why]) => { const i = el("input", { type: "checkbox", checked: !!s.on[k], onchange: () => { s.on[k] = +i.checked; keep.set("layers", s.on); if (s.a) build(); } }); return el("label", { className: "tick" }, i, el("span", {}, n, why && el("br"), why && el("small", {}, why))); })];
  }
  function alerter() {
    const p = el("input", { type: "number", step: "any", value: s.a ? Number(s.a.price.toPrecision(6)) : "" }), side = select([["above", "rises above"], ["below", "falls below"]], "above");
    return [el("h2", {}, "Price alert"), el("div", { className: "fields" }, field(`When ${symbol.split("|").pop()}`, side), field("Price", p)), button("Set alert", async () => { if (demo) throw new Error("Alerts are off for made-up prices."); await send("/api/alerts", { market, symbol, side: side.value, price: +p.value }); shut(); toast("Alert set. The app must be running for it to work."); }, { className: "main" }), muted("See and remove alerts in Settings.")];
  }

  /* the panel */
  function panel() {
    if (!s.a) return;
    fill(body, ...({ Signal: signal, Explain: explain, Risk: riskForm }[tab]()));
  }
  function signal() {
    const a = s.a, d = a.decision, p = d.plan, live = a.signals.filter((x) => !x.done), good = d.parts.filter((x) => x[2] && x[1] / x[2] >= 0.6), bad = d.parts.filter((x) => !x[2] || x[1] / x[2] <= 0.3), no = d.decision === "NO TRADE", w = d.side === 1 ? "buy" : "sell";
    const sim = d.similar || a.similar, facts = (list) => el("ul", {}, list.map((x) => el("li", {}, el("b", {}, `${x[0]}: `), x[3], ".")));
    const out = [verdict(d, el("div", { className: "hero" }, call(d.decision)), pull(d.scores.buy, d.scores.sell, st.params.find((x) => x.name === "gate.min_score").value), muted("These scores count agreeing conditions. They are NOT a probability of winning."), muted(`Decided when the candle closed at ${when(d.time)}. Data: ${a.label}, ${a.source}.`),
      no ? [el("ul", { className: "fails" }, d.fails.map(([t, x]) => el("li", {}, el("b", {}, `${t}. `), x)))] : [
        el("div", { className: "levels" }, ["Setup", SETUPS[d.setup], "Entry zone", `${price(Math.min(p.entry, p.entry_far))} to ${price(Math.max(p.entry, p.entry_far))}`, "Stop loss", price(p.stop), "Target 1", `${price(p.t1)} (${p.rr.toFixed(1)}R)`, "Target 2", `${price(p.t2)} (${p.rr2.toFixed(1)}R)`, "Reward to risk", `${p.rr.toFixed(2)} to 1, or ${p.rr_net.toFixed(2)} after costs`].map((x) => el("span", {}, x))),
        el("h3", {}, "This idea is wrong if"), el("p", {}, `A candle closes ${d.side === 1 ? "below" : "above"} ${price(p.stop)}, or structure turns ${d.side === 1 ? "down" : "up"}, before entry. The entry stays valid for 3 candles.`),
        el("div", { className: "actions" }, button("Work out size", () => { tab = "Risk"; for (const b of tabs.children) b.setAttribute("aria-selected", String(b.textContent === tab)); panel(); }, { className: "main" }))])];
    out.push(box(`Why it scores ${d.score.toFixed(0)} of 100 to ${w}`, good.length > 0 && [el("h3", {}, `Reasons for a ${w}`), facts(good)], bad.length > 0 && [el("h3", {}, "Reasons against"), facts(bad)],
      el("details", {}, el("summary", {}, "All parts of the score"), el("ul", { className: "parts" }, d.parts.map(([n, v, m, x]) => el("li", {}, el("span", {}, n), el("span", {}, m ? `${v.toFixed(1)} of ${m.toFixed(0)}` : v.toFixed(0)), el("span", { className: "meter" }, el("i", { style: `width:${m ? (100 * v) / m : 0}%` })), el("small", {}, x)))))));
    if (d.setup) out.push(box("Similar setups in the past", !sim ? muted("Not available for made-up data.") : !sim.tested ? [muted("No backtest has been run for this chart yet."), link("Run the backtest", `#/backtest/${market}/${encodeURIComponent(symbol)}/${tf}`)] : !sim.trades ? muted(`No past trade of this type in the locked test data (score ${sim.band}).`) :
      [el("p", {}, `${sim.trades} trades with a score of ${sim.band}. ${sim.enough ? `Won ${sim.win_rate.toFixed(0)}% (likely range ${sim.win_low.toFixed(0)} to ${sim.win_high.toFixed(0)}%), average ${rText(sim.average_r)}, profit factor ${sim.profit_factor?.toFixed(2) ?? NA}.` : "Too few to judge."}`), muted("Locked test data only, costs included.")]));
    if (live.length) out.push(box("Signals still running", live.map((x) => el("p", {}, call(x.decision), ` from ${when(x.time)}. Entry ${price(x.plan.entry)}, stop ${price(x.plan.stop)}. `, x.events.length ? x.events.map((e) => e.event).join(", ") : "Waiting for entry"))));
    out.push(box("Market", chips(a.trends), market === "crypto" && el("p", {}, a.funding == null ? "Funding: not available from this source." : `Funding ${(a.funding * 100).toFixed(4)}% per period. ${a.funding > 0 ? "Longs pay shorts." : "Shorts pay longs."}`), market === "crypto" && el("p", {}, a.oi ? `Open interest is ${a.oi.text}.` : "Open interest: not available from this source."), market === "crypto" && muted("Liquidations: not available from this source."), !a.has_volume && muted("This index has no volume of its own, so volume is left out of the score."), muted(a.hours, ". ", a.label_why, ".")));
    out.push(mineBox());
    return out;
  }
  const verdict = (d, ...rest) => el("section", { className: `call ${d.decision === "BUY" ? "up" : d.decision === "SELL" ? "down" : ""}` }, ...rest);
  function mineBox() {
    const c = s.coin, list = s.mine || [];
    if (!st.keys.COINSWITCH_API_KEY) return market === "crypto" ? box("Your CoinSwitch account", muted("Connect it to see your own position on this chart."), link("Connect", "#/portfolio")) : "";
    if (market !== "crypto") return "";
    return box("Your CoinSwitch account", s.mineError ? note(s.mineError) : !c && !list.length && !s.orders?.length ? muted(`You hold no ${symbol.replace("USDT", "")} there.`) : [c && el("p", {}, `You hold ${fmt(c.quantity, { maximumFractionDigits: 8 })} ${c.currency}, worth ${inr(c.value)}. `, mark(c.pnl, inr)), list.map((p) => el("p", {}, `${p.side === "LONG" ? "Long" : "Short"} future, ${fmt(p.leverage)}×, entry ${price(p.entry)}. `, mark(p.pnl, usdt), p.liquidation ? ` Liquidation ${price(p.liquidation)}.` : "")), (s.orders || []).map((o) => el("p", {}, `Open ${o.side.toLowerCase()} order: ${fmt(o.quantity, { maximumFractionDigits: 8 })} at ${price(o.price)}.`))]);
  }
  function explain() {
    const place2 = el("div", {}, busy("Writing the explanation…"));
    load(`/api/insight?${q}`).then((x) => {
      const t = x.text;
      fill(place2, box("In simple English", muted(`Data time: ${when(x.data_time)}. Data: ${x.label}. ${x.author}.`), x.note && note(x.note), [["Trend", t.trend], ["Key levels", t.key_levels], ["Bullish case", t.bullish_case], ["Bearish case", t.bearish_case]].map(([h, v]) => [el("h3", {}, h), el("p", {}, v)]), el("h3", {}, "Main risks"), el("ul", {}, t.risks.map((r) => el("li", {}, r)))), box(null, muted("It only repeats what the rules calculated. It knows no news and makes no predictions.")));
    }).catch((e) => fill(place2, problem(e, panel)));
    return [place2];
  }
  function riskForm() {
    const a = s.a, d = a.decision, p = d.plan, n = (v) => el("input", { type: "number", step: "any", value: v }), r = (v) => Number(v.toPrecision(7));
    const f = { side: select([["1", "Buy"], ["-1", "Sell"]], String(d.side)), entry: n(r(p.entry)), stop: n(r(p.stop)), t1: n(r(p.t1)), t2: n(r(p.t2)), account: n(st.choices.account[market]), risk: n(st.params.find((x) => x.name === "risk.risk_pct").value), leverage: n(market === "crypto" ? st.choices.leverage : 1) }, out = el("div", {}), why = el("textarea", { rows: 2, placeholder: "Why this trade? Saved in your journal" });
    let size = 0, asked = 0;
    const work = async () => {
      const mine = ++asked;
      try {
        const x = await load(`/api/size?market=${market}&symbol=${encodeURIComponent(symbol)}&side=${f.side.value}&entry=${f.entry.value}&stop=${f.stop.value}&target=${f.t1.value}&account=${f.account.value}&risk_pct=${f.risk.value}&leverage=${f.leverage.value || 1}`);
        if (mine !== asked) return;                         // a newer number was typed meanwhile
        size = x.size;
        fill(out, el("div", { className: "tiles" }, tile("Size", fmt(x.size, { maximumFractionDigits: 6 }), market === "crypto" ? symbol.replace("USDT", "") : "shares or units"), tile("Loss if stopped", money[market](x.loss), "costs included"), tile("Gain at target 1", money[market](x.gain), "after costs"), tile("Position value", money[market](x.value)), market === "crypto" && tile("Margin needed", money[market](x.margin)), x.liquidation && tile("Liquidation, estimate", price(x.liquidation))), ...x.warnings.map((w) => note(w)));
      } catch (e) { if (mine === asked) { size = 0; fill(out, note(e.message)); } }
    };
    for (const i of Object.values(f)) i.oninput = work;
    work();
    const go = (now) => async () => { if (demo) throw new Error("Paper trades are off for made-up prices."); if (!size) throw new Error("Fix the size first."); await send("/api/paper", { market, symbol, tf, size, market_entry: now, note: why.value, plan: { side: +f.side.value, entry: +f.entry.value, stop: +f.stop.value, t1: +f.t1.value, t2: +f.t2.value } }); toast("Paper trade opened. No real money is involved.", false, "#/paper"); };
    return [box("Position size", muted(d.decision === "NO TRADE" ? "The rules say NO TRADE right now. These numbers are only a starting point for your own calculation." : "Filled in from the signal. You can change every number."), el("div", { className: "fields" }, field("Direction", f.side), field("Entry", f.entry), field("Stop loss", f.stop), field("Target 1", f.t1), field("Target 2", f.t2), field("Account", f.account), field("Risk %", f.risk), market === "crypto" && field("Leverage", f.leverage)),
      market === "crypto" && s.wallet != null && el("div", { className: "actions" }, button(`Use my CoinSwitch balance (${usdt(s.wallet)})`, () => { f.account.value = s.wallet; return work(); })), out), box("Paper trade", muted("Practice only. This app cannot place real orders."), why, el("div", { className: "actions" }, button("Enter now at this price", go(true), { className: "main" }), button("Wait for the entry price", go(false))))];
  }

  /* data */
  async function read() {
    const a = await load(`/api/chart?${q}`); if (gone) return;
    s.a = a; s.data = a.forming ? [...a.candles, a.forming.slice(0, 6)] : a.candles; s.time = a.decision.time;
    fill(state, badge(a.label, a.label_why)); ticker(a.price, a.label, a.asked); build(); if (tab !== "Risk") panel();
  }
  async function account() {
    if (market !== "crypto" || demo || !st.keys.COINSWITCH_API_KEY) return;
    try {
      const p = await load("/api/portfolio"); if (gone) return;
      s.mineError = p.spot && !p.spot.ok && !p.futures.ok ? p.spot.message : p.message;
      s.coin = p.spot?.ok ? p.spot.holdings.find((h) => h.currency + "USDT" === symbol) : null; s.mine = p.futures?.ok ? p.futures.positions.filter((x) => x.symbol === symbol) : []; s.wallet = p.futures?.ok ? p.futures.wallet_available : null; s.orders = p.orders?.ok ? p.orders.list.filter((o) => o.symbol.replace("/", "") === symbol) : [];
    } catch (e) { s.mineError = e.message; }
    over?.redraw(); if (tab === "Signal") panel();
  }
  let ticking = false, wait = 1;
  async function tick() {
    if (ticking || document.hidden || !s.a) return; ticking = true;
    try {
      const t = await load(`/api/tail?${q}`); if (gone) return;
      fill(state, badge(t.label, t.label_why));
      wait = t.wait;
      if (t.last_close !== s.time) { await read(); return; }
      if (t.forming) { const c = t.forming; s.data.at(-1)[0] === c[0] ? (s.data[s.data.length - 1] = c) : s.data.push(c); s.a.price = c[4]; candles.update(bar(c)); volume?.update(vol(c)); ticker(c[4], t.label, t.asked); if (!pointing) hover({}); }
    } catch (e) { fill(state, badge("STALE", e.message)); } finally { ticking = false; }
  }
  try { s.draw = demo ? [] : await load(`/api/drawings?market=${market}&symbol=${encodeURIComponent(symbol)}`); await read(); account(); } catch (e) {
    fill(state, badge("NO DATA"));
    const fix = e.code === "blocked" ? button("Use Binance spot prices instead", async () => { await send("/api/settings", { crypto_source: "binance-spot" }); await status(true); show(place, [market, symbol, tf]); }) : e.code === "no_key" || e.code === "refused" ? link("Set up this market", "#/settings") : button("Try again", () => show(place, [market, symbol, tf]));
    fill(body, box("No prices", note(e.message), el("div", { className: "actions" }, fix, link("See it with made-up prices", `#/chart/${market}/${encodeURIComponent(symbol)}/${tf}/demo`))));
  }
  const again = async () => { await tick(); if (!gone) timer = setTimeout(again, 1000 * wait); };
  timer = setTimeout(again, 1000);
  const wake = () => { if (!document.hidden) tick(); };
  document.addEventListener("visibilitychange", wake);
  const mineTimer = setInterval(() => !document.hidden && account(), 30000);
  return () => { gone = true; clearTimeout(timer); clearInterval(mineTimer); document.removeEventListener("visibilitychange", wake); chart?.remove(); };
}
