import { $, el, load, send, syncRecord, keep, toast, status, logo, APP_NAME } from "/static/core.js";
import * as chart from "/static/chart.js";
import * as pages from "/static/pages.js";
import * as learn from "/static/learn.js";
import * as tester from "/static/tester.js";
import * as brandt from "/static/brandt.js";

const ICONS = { brandt: "M4 18 9 9l4 6 4-9M4 5h11M13 21h7M17 3l3 3-3 3", home: "M4 11 12 4l8 7v9h-5v-6H9v6H4z", chart: "M6 4v16M6 8h0M12 7v13M18 3v14M4 8h4v7H4zM10 10h4v6h-4zM16 6h4v7h-4z", scan: "M4 6h16M4 12h10M4 18h6M17 14a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM19.5 19.5 22 22", test: "M4 20V4M4 20h16M7 15l4-5 3 3 5-7", learn: "M4 5.5c3-1.200 5.500-1 8 .8 2.500-1.800 5-2 8-.8V18c-3-1.200-5.500-1-8 .8-2.500-1.800-5-2-8-.8zM12 6.300v12.500", settings: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4" };
const PAGES = [["", "Home", "home", pages.home], ["chart", "Chart", "chart", chart.show], ["brandt", "Brandt", "brandt", brandt.show], ["scanner", "Scanner", "scan", pages.scanner], ["backtest", "Backtest", "test", pages.backtest],
  ["learn", "Learn", "learn", learn.show], ["settings", "Settings", "settings", pages.settings], ["signals", "", "", pages.signals], ["tester", "", "", tester.show]];

function icon(d) {
  const ns = "http://www.w3.org/2000/svg", s = document.createElementNS(ns, "svg"), p = document.createElementNS(ns, "path");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("aria-hidden", "true"); p.setAttribute("d", d); s.append(p); return s;
}
$("nav").append(el("div", { className: "brand", title: APP_NAME }, logo()), ...PAGES.filter((p) => p[1]).map(([path, name, pic]) => el("a", { href: `#/${path}`, "data-page": path }, icon(ICONS[pic]), el("span", {}, name))));

let leave = null, turn = 0;
async function go() {
  const mine = ++turn, [name = "", ...rest] = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  const page = PAGES.find((p) => p[0] === name) || PAGES[0];
  if (leave) leave();
  leave = null;
  for (const a of $("nav").querySelectorAll("a")) a.dataset.page === ({ tester: "backtest", signals: "scanner" }[page[0]] ?? page[0]) ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  document.title = `${page[1] || { tester: "My strategy", signals: "Signal record" }[page[0]]} · ${APP_NAME}`;
  const place = el("div", { className: "page " + (name || "home") });
  $("main").replaceChildren(place);
  let done = null;
  try { done = await page[3](place, rest); } catch (e) { place.replaceChildren(el("section", {}, el("h2", {}, "This screen did not load"), el("p", { className: "note" }, e.message), el("p", {}, el("a", { className: "button", href: location.hash || "#/", onclick: () => setTimeout(go) }, "Try again")))); }
  if (mine === turn) leave = done; else if (done) done();
}
addEventListener("hashchange", go);
document.documentElement.dataset.theme = keep.get("look", "dark");
document.documentElement.dataset.colours = keep.get("colours", "blue");
addEventListener("restyle", go);
Promise.race([document.fonts.load('600 16px "Anek Latin"'), new Promise((r) => setTimeout(r, 800))]).finally(go);

/* Alerts: a message in the app, plus a browser notification when you allowed them. */
let seen = null;
async function notices() {
  try {
    const n = await load(`/api/notices?after=${seen ?? -1}`);
    seen = n.last;
    for (const x of n.new) {
      toast(`${x.title}. ${x.text}`, false, x.link || null);
      if (globalThis.Notification?.permission === "granted") (await navigator.serviceWorker?.getRegistration())?.showNotification(x.title, { body: x.text, icon: "/static/ct-192.png", data: x.link, tag: `n${x.id}` });
    }
  } catch { /* the screen itself shows when the app is not answering */ }
}
setInterval(notices, 8000); notices();
const copy = () => { if (!document.hidden) syncRecord().catch(() => {}); };
setInterval(copy, 60000); copy();

/* When Binance pauses the server's shared address, this page reads the public prices itself and hands them to the server. Reading only, and only these two addresses. */
const PRICES = ["https://fapi.binance.com/", "https://data-api.binance.vision/", "https://api.bybit.com/"], rest = (ms) => new Promise((r) => setTimeout(r, ms));
async function fetchPrices(job) {
  if (!PRICES.some((x) => job.url.startsWith(x))) return;
  let state = 0, text = "";
  try { const r = await fetch(job.url, { credentials: "omit", cache: "no-store" }); state = r.status; text = await r.text(); } catch { /* the browser may not read it: the server is told with 0 */ }
  await send("/api/relay", { id: job.id, status: state, text });
}
(async () => {
  for (;;) {
    try { if (!(await status()).help) { await rest(3000); if (!(await status(true)).help) { await rest(20000); continue; } } await Promise.all((await load("/api/relay")).map((j) => fetchPrices(j).catch(() => {}))); } catch { await rest(4000); }
  }
})();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
status().catch(() => {});
