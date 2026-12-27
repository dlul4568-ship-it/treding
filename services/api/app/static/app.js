import { $, el, load, keep, toast, status, logo, APP_NAME } from "/static/core.js";
import * as chart from "/static/chart.js";
import * as pages from "/static/pages.js";
import * as portfolio from "/static/portfolio.js";

const ICONS = { home: "M4 11 12 4l8 7v9h-5v-6H9v6H4z", chart: "M6 4v16M6 8h0M12 7v13M18 3v14M4 8h4v7H4zM10 10h4v6h-4zM16 6h4v7h-4z", scan: "M4 6h16M4 12h10M4 18h6M17 14a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM19.5 19.5 22 22", test: "M4 20V4M4 20h16M7 15l4-5 3 3 5-7", paper: "M6 3h9l4 4v14H6zM9 11h7M9 15h7M9 7h3", coins: "M12 4c4 0 7 1.300 7 3s-3 3-7 3-7-1.300-7-3 3-3 7-3zM5 7v10c0 1.700 3 3 7 3s7-1.300 7-3V7M5 12c0 1.700 3 3 7 3s7-1.300 7-3", settings: "M4 7h10M18 7h2M4 17h2M10 17h10M16 5v4M8 15v4" };
const PAGES = [["", "Home", "home", pages.home], ["chart", "Chart", "chart", chart.show], ["scanner", "Scanner", "scan", pages.scanner], ["backtest", "Backtest", "test", pages.backtest],
  ["paper", "Paper", "paper", pages.paper], ["portfolio", "CoinSwitch", "coins", portfolio.show], ["settings", "Settings", "settings", pages.settings], ["signals", "", "", pages.signals]];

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
  for (const a of $("nav").querySelectorAll("a")) a.dataset.page === page[0] ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  document.title = `${page[1] || "Signal log"} · ${APP_NAME}`;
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
      if (globalThis.Notification?.permission === "granted") (await navigator.serviceWorker?.getRegistration())?.showNotification(x.title, { body: x.text, icon: "/static/icon-192.png", data: x.link, tag: `n${x.id}` });
    }
  } catch { /* the screen itself shows when the app is not answering */ }
}
setInterval(notices, 8000); notices();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
status().catch(() => {});
