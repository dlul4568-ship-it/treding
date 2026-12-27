/* Small helpers shared by every screen. */
export const APP_NAME = "Trading Analyst";
export const $ = (id) => document.getElementById(id);

/* Text is always set as text, never as HTML, because some of it comes from outside. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) { if (v == null || v === false) continue; k in node && k !== "list" && k !== "form" ? (node[k] = v) : node.setAttribute(k, v === true ? "" : v); }
  node.append(...children.flat(3).filter((c) => c != null && c !== false));
  return node;
}
/* Replace what a box holds. Parts that do not apply (false, null) are left out instead of being written as words. */
export const fill = (node, ...children) => node.replaceChildren(...children.flat(3).filter((c) => c != null && c !== false));
export async function load(url) {
  let r;
  try { r = await fetch(url); } catch { throw new Error("The app is not answering. Check that it is still running in your terminal."); }
  return answer(r);
}
/* The only place that sends anything, and only to this app on your own computer. */
export async function send(path, body = {}) {
  if (!path.startsWith("/api/")) throw new Error("Not allowed");
  return answer(await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-App": "1" }, body: JSON.stringify(body) }));
}
async function answer(r) {
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && data.code === "sign_in") location.reload();      // the session ended: show the sign-in page
  if (!r.ok) throw Object.assign(new Error(data.message || (typeof data.detail === "string" ? data.detail : "Something went wrong in the app.")), { code: data.code });
  return data;
}

export const NA = "Not available";
export const fmt = (v, options) => (v == null ? NA : new Intl.NumberFormat("en-IN", options).format(v));
export const priceDigits = (v) => (v == null || Math.abs(v) >= 1 ? 2 : Math.min(10, 3 - Math.floor(Math.log10(Math.abs(v) || 1))));
export const price = (v) => fmt(v, { minimumFractionDigits: Math.min(2, priceDigits(v)), maximumFractionDigits: priceDigits(v) });
export const usdt = (v, digits = 2) => (v == null ? NA : fmt(v, { minimumFractionDigits: 2, maximumFractionDigits: Math.max(2, digits) }) + " USDT");
export const pct = (v) => (v == null ? "" : fmt(Math.abs(v), { maximumFractionDigits: 2 }) + "%");
export const rText = (v) => (v == null ? NA : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(2)}R`);
export const when = (s, o = { dateStyle: "medium", timeStyle: "short" }) => (s ? new Date(s * 1000).toLocaleString(undefined, o) : NA);

/* Direction is a word, an arrow and a colour together. */
export function result(value, show) {
  if (value == null) return { text: NA, cls: "" };
  const shown = show(Math.abs(value));
  if (!/[1-9]/.test(shown)) return { text: "No change", cls: "" };
  return value > 0 ? { text: `▲ Profit ${shown}`, cls: "up" } : { text: `▼ Loss ${shown}`, cls: "down" };
}
export const mark = (value, show) => { const r = result(value, show); return el("span", { className: `mark ${r.cls}` }, r.text); };
export const move = (v) => (v == null ? el("span", { className: "muted" }, "no 24h change") : el("span", { className: `mark ${v > 0 ? "up" : v < 0 ? "down" : ""}` }, `${v > 0 ? "▲ up" : v < 0 ? "▼ down" : "unchanged"} ${pct(v)}`));
export const TREND = { 1: ["▲ up", "up"], 0: ["■ sideways", ""], "-1": ["▼ down", "down"] };
export const trend = (t) => { const [text, cls] = TREND[t] || ["? unknown", ""]; return el("span", { className: `mark ${cls}` }, text); };
export const SETUPS = { sweep: "Sweep reversal", retest: "Break and retest", pullback: "Trend pullback" };
export const MARKETS = { crypto: "Crypto" };
export const call = (d) => (d === "BUY" ? el("span", { className: "mark up" }, "▲ BUY") : d === "SELL" ? el("span", { className: "mark down" }, "▼ SELL") : el("span", { className: "mark quiet" }, "■ NO TRADE"));
/* The side with the higher score. It is shown when the strict rules give no signal. */
export const lean = (x) => (!x?.side ? el("span", { className: "mark quiet" }, "■ No lean") : el("span", { className: `mark ${x.side === 1 ? "up" : "down"}` }, x.side === 1 ? "▲ Leans BUY" : "▼ Leans SELL"));
export const outcome = (d) => (d.decision === "NO TRADE" ? lean(d.lean) : call(d.decision));
export const badge = (label, why) => el("span", { className: "label" + (label === "LIVE" ? "" : " warn"), title: why || "" }, label);

export const tile = (name, value, more) => el("div", { className: "tile" }, el("span", { className: "muted" }, name), el("strong", {}, value), more && el("span", { className: "muted" }, more));
export const note = (...text) => el("p", { className: "note" }, ...text);
export const muted = (...text) => el("p", { className: "muted" }, ...text);
export const box = (title, ...rest) => el("section", {}, title && el("h2", {}, title), ...rest);
export const button = (text, act, props = {}) => { const b = el("button", { type: "button", ...props }, text); b.onclick = () => guard(b, act); return b; };
export const link = (text, href, cls = "button") => el("a", { href, className: cls }, text);
export async function guard(b, act) {
  b.disabled = true;
  try { await act(b); } catch (e) { toast(e.message, true); } finally { b.disabled = false; }
}
export function field(label, input, hint) { return el("label", { className: "field" }, el("span", {}, label), input, hint && el("small", {}, hint)); }
export const select = (options, value, act) => { const s = el("select", {}, options.map(([v, t]) => el("option", { value: v, selected: v === value }, t))); if (act) s.onchange = () => act(s.value); return s; };
export function table(heads, rows, caption) {
  return el("div", { className: "scroll" }, el("table", {}, caption && el("caption", {}, caption), el("thead", {}, el("tr", {}, heads.map((h) => el("th", { scope: "col" }, h)))),
    el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c, i) => el(i ? "td" : "th", i ? {} : { scope: "row" }, c)))))));
}
export function toast(text, bad = false, href) {
  const t = el("div", { className: "toast" + (bad ? " bad" : ""), role: bad ? "alert" : "status" }, href ? link(text, href, "") : text);
  $("toasts").append(t);
  while ($("toasts").children.length > 3) $("toasts").firstChild.remove();
  setTimeout(() => t.remove(), bad ? 9000 : 6000);
}
export const busy = (text) => el("p", { className: "muted loading" }, text);
export const problem = (e, retry) => el("section", {}, el("h2", {}, "This did not load"), note(e.message), retry && el("p", {}, button("Try again", retry)));
const NS = "http://www.w3.org/2000/svg";
export function svg(tag, props = {}, ...children) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(props)) node.setAttribute(k, v);
  node.append(...children); return node;
}
export const logo = () => svg("svg", { viewBox: "0 0 48 48", role: "img", "aria-label": "CT" }, svg("rect", { width: 48, height: 48, rx: 13, fill: "#15233f" }), svg("text", { x: 24.4, y: 33.4, "text-anchor": "middle", "font-size": 27, "font-weight": 800, "font-family": '"Anek Latin", system-ui, sans-serif', "letter-spacing": -0.6 }, svg("tspan", { fill: "#eef2fa" }, "C"), svg("tspan", { fill: "#4fd0bf" }, "T")));
let count = 0;
/* The recent path of a price. Decoration beside the number, so it is hidden from screen readers. */
export function spark(values, cls = "") {
  const id = `s${++count}`, lo = Math.min(...values), hi = Math.max(...values), pts = values.map((v, i) => `${((i / (values.length - 1)) * 100).toFixed(2)},${(30 - ((v - lo) / (hi - lo || 1)) * 25).toFixed(2)}`).join(" ");
  return svg("svg", { viewBox: "0 0 100 36", class: `spark ${cls}`, preserveAspectRatio: "none", "aria-hidden": "true" }, svg("defs", {}, svg("linearGradient", { id, x1: 0, y1: 0, x2: 0, y2: 1 }, svg("stop", { offset: 0, "stop-color": "currentColor", "stop-opacity": 0.32 }), svg("stop", { offset: 1, "stop-color": "currentColor", "stop-opacity": 0 }))),
    svg("polygon", { points: `0,36 ${pts} 100,36`, fill: `url(#${id})` }), svg("polyline", { points: pts }));
}
export const chips = (trends) => el("div", { className: "chips" }, trends.map(([t, v]) => el("span", { className: "chip" }, `${t} `, trend(v))));
/* Buy score against sell score. The two marks show the score a signal needs. */
export function pull(buy, sell, need, small) {
  const at = (v) => `${Math.max(0, Math.min(100, v)) / 2}%`;
  return el("div", { className: "pull" + (small ? " small" : ""), role: "img", "aria-label": `Sell score ${sell.toFixed(0)}, buy score ${buy.toFixed(0)}, ${need} needed` }, el("div", { className: "ends" }, el("span", {}, "▼ Sell ", el("b", {}, sell.toFixed(0))), !small && el("span", { className: "muted" }, `${need} needed`), el("span", {}, el("b", {}, buy.toFixed(0)), " Buy ▲")),
    el("div", { className: "track" }, el("i", { className: "sell", style: `width:${at(sell)}` }), el("i", { className: "buy", style: `width:${at(buy)}` }), el("b", { className: "mid", style: "left:50%" }), el("b", { style: `left:calc(50% - ${at(need)})` }), el("b", { style: `left:calc(50% + ${at(need)})` })));
}
export const keep = {
  get(name, other) { try { return JSON.parse(localStorage.getItem(name)) ?? other; } catch { return other; } },
  set(name, value) { try { localStorage.setItem(name, JSON.stringify(value)); } catch { /* private window */ } },
};
export const DEFAULT_TF = "15m";
let kept = null, restoring = null;
/* Free hosting forgets its settings at every restart. This device keeps a copy of what you set here and puts it back. */
async function putBack(data) {
  const mine = keep.get("settings", null);
  if (!data.forgot || !mine) return data;
  try { await (restoring ||= send("/api/settings", mine)); return await load("/api/status"); } catch { return data; } finally { restoring = null; }
}
export async function status(fresh = false) { if (!kept || fresh || Date.now() - kept.at > 60000) kept = { at: Date.now(), data: await putBack(await load("/api/status")) }; return kept.data; }
export async function change(settings) { await send("/api/settings", settings); keep.set("settings", { ...keep.get("settings", {}), ...settings }); return status(true); }
/* The signal record. Each device keeps a copy and hands back what the server has forgotten. A row is never changed, only added. */
export async function syncRecord() {
  const here = await load("/api/record"), mine = keep.get("record", { signals: [], events: [], gaps: [] }), id = (e) => `${e.name}|${e.event}`, pause = (g) => `${Math.round(g.begin)}|${Math.round(g.finish)}`;
  const missing = (list, other, key) => { const have = new Set(other.map(key)); return list.filter((x) => !have.has(key(x))); };
  const back = { signals: missing(mine.signals, here.signals, (s) => s.name), events: missing(mine.events, here.events, id), gaps: missing(mine.gaps, here.gaps, pause) };
  let all = here;
  if (back.signals.length || back.events.length || back.gaps.length) { await send("/api/record", back); all = await load("/api/record"); }
  const signals = [...all.signals, ...missing(mine.signals, all.signals, (s) => s.name)].sort((a, b) => a.at - b.at).slice(-900), names = new Set(signals.map((s) => s.name));
  keep.set("record", { signals, events: [...all.events, ...missing(mine.events, all.events, id)].filter((e) => names.has(e.name)), gaps: [...all.gaps, ...missing(mine.gaps, all.gaps, pause)].sort((a, b) => a.begin - b.begin).slice(-100) });
  return all;
}
export const color = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

const open = new Set();
/* A list row that opens to show its details. */
export function row(id, cells, details) {
  const more = el("dl", { hidden: !open.has(id) }, details.filter(Boolean).map(([k, v]) => el("div", {}, el("dt", {}, k), el("dd", {}, v))));
  const b = el("button", { type: "button", className: "row", "aria-expanded": String(open.has(id)) }, cells);
  b.onclick = () => { more.hidden = !more.hidden; more.hidden ? open.delete(id) : open.add(id); b.setAttribute("aria-expanded", String(!more.hidden)); };
  return el("li", {}, b, more);
}
export const cell = (top, bottom, num) => el("span", { className: num ? "num" : "" }, top, " ", el("small", {}, bottom || "\u00a0"));
