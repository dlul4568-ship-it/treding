/* The chart screen: candles, indicators, automatic zones, your drawings, and the panel beside it. */
import * as LWC from "/static/vendor/lightweight-charts.mjs";
import { outcome, DEFAULT_TF, change, $, fill, el, load, send, keep, status, color, price, fmt, pct, rText, when, trend, call, badge, note, muted, box, button, link, field, select, toast, busy, problem, mark, chips, pull, SETUPS, MARKETS, NA } from "/static/core.js";

const LAYERS = [["pattern", "Chart pattern", "The shape price is making, such as a triangle or a double top."], ["zones", "Support and resistance", "Areas where price turned more than once."], ["blocks", "Order blocks", "The last opposite candle before a strong break."], ["gaps", "Fair value gaps", "Gaps left by a fast move."],
  ["liquidity", "Liquidity levels", "Past highs and lows where stops probably sit."], ["sweeps", "Liquidity sweeps", "Price poked past a level and closed back."], ["events", "Structure breaks", "BOS: the trend goes on. CHoCH: a possible turn."],
  ["calls", "BUY or SELL", "The result on the last closed candle, and every past signal."], ["plans", "Signal prices", "Entry, stop and targets of a running signal."], ["volume", "Volume"], ["ema", "EMA 20 and 50"], ["vwap", "VWAP"], ["bb", "Bollinger Bands"], ["rsi", "RSI"], ["macd", "MACD"], ["atr", "ATR"]];
const START = { calls: 1, pattern: 1, zones: 1, blocks: 1, gaps: 0, liquidity: 0, sweeps: 1, events: 1, plans: 1, volume: 1, ema: 1, vwap: 0, bb: 0, rsi: 1, macd: 0, atr: 0 };
const TOOLS = [["trend", "Trend line", 2], ["level", "Horizontal line", 1], ["box", "Rectangle", 2], ["fib", "Fibonacci", 2], ["text", "Text note", 1]];
const fade = (hex, a) => hex + Math.round(a * 255).toString(16).padStart(2, "0");

const FONT = '12.5px "Anek Latin", system-ui, sans-serif';

/* Everything drawn on top of the candles that the chart library does not have. */
export class Overlay {
  constructor(state) {
    this.s = state;
    const view = (order, paint) => ({ zOrder: () => order, renderer: () => ({ draw: (target) => target.useMediaCoordinateSpace(({ context, mediaSize }) => paint(context, mediaSize)) }) });
    this.views = [view("bottom", (g, size) => this.areas(g, size)), view("top", (g, size) => this.lines(g, size))];
  }
  attached({ chart, series, requestUpdate }) { this.chart = chart; this.series = series; this.redraw = requestUpdate; }
  updateAllViews() {}
  paneViews() { return this.views; }
  /* The time left, under the live price on the scale. */
  priceAxisViews() { return [this.clock ||= { coordinate: () => (this.y(this.s.data.at(-1)?.[4]) ?? -99) + 20, text: () => this.s.left || "", textColor: () => color("--ink"), backColor: () => color("--line"), visible: () => !!this.s.left, tickVisible: () => false }]; }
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
  /* A filled tag for a signal, an outlined one for a lean. */
  call(g, text, x, y, side, hollow, width) {
    if (x == null || y == null) return;
    const c = color(side === 1 ? "--up" : "--down"); g.font = `700 ${FONT}`;
    const w = g.measureText(text).width + 16, l = Math.max(4, Math.min(width - w - 4, x - w / 2)), t = side === 1 ? y + 8 : y - 30;
    g.beginPath(); g.roundRect(l, t, w, 22, 7); g.fillStyle = hollow ? color("--page") : c; g.fill(); g.strokeStyle = c; g.lineWidth = 1.5; g.stroke(); g.lineWidth = 1;
    g.fillStyle = hollow ? c : color("--page"); g.textBaseline = "middle"; g.fillText(text, l + 8, t + 11.5); this.used.push([l, t, l + w, t + 22]);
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
    const { a, on, draw, half } = this.s; if (!a) return;
    this.used = []; g.lineWidth = 1;
    const up = color("--up"), down = color("--down"), soft = color("--soft"), ink = color("--ink"), warn = color("--warn");
    const seg = (x1, y1, x2, y2, c, dash = [], w = 1) => { if ([x1, y1, x2, y2].some((v) => v == null)) return; g.save(); g.strokeStyle = c; g.lineWidth = w; g.setLineDash(dash); g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); g.restore(); };
    const plan = (name, p, c, dash) => { const y = this.y(p); if (y == null || y < 0 || y > height) return; seg(0, y, width, y, c, dash); this.say(g, `${name} ${price(p)}`, 12, y, c); };
    if (on.calls) {
      const d = a.decision, none = d.decision === "NO TRADE", side = none ? d.lean.side : d.side, c = a.candles.at(-1);
      if (side) this.call(g, `${side === 1 ? "▲ BUY" : "▼ SELL"}${none ? " lean" : ""}`, this.x(c[0]), this.y(side === 1 ? c[3] : c[2]), side, none, width);
      for (const x of a.signals.slice(0, 12)) { const k = a.candles.find((y) => y[6] === x.time); if (k) this.call(g, x.side === 1 ? "▲ BUY" : "▼ SELL", this.x(k[0]), this.y(x.side === 1 ? k[3] : k[2]), x.side, false, width); }
    }
    if (on.plans) {
      for (const s of a.signals.filter((x) => !x.done)) { const w = s.side === 1 ? "Buy" : "Sell"; plan(`${w} entry`, s.plan.entry, ink, []); plan(`${w} stop`, s.plan.stop, warn, [6, 4]); plan("Target 1", s.plan.t1, soft, [6, 4]); plan("Target 2", s.plan.t2, soft, [6, 4]); }
    }
    if (on.liquidity) {
      for (const v of a.liquidity) { const y = this.y(v.price), x = Math.max(0, this.x(v.from) ?? 0); seg(x, y, width, y, fade(soft, 0.9), [3, 4]); if (y != null) this.tags.push([v.source === "swing" ? `Liquidity ${v.kind === "H" ? "above" : "below"}` : `${v.source[0].toUpperCase()}${v.source.slice(1)} ${v.kind === "H" ? "high" : "low"}`, y]); }
      for (const q of a.equals.filter((x) => x.state === "active")) { const y = this.y(q.price), x = this.x(q.from); seg(x, y, this.x(q.to), y, ink, [], 1.5); if (y != null && x != null) this.say(g, `Equal ${q.kind === "H" ? "highs" : "lows"}`, x, y + (q.kind === "H" ? -11 : 11), ink); }
    }
    if (on.pattern && a.pattern) {
      for (const [i, l] of a.pattern.lines.entries()) { const x1 = this.x(l.from), x2 = this.x(l.to), y1 = this.y(l.a), y2 = this.y(l.b); seg(x1, y1, x2, y2, ink, [], 2); if (!i && x1 != null && y1 != null) this.say(g, a.pattern.name, Math.max(6, x1), y1 + (l.a >= a.price ? -12 : 12), ink); }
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

/* Full screen. It stays on while you change the coin or timeframe. */
let wide = false;
const phone = matchMedia("(pointer: coarse)").matches;
async function full(on) {
  wide = on; document.body.classList.toggle("wide", on);
  for (const b of document.querySelectorAll(".turn")) name(b);
  if (!on) { try { screen.orientation.unlock(); } catch { /* not locked */ } if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); return; }
  try { await document.documentElement.requestFullscreen({ navigationUI: "hide" }); } catch { /* iPhones have no full screen for pages: the chart still fills the window */ }
  try { await screen.orientation.lock("landscape"); } catch { if (phone && innerHeight > innerWidth) toast("Now turn your phone sideways to see the wide chart."); }
}
const name = (b) => { b.textContent = wide ? "✕ Exit" : phone ? "⟳ Rotate" : "⤢"; b.title = wide ? "Leave full screen" : "Full screen"; b.setAttribute("aria-label", b.title); b.setAttribute("aria-pressed", String(wide)); };
document.addEventListener("fullscreenchange", () => { if (wide && !document.fullscreenElement) full(false); });

const STYLES = [["candles", "Candles"], ["bars", "Bars"], ["hollow", "Hollow candles"]];
const two = (n) => String(n).padStart(2, "0");
/* 4:05, 1:04:05 or 2d 3h */
const countdown = (left) => { const n = Math.max(0, Math.ceil(left)), h = Math.floor(n / 3600), m = Math.floor(n / 60) % 60; return h >= 24 ? `${Math.floor(h / 24)}d ${h % 24}h` : h ? `${h}:${two(m)}:${two(n % 60)}` : `${m}:${two(n % 60)}`; };

export async function show(place, [market, symbol, tf, extra]) {
  const st = await status(), known = st.choices.watch;
  if (!symbol) [market, symbol] = [keep.get("chart", null)].find((x) => x && MARKETS[x[0]]) || known.find(([m]) => m === "crypto") || known[0] || ["crypto", "BTCUSDT"];
  tf = [tf, keep.get("tf", DEFAULT_TF)].find((t) => st.timeframes.includes(t)) || DEFAULT_TF;
  const demo = extra === "demo";
  if (!demo) keep.set("chart", [market, symbol]);
  const s = { on: { ...START, ...keep.get("layers", {}) }, draw: [], half: null, tool: null, a: null, data: [], note: "" };
  const q = `market=${market}&symbol=${encodeURIComponent(symbol)}&tf=${tf}${demo ? "&demo=true" : ""}`, to = (m, x, t) => (location.hash = `#/chart/${m}/${encodeURIComponent(x)}/${t}${demo ? "/demo" : ""}`);
  const plot = el("div", { className: "canvas" }), legend = el("div", { className: "legend" }), now = el("strong", { className: "now" }), moved = el("span", { className: "muted" }), state = el("span", {}, badge("Loading")), says = el("span", { className: "says" }), closing = el("div", { className: "closing", role: "timer" }), shape = el("div", { className: "closing" }), body = el("div", {}), pops = {};
  const options = known.some(([m, x]) => m === market && x === symbol) ? known : [[market, symbol], ...known];
  const pop = (name, build) => { const b = el("button", { type: "button", "aria-expanded": "false" }, name); b.onclick = () => { const was = pops.now; pops.node?.remove(); pops.now = null; for (const x of tools.querySelectorAll("[aria-expanded]")) x.setAttribute("aria-expanded", "false"); if (was !== name) { pops.now = name; pops.node = el("div", { className: "pop" }, build()); tools.append(pops.node); b.setAttribute("aria-expanded", "true"); } }; return b; };
  const shut = () => { pops.node?.remove(); pops.now = null; };
  const looks = select(STYLES, keep.get("shape", "candles"), (v) => { keep.set("shape", v); if (s.a) build(); }); looks.className = "style"; looks.setAttribute("aria-label", "Candle style");
  const turn = el("button", { type: "button", className: "turn", onclick: () => full(!wide) }); name(turn);
  const tools = el("div", { className: "tools" }, select(options.map(([m, x]) => [`${m}|${x}`, x.split("|").pop()]), `${market}|${symbol}`, (v) => { const i = v.indexOf("|"); to(v.slice(0, i), v.slice(i + 1), tf); }),
    el("div", { className: "seg", role: "group", "aria-label": "Timeframe" }, st.timeframes.map((t) => el("button", { type: "button", "aria-pressed": String(t === tf), onclick: () => { keep.set("tf", t); to(market, symbol, t); } }, t))), el("span", { className: "grow" }), state, looks, pop("Layers", layers), pop("Draw", drawer), pop("Alert", alerter), turn);
  let tab = ["Signal", "Explain"].find((t) => t === keep.get("tab", "")) || "Signal";
  const tabs = el("div", { className: "tabs", role: "tablist" }, ["Signal", "Explain"].map((t) => el("button", { type: "button", role: "tab", "aria-selected": String(t === tab), onclick: () => { tab = t; keep.set("tab", t); for (const b of tabs.children) b.setAttribute("aria-selected", String(b.textContent === t)); panel(); } }, t)));
  fill(place, el("div", { className: "work" }, el("div", { className: "stage" }, demo && el("p", { className: "demo-banner", style: "margin:0;border-radius:0" }, "DEMO. These prices are made up. ", link("Leave the demo", `#/chart/${market}/${encodeURIComponent(symbol)}/${tf}`, "")), tools, el("div", { className: "plot" }, plot, el("div", { className: "over" }, el("div", { className: "ticker" }, now, says, moved), closing, shape, legend))), el("aside", { className: "side", "aria-label": "Analysis" }, tabs, body)));
  body.append(busy("Reading prices and working out the zones…"));

  let chart = null, pointing = false, candles = null, volume = null, over = null, timer = null, zooming = null, gone = false, series = {};
  const clock = (t, o) => new Date(t * 1000).toLocaleString(undefined, o);
  const bar = (c) => ({ time: c[0], open: c[1], high: c[2], low: c[3], close: c[4] }), vol = (c) => ({ time: c[0], value: c[5], color: fade(color(c[4] >= c[1] ? "--up" : "--down"), 0.35) });

  function build() {
    const range = chart?.timeScale().getVisibleLogicalRange(); chart?.remove();
    const a = s.a, up = color("--up"), down = color("--down"), soft = color("--soft"), grid = color("--grid"), digits = Math.max(2, Math.min(8, a.price >= 1 ? 2 : 3 - Math.floor(Math.log10(a.price))));
    chart = LWC.createChart(plot, { autoSize: true, layout: { background: { color: color("--page") }, textColor: soft, fontFamily: '"Anek Latin", system-ui, sans-serif', fontSize: 13, panes: { separatorColor: color("--line") } }, grid: { vertLines: { color: grid }, horzLines: { color: grid } }, crosshair: { mode: 0 },
      rightPriceScale: { borderColor: color("--line") }, timeScale: { borderColor: color("--line"), timeVisible: tf !== "1D", rightOffset: 8, tickMarkFormatter: (t, kind) => (kind < 3 ? clock(t, kind === 0 ? { year: "numeric" } : kind === 1 ? { month: "short" } : { day: "numeric", month: "short" }) : clock(t, { hour: "2-digit", minute: "2-digit", hour12: false })) },
      localization: { timeFormatter: (t) => clock(t, tf === "1D" ? { dateStyle: "medium" } : { dateStyle: "medium", timeStyle: "short" }) } });
    const style = keep.get("shape", "candles"), priceFormat = { type: "price", precision: digits, minMove: 10 ** -digits };
    candles = style === "bars" ? chart.addSeries(LWC.BarSeries, { upColor: up, downColor: down, openVisible: true, thinBars: false, priceFormat })
      : chart.addSeries(LWC.CandlestickSeries, { upColor: style === "hollow" ? "transparent" : up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down, priceFormat });
    candles.setData(s.data.map(bar)); volume = null; series = {};
    candles.priceScale().applyOptions({ scaleMargins: { top: Math.min(0.38, (plot.clientHeight < 420 ? 74 : 142) / Math.max(plot.clientHeight, 1)), bottom: 0.06 } });      // room for the price and OHLC text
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
    range ? chart.timeScale().setVisibleLogicalRange(range) : chart.timeScale().setVisibleLogicalRange({ from: s.data.length + 8 - Math.max(20, Math.min(1000, keep.get("zoom", 0) || Math.min(160, plot.clientWidth / 6) + 8)), to: s.data.length + 8 });
    chart.timeScale().subscribeVisibleLogicalRangeChange((r) => { clearTimeout(zooming); if (r) zooming = setTimeout(() => keep.set("zoom", Math.round(r.to - r.from)), 500); });
    hover({});
  }
  /* BUY or SELL beside the price: solid for a signal, outlined for a lean. */
  function told(d) {
    const none = d.decision === "NO TRADE", side = none ? d.lean.side : d.side;
    says.className = `says ${side === 1 ? "up" : side === -1 ? "down" : ""}${none ? " lean" : ""}`;
    fill(says, side ? el("b", {}, side === 1 ? "▲ BUY" : "▼ SELL") : el("b", {}, "■ NO LEAN"), side ? (none ? " lean" : " signal") : "");
  }
  /* When the open candle closes, by the exchange's clock and not this device's. */
  function closes() {
    if (gone || !s.a) return;
    const c = s.data.at(-1), left = s.open ? c[6] - (Date.now() / 1000 + s.skew) : null, day = (t) => clock(t, { dateStyle: "medium" });
    s.left = left > 0 ? countdown(left) : "";
    fill(closing, left == null ? (st.markets[market].open ? "Waiting for the next candle" : "Market closed. No candle is open.") : left > 0 ? [`${tf} candle closes in `, el("b", {}, s.left), ` at ${clock(c[6], day(c[6]) === day(Date.now() / 1000) ? { timeStyle: "short" } : { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}`] : `${tf} candle is closing`);
    over?.redraw?.();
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
  /* From when to when a candle ran. */
  const span = (c) => { const long = { dateStyle: "medium", timeStyle: "short" }, day = { dateStyle: "medium" }; return tf === "1D" ? `${clock(c[0], day)}, closes ${clock(c[6], long)}` : `${clock(c[0], long)} to ${clock(c[6], clock(c[0], day) === clock(c[6], day) ? { timeStyle: "short" } : long)}`; };
  function hover(m) {
    const i = m.time ? s.data.findIndex((c) => c[0] === m.time) : s.data.length - 1, c = s.data[i]; if (!c) return;
    const ch = 100 * (c[4] / c[1] - 1), more = Object.entries(series).map(([k, v]) => (v[i] == null ? "" : `  ${k} ${v[i].toFixed(k === "RSI" ? 0 : 2)}`)).join("");
    legend.classList.toggle("idle", !m.time);
    fill(legend, el("b", {}, `${symbol.split("|").pop()} ${tf} `), span(c), el("br"), `O ${price(c[1])}  H ${price(c[2])}  L ${price(c[3])}  C ${price(c[4])}  `, el("span", { className: `mark ${ch >= 0 ? "up" : "down"}` }, `${ch >= 0 ? "▲" : "▼"} ${pct(ch)}`), s.a.has_volume ? `  Vol ${fmt(c[5], { notation: "compact", maximumFractionDigits: 1 })}` : "", more);
  }

  /* drawing. The library treats two quick clicks as a double-click and drops one, so clicks are read directly. */
  let pressed = null;
  plot.addEventListener("pointerdown", (e) => (pressed = [e.clientX, e.clientY]));
  plot.addEventListener("click", (e) => { if (!pressed || Math.hypot(e.clientX - pressed[0], e.clientY - pressed[1]) > 6) return; const r = plot.getBoundingClientRect(); place1({ point: { x: e.clientX - r.left, y: e.clientY - r.top } }); });
  const drawn = `draw:${market}|${symbol}`, store = () => { keep.set(drawn, s.draw); return send("/api/drawings", { market, symbol, items: s.draw }); };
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
    return [el("h2", {}, "Show on the chart"), el("p", { style: "margin:0 0 6px" }, link("What do these mean?", "#/learn", "")), LAYERS.map(([k, n, why]) => { const i = el("input", { type: "checkbox", checked: !!s.on[k], onchange: () => { s.on[k] = +i.checked; keep.set("layers", s.on); if (s.a) build(); } }); return el("label", { className: "tick" }, i, el("span", {}, n, why && el("br"), why && el("small", {}, why))); })];
  }
  function alerter() {
    const p = el("input", { type: "number", step: "any", value: s.a ? Number(s.a.price.toPrecision(6)) : "" }), side = select([["above", "rises above"], ["below", "falls below"]], "above");
    return [el("h2", {}, "Price alert"), el("div", { className: "fields" }, field(`When ${symbol.split("|").pop()}`, side), field("Price", p)), button("Set alert", async () => { if (demo) throw new Error("Alerts are off for made-up prices."); await send("/api/alerts", { market, symbol, side: side.value, price: +p.value }); shut(); toast("Alert set. The app must be running for it to work."); }, { className: "main" }), muted("See and remove alerts in Settings.")];
  }

  /* the panel */
  function panel() {
    if (!s.a) return;
    fill(body, ...({ Signal: signal, Explain: explain }[tab]()));
  }
  function signal() {
    const a = s.a, d = a.decision, p = d.plan, live = a.signals.filter((x) => !x.done), good = d.parts.filter((x) => x[2] && x[1] / x[2] >= 0.6), bad = d.parts.filter((x) => !x[2] || x[1] / x[2] <= 0.3), no = d.decision === "NO TRADE", w = d.side === 1 ? "buy" : "sell";
    const sim = d.similar || a.similar, facts = (list) => el("ul", {}, list.map((x) => el("li", {}, el("b", {}, `${x[0]}: `), x[3], ".")));
    const out = [verdict(d, el("div", { className: "hero" }, outcome(d)), no && el("p", { className: "shape" }, d.lean.kind && el("span", { className: "chip" }, `${d.lean.kind} lean`), el("span", { className: "chip" }, "Not a signal")), pull(d.scores.buy, d.scores.sell, st.params.find((x) => x.name === "gate.min_score").value), muted("These scores count agreeing conditions. They are NOT a probability of winning. ", link("Learn the words", "#/learn/score", "")), muted(`Decided when the candle closed at ${when(d.time)}. Data: ${a.label}, ${a.source}.`),
      no ? [before(d), el("details", {}, el("summary", {}, `Why the rules say NO TRADE (${d.fails.length})`), el("ul", { className: "fails" }, d.fails.map(([t, x]) => el("li", {}, el("b", {}, `${t}. `), x))))] : [
        el("div", { className: "levels" }, ["Setup", SETUPS[d.setup], "Entry zone", `${price(Math.min(p.entry, p.entry_far))} to ${price(Math.max(p.entry, p.entry_far))}`, "Stop loss", price(p.stop), "Target 1", `${price(p.t1)} (${p.rr.toFixed(1)}R)`, "Target 2", `${price(p.t2)} (${p.rr2.toFixed(1)}R)`, "Reward to risk", `${p.rr.toFixed(2)} to 1, or ${p.rr_net.toFixed(2)} after costs`].map((x) => el("span", {}, x))),
        el("h3", {}, "This idea is wrong if"), el("p", {}, `A candle closes ${d.side === 1 ? "below" : "above"} ${price(p.stop)}, or structure turns ${d.side === 1 ? "down" : "up"}, before entry. The entry stays valid for 3 candles.`),])];
    out.push(pattern());
    out.push(box(`Why it scores ${d.score.toFixed(0)} of 100 to ${w}`, good.length > 0 && [el("h3", {}, `Reasons for a ${w}`), facts(good)], bad.length > 0 && [el("h3", {}, "Reasons against"), facts(bad)],
      el("details", {}, el("summary", {}, "All parts of the score"), el("ul", { className: "parts" }, d.parts.map(([n, v, m, x]) => el("li", {}, el("span", {}, n), el("span", {}, m ? `${v.toFixed(1)} of ${m.toFixed(0)}` : v.toFixed(0)), el("span", { className: "meter" }, el("i", { style: `width:${m ? (100 * v) / m : 0}%` })), el("small", {}, x)))))));
    if (d.setup) out.push(box("Similar setups in the past", !sim ? muted("Not available for made-up data.") : !sim.tested ? [muted("No backtest has been run for this chart yet."), link("Run the backtest", `#/backtest/${market}/${encodeURIComponent(symbol)}/${tf}`)] : !sim.trades ? muted(`No past trade of this type in the locked test data (score ${sim.band}).`) :
      [el("p", {}, `${sim.trades} trades with a score of ${sim.band}. ${sim.enough ? `Won ${sim.win_rate.toFixed(0)}% (likely range ${sim.win_low.toFixed(0)} to ${sim.win_high.toFixed(0)}%), average ${rText(sim.average_r)}, profit factor ${sim.profit_factor?.toFixed(2) ?? NA}.` : "Too few to judge."}`), muted("Locked test data only, costs included.")]));
    if (live.length) out.push(box("Signals still running", live.map((x) => el("p", {}, call(x.decision), ` from ${when(x.time)}. Entry ${price(x.plan.entry)}, stop ${price(x.plan.stop)}. `, x.events.length ? x.events.map((e) => e.event).join(", ") : "Waiting for entry"))));
    out.push(box("Market", chips(a.trends), market === "crypto" && st.crypto_note && note(st.crypto_note), market === "crypto" && el("p", {}, a.funding == null ? "Funding: not available from this source." : `Funding ${(a.funding * 100).toFixed(4)}% per period. ${a.funding > 0 ? "Longs pay shorts." : "Shorts pay longs."}`), market === "crypto" && el("p", {}, a.oi ? `Open interest is ${a.oi.text}.` : "Open interest: not available from this source."), market === "crypto" && muted("Liquidations: not available from this source."), !a.has_volume && muted("This index has no volume of its own, so volume is left out of the score."), muted(a.hours, ". ", a.label_why, ".")));
    return out;
  }
  /* What the shape is, and what would confirm or end it. */
  function pattern() {
    const p = s.a.pattern, learn = (id) => link("What does this mean?", `#/learn/${id}`, "");
    if (!p) return box("Chart pattern", el("p", {}, "No clear pattern right now. Price is not making one of the shapes this app knows."), learn("channel"));
    const way = p.side === 1 ? "Traders usually expect a move up from it." : p.side === -1 ? "Traders usually expect a move down from it." : "It can break either way.";
    return box("Chart pattern", el("p", { className: "shape" }, el("b", {}, p.name), " ", el("span", { className: "chip" }, p.state)), el("p", {}, way, " ",
      p.confirm != null ? (p.state === "confirmed" ? `A candle closed past ${price(p.confirm)}, which confirms it.` : `A candle closing ${p.side === 1 ? "above" : "below"} ${price(p.confirm)} would confirm it. Closing ${p.side === 1 ? "below" : "above"} ${price(p.cancel)} would end it.`)
        : p.state === "forming" ? `Its upper line is at ${price(p.above)} and its lower line at ${price(p.below)}.` : `A candle closed ${p.state === "broke up" ? `above the upper line at ${price(p.above)}` : `below the lower line at ${price(p.below)}`}.`),
      muted("The name can change with the next candle. It is not part of the score. The lesson shows how often such patterns were right in the past. ", learn(p.lesson)));
  }
  /* What followed the same lean on past prices. */
  function before(d) {
    const p = d.lean.past, side = d.lean.side === 1 ? "buy" : "sell";
    if (!d.lean.side) return el("p", {}, "Buy and sell score the same, so there is no lean.");
    if (d.lean.kind === "very slight") return el("p", {}, `Buy and sell score almost the same. This ${side} lean is too small to say anything.`);
    if (!p) return el("div", { className: "past" }, el("h3", {}, "What happened before"), el("p", {}, `Past ${side} leans have not been measured for ${market === "crypto" ? tf : "this market"} yet.`));
    const toss = p.right >= 47 && p.right <= 53;
    return el("div", { className: "past" }, el("h3", {}, "What happened before"), el("p", {}, `After a ${d.lean.kind} ${side} lean on ${tf}, price was ${d.lean.side === 1 ? "higher" : "lower"} ${p.after} candles later in `, el("b", {}, `${p.right}% of ${fmt(p.n)} cases`), toss ? ". That is about a coin toss." : "."),
      el("div", { className: "odds", role: "img", "aria-label": `Right in ${p.right} percent` }, el("i", { style: `width:${p.right}%` }), el("b", {})),
      el("p", {}, el("b", {}, p.helped ? "It helped in the past. " : "It gave no advantage in the past. "), `Price moved ${p.move > 0 ? "+" : p.move < 0 ? "−" : ""}${Math.abs(p.move).toFixed(2)}% that way on average, and costs take about ${p.cost.toFixed(2)}%.`),
      muted(`Measured on ${p.symbols.join(", ")} (${p.source}), ${when(p.from, { month: "short", year: "numeric" })} to ${when(p.to, { month: "short", year: "numeric" })}, with the default rules. `, link("Why not more signals?", "#/learn/more-signals", "")));
  }
  const verdict = (d, ...rest) => el("section", { className: `call ${d.decision === "BUY" ? "up" : d.decision === "SELL" ? "down" : d.lean.side === 1 ? "up" : d.lean.side === -1 ? "down" : ""}` }, ...rest);
  function explain() {
    const place2 = el("div", {}, busy("Writing the explanation…"));
    load(`/api/insight?${q}`).then((x) => {
      const t = x.text;
      fill(place2, box("In simple English", muted(`Data time: ${when(x.data_time)}. Data: ${x.label}. ${x.author}.`), x.note && note(x.note), [["Trend", t.trend], ["Key levels", t.key_levels], ["Bullish case", t.bullish_case], ["Bearish case", t.bearish_case]].map(([h, v]) => [el("h3", {}, h), el("p", {}, v)]), el("h3", {}, "Main risks"), el("ul", {}, t.risks.map((r) => el("li", {}, r)))), box(null, muted("It only repeats what the rules calculated. It knows no news and makes no predictions.")));
    }).catch((e) => fill(place2, problem(e, panel)));
    return [place2];
  }
  /* data */
  async function read() {
    const a = await load(`/api/chart?${q}`); if (gone) return;
    s.a = a; s.data = a.forming ? [...a.candles, a.forming.slice(0, 7)] : a.candles; s.open = !!a.forming; s.skew = a.now - Date.now() / 1000; s.time = a.decision.time;
    fill(state, badge(a.label, a.label_why)); ticker(a.price, a.label, a.asked); build(); closes(); told(a.decision); fill(shape, "Pattern: ", el("b", {}, a.pattern?.name || "none clear"), a.pattern ? `, ${a.pattern.state}` : ""); panel();
  }
  let ticking = false, wait = 1;
  async function tick() {
    if (ticking || document.hidden || !s.a) return; ticking = true;
    try {
      const t = await load(`/api/tail?${q}`); if (gone) return;
      fill(state, badge(t.label, t.label_why));
      wait = t.wait; s.skew = t.now - Date.now() / 1000; s.open = !!t.forming;
      if (t.last_close !== s.time) { await read(); return; }
      if (t.forming) { const c = t.forming; s.data.at(-1)[0] === c[0] ? (s.data[s.data.length - 1] = c) : s.data.push(c); s.a.price = c[4]; candles.update(bar(c)); volume?.update(vol(c)); ticker(c[4], t.label, t.asked); if (!pointing) hover({}); }
    } catch (e) { fill(state, badge("STALE", e.message)); } finally { ticking = false; }
  }
  async function first(tries = 0) {
    try { if (!demo) { const got = await load(`/api/drawings?market=${market}&symbol=${encodeURIComponent(symbol)}`), mine = keep.get(drawn, []); s.draw = got ?? mine; if (!got && mine.length) store().catch(() => {}); } await read(); } catch (e) {
    if (e.code === "waiting" && tries < 12) { fill(state, badge("CONNECTING")); fill(body, box("Getting prices through this device", busy(e.message))); await new Promise((r) => setTimeout(r, 2500)); return gone ? null : first(tries + 1); }
    fill(state, badge("NO DATA"));
    const fix = e.code === "blocked" ? button("Use Binance spot prices instead", async () => { await change({ crypto_source: "binance-spot" }); show(place, [market, symbol, tf]); }) : e.code === "no_key" || e.code === "refused" ? link("Set up this market", "#/settings") : button("Try again", () => show(place, [market, symbol, tf]));
    fill(body, box("No prices", note(e.message), el("div", { className: "actions" }, fix, link("See it with made-up prices", `#/chart/${market}/${encodeURIComponent(symbol)}/${tf}/demo`))));
  }
  }
  first();
  const again = async () => { await tick(); if (!gone) timer = setTimeout(again, 1000 * wait); };
  timer = setTimeout(again, 1000);
  const clockTimer = setInterval(closes, 1000);
  const wake = () => { if (!document.hidden) tick(); };
  document.addEventListener("visibilitychange", wake);
  return () => { gone = true; clearTimeout(timer); clearInterval(clockTimer); if (wide && !location.hash.startsWith("#/chart")) full(false); document.removeEventListener("visibilitychange", wake); chart?.remove(); };
}
