import { $, logo, send, keep, svg } from "/static/core.js";

document.documentElement.dataset.theme = keep.get("look", "dark");
document.documentElement.dataset.colours = keep.get("colours", "blue");
$("logo").append(logo());
$("form").onsubmit = async (e) => {
  e.preventDefault();
  const b = $("form").querySelector("button.main"), p = $("problem");
  b.disabled = true; p.hidden = true;
  try { await send("/api/login", { user: $("user").value, password: $("password").value }); location.reload(); } catch (x) { p.textContent = x.message; p.hidden = false; $("password").select(); } finally { b.disabled = false; }
};
$("peek").onclick = () => { const i = $("password"), on = i.type === "password"; i.type = on ? "text" : "password"; $("peek").textContent = on ? "Hide" : "Show"; $("peek").setAttribute("aria-pressed", String(on)); i.focus(); };

/* Decoration only: a made-up path of candles without any numbers. */
const W = 1200, H = 760, n = 46, step = W / n, parts = [];
let v = 560, seed = 11; const roll = () => ((seed = (seed * 16807) % 2147483647) / 2147483647), mid = [];
for (let i = 0; i < 9; i++) parts.push(svg("path", { d: `M0 ${60 + i * 84}H${W}`, class: "rule" }));
for (let i = 0; i < n; i++) {
  const open = v, close = Math.max(90, Math.min(670, open + (roll() - 0.57) * 74)), top = Math.min(open, close) - roll() * 26, low = Math.max(open, close) + roll() * 26, x = step * (i + 0.5), up = close <= open; v = close;
  mid.push([x, mid.length ? mid.at(-1)[1] * 0.8 + ((open + close) / 2) * 0.2 : open]);
  parts.push(svg("g", { class: `stick ${up ? "up" : "down"}`, style: `animation-delay:${(i * 0.028).toFixed(2)}s` }, svg("path", { d: `M${x} ${top}V${low}` }), svg("rect", { x: x - 7, y: Math.min(open, close), width: 14, height: Math.max(3, Math.abs(open - close)), rx: 2 })));
}
parts.push(svg("polyline", { class: "average", pathLength: 1, points: mid.map((p) => p.map((q) => q.toFixed(1)).join(",")).join(" ") }));
$("scene").append(svg("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "xMaxYMid slice" }, ...parts));
