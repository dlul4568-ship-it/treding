/* My strategy: build your own rules, test them on past prices, then check them once on a locked part. */
import { $, el, fill, load, send, keep, status, fmt, rText, when, note, muted, box, button, field, select, table, tile, toast, busy, mark, color, NA } from "/static/core.js";
import { testTabs, download } from "/static/pages.js";
import * as LWC from "/static/vendor/lightweight-charts.mjs";

const IDEAS = [["Trend pullback", "In a rising market, buy the dip into support.", { rules: { higher: true, zone: true, candle: true }, stop: 2, target: 2, trail: false, limit: 50, recent: 3 }],
  ["Breakout", "Follow price out of its range, with a trailing stop.", { rules: { higher: true, breakout: 55, volume: 1.5 }, stop: 3, target: 0, trail: true, limit: 200, recent: 3 }],
  ["RSI dip", "In a rising market, buy when RSI recovers.", { rules: { higher: true, rsi_turn: 35 }, stop: 2, target: 2, trail: false, limit: 50, recent: 3 }],
  ["Sweep and turn", "Lows are swept and price closes back up.", { rules: { sweep: true, candle: true }, stop: 2, target: 2, trail: false, limit: 50, recent: 3 }]];
const short = (x) => x.replace("USDT", ""), pct1 = (v) => (v == null ? NA : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(0)}%`);
const print = (p) => JSON.stringify([Object.entries(p.rules).sort(), p.side, p.stop, p.target, p.trail, p.limit, p.recent]);

export async function show(place) {
  const [st, parts] = await Promise.all([status(), load("/api/tester")]), names = Object.fromEntries(parts.rules.map((r) => [r.key, r]));
  const memory = keep.get("tester", {}), coins = [...new Set(st.choices.watch.map(([, x]) => x))];
  const p = { rules: { ...IDEAS[0][2].rules }, side: "both", ...parts.exits, trail: false, ...memory.plan };
  for (const k of Object.keys(p.rules)) if (!names[k]) delete p.rules[k];
  let tf = Object.keys(parts.days).includes(memory.tf) ? memory.tf : "1h", chosen = (memory.coins || coins).filter((x) => coins.includes(x)); if (!chosen.length) chosen = coins.slice(0, 3);
  let gone = false, chart = null, result = null, open = false;
  const save = () => keep.set("tester", { plan: p, tf, coins: chosen });
  const build = el("div", {}), out = el("div", {}), say = el("p", { className: "saying" });
  const pill = (text, on, act) => { const b = el("button", { type: "button", "aria-pressed": String(on) }, text); b.onclick = act; return b; };
  const number = (value, min, max, act, label) => { const i = el("input", { type: "number", step: "any", min, max, value, "aria-label": label }); i.oninput = () => { if (i.value !== "") { act(+i.value); save(); tell(); } }; return i; };

  /* The whole plan in one sentence, so you can see that it says what you mean. */
  function tell() {
    const buy = p.side !== "sell", what = Object.entries(p.rules).map(([k, v]) => { const n = names[k].name.replace(/ \(for selling[^)]*\)/, "").replace(/\bthis way\b/g, buy ? "up" : "down").replace("beyond", buy ? "above" : "below"), t = n[0].toLowerCase() + n.slice(1); return names[k].value == null ? t : t.includes("this many") ? t.replace("this many", v) : t.replace(/\bthis\b/, v); });
    fill(say, el("b", {}, p.side === "both" ? "Buy when " : buy ? "Buy when " : "Sell when "), what.length ? what.join(", and ") : "… choose at least one rule", ". ", el("b", {}, "Leave "), `at a stop ${p.stop} candle sizes away`, p.trail ? " that follows the price" : "", p.target ? `, at a target of ${p.target}× the risk` : "", `, or after ${p.limit} candles.`, p.side === "both" ? " Selling uses the same rules upside down." : "");
  }
  function draw() {
    const left = parts.rules.filter((r) => !(r.key in p.rules)), group = (kind, label) => el("optgroup", { label }, left.filter((r) => r.kind === kind).map((r) => el("option", { value: r.key }, r.name)));
    const add = el("select", { "aria-label": "Add a rule" }, el("option", { value: "" }, "+ Add a rule"), group("now", "True on this candle"), group("event", "Just happened"));
    add.onchange = () => { if (add.value) { p.rules[add.value] = names[add.value].value ?? true; save(); draw(); } };
    const mine = keep.get("strategies", []), use = (plan) => () => { Object.assign(p, structuredClone(plan)); save(); draw(); };
    const text = el("textarea", { rows: 2, placeholder: "Such as: buy when RSI comes back above 30 in an up trend, stop 2 candle sizes, target twice the risk", "aria-label": "Your idea in words" });
    fill(build,
      box("1. Start with an idea", el("div", { className: "ideas" }, IDEAS.map(([n, hint, plan]) => el("button", { type: "button", className: "option", onclick: use(plan) }, el("span", {}, el("b", {}, n), el("small", {}, hint)))), mine.map((m, i) => el("span", { className: "option own" }, el("button", { type: "button", onclick: use(m.plan) }, el("b", {}, m.name), el("small", {}, "Saved by you")), button("✕", () => { keep.set("strategies", mine.filter((_, k) => k !== i)); draw(); }, { "aria-label": `Delete ${m.name}` })))),
        st.keys.ANTHROPIC_API_KEY && el("details", {}, el("summary", {}, "Or describe it in your own words"), text, el("div", { className: "actions" }, button("Turn into rules", async () => { const r = await send("/api/tester/words", { text: text.value }); Object.assign(p, r.plan); save(); draw(); toast(r.left_out ? `Filled in. Not possible here: ${r.left_out}` : "Filled in. Check the rules below before you test."); }, { className: "main" })), muted("Claude chooses from the rules below. It gets only your words, never prices or results. Paid by use from your own Claude account."))),
      box("2. When to enter", el("div", { className: "pills" }, [["both", "Buy and sell"], ["buy", "Only buy"], ["sell", "Only sell"]].map(([v, t]) => pill(t, p.side === v, () => { p.side = v; save(); draw(); }))),
        el("ul", { className: "rules-list" }, Object.keys(p.rules).map((k) => el("li", {}, el("span", {}, names[k].name), names[k].value != null && number(p.rules[k], names[k].min, names[k].max, (v) => (p.rules[k] = v), names[k].name), button("✕", () => { delete p.rules[k]; save(); draw(); }, { "aria-label": `Remove: ${names[k].name}` })))), left.length > 0 && add, muted("All rules must be true together. More rules mean fewer trades.")),
      box("3. When to leave", el("div", { className: "fields" }, field("Stop loss", number(p.stop, 0.3, 15, (v) => (p.stop = v), "Stop loss"), "In average candle sizes (ATR)"), field("Target", number(p.target, 0, 20, (v) => (p.target = v), "Target"), "Times the risk. 0 = no target"), field("Time limit", number(p.limit, 1, 1000, (v) => (p.limit = Math.round(v)), "Time limit"), "In candles"), field("Signs may be this old", number(p.recent, 1, 30, (v) => (p.recent = Math.round(v)), "Age of signs"), "In candles")),
        el("label", { className: "flick" }, el("span", {}, el("b", {}, "Trailing stop"), el("small", {}, "The stop follows the price and never moves back")), (() => { const i = el("input", { type: "checkbox", role: "switch", checked: p.trail }); i.onchange = () => { p.trail = i.checked; save(); tell(); }; return i; })())),
      box("4. Where to test", el("div", { className: "pills" }, coins.map((x) => pill(short(x), chosen.includes(x), (e) => { chosen = chosen.includes(x) ? chosen.filter((y) => y !== x) : [...chosen, x]; if (!chosen.length) chosen = [x]; save(); draw(); }))), el("div", { className: "pills", style: "margin-top:10px" }, Object.entries(parts.days).map(([t, d]) => pill(`${t} · ${d >= 365 ? `${Math.round(d / 365)} year${d >= 730 ? "s" : ""}` : `${d} days`}`, t === tf, () => { tf = t; save(); draw(); }))), say,
        el("div", { className: "actions" }, button("Test it on past prices", run, { className: "main" }), button("Save this strategy", () => { const name = prompt("Name of this strategy"); if (!name?.trim()) return; keep.set("strategies", [...keep.get("strategies", []).filter((m) => m.name !== name.trim()), { name: name.trim().slice(0, 40), plan: structuredClone(p) }].slice(-12)); draw(); toast("Saved on this device."); }))));
    tell();
  }
  /* Every different idea that you check on the locked part makes a lucky hit more likely, so the check gets stricter. */
  const opened = () => keep.get("opened", {})[tf] || [];
  async function run() {
    if (!Object.keys(p.rules).length) throw new Error("Choose at least one rule first.");
    const seen = opened(), mine = print(p), tries = seen.length + (seen.includes(mine) ? 0 : 1);
    const { id } = await send("/api/tester", { plan: p, symbols: chosen, tf, tries }); result = null; open = seen.includes(mine);
    out.scrollIntoView({ block: "start", behavior: "smooth" });
    for (;;) {
      const j = await load(`/api/tester?id=${encodeURIComponent(id)}`); if (gone) return;
      if (j.state === "done") { result = j.result; return paint(); }
      if (j.state === "failed") return fill(out, box("The test stopped", note(j.text)));
      fill(out, box("Testing…", busy(j.text), muted("The first test of a coin can take a few minutes on free hosting. After that, changing a rule is quick. Keep this page open."))); await new Promise((r) => setTimeout(r, 1200));
    }
  }
  const rupees = (r) => (r == null ? "" : `${r >= 0 ? "wins" : "loses"} ₹${Math.abs(100 * r).toFixed(0)} for each ₹100 risked`);
  function verdict(r) {
    const b = r.parts.build, t = r.parts.test;
    if (b.trades < r.min_show) return ["■ Too few trades to judge", `Only ${b.trades}. Remove a rule, add coins, or choose a shorter timeframe.`, ""];
    if (open && r.edge) return ["▲ It passed every check on past prices", "This is evidence, not proof. Before real money, follow it for at least 100 new trades without money.", "up"];
    if (open) return [t.average_r > 0 && b.average_r > 0 ? "■ Not proven" : "▼ It did not hold up", t.average_r > 0 && b.average_r > 0 ? "It made money in both parts, but not clearly enough to rule out luck." : "On prices it was not made from, the idea did not keep its result. Better to learn this here than with real money.", t.average_r > 0 && b.average_r > 0 ? "" : "down"];
    if (b.average_r <= 0) return ["▼ It lost money after costs", "Do not trade this. Change the idea, not only the numbers.", "down"];
    if (r.chance != null && b.average_r <= r.chance + 0.03) return ["■ No better than chance", "It made money, but entries drawn by chance with the same stop and target did as well. The entry rules add nothing.", ""];
    if (b.r_low <= 0) return ["■ It made money, but it can be luck", "The likely range still includes a loss. You can check it on the locked part.", ""];
    return ["▲ Worth checking", "It made money after costs and beat chance. Now check it on the locked part.", "up"];
  }
  function paint() {
    const r = result, b = r.parts.build, t = r.parts.test, [head, text, cls] = verdict(r), curve = el("div", { className: "curve" }), list = r.trades.filter((x) => open || x.part === "build");
    const column = (name, x) => el("div", { className: "half" }, el("h3", {}, name), el("div", { className: "tiles" }, tile("Trades", fmt(x.trades)), tile("Average trade", x.trades ? mark(x.average_r, rText) : NA, x.trades ? rupees(x.average_r) : ""), tile("Won", x.trades ? `${x.win_rate.toFixed(0)}%` : NA), tile("Profit factor", x.profit_factor == null ? NA : x.profit_factor.toFixed(2)), tile("Worst fall", x.trades ? `${x.drawdown.toFixed(0)}%` : NA, "at 1% risk a trade"), tile("Buy and hold", pct1(x.hold))));
    const top2 = Math.max(0.1, ...r.spans.filter((s) => open || !s.locked).map((s) => Math.abs(s.average_r || 0)));
    chart?.remove(); chart = null;
    fill(out, el("section", { className: `result ${cls}` }, el("p", { className: "verdict" }, head), el("p", {}, text), column(`The first ${open ? "80%" : "80% of the history"}`, b), r.chance != null && muted(`Entries drawn by chance with the same exits: ${rText(r.chance)} on average. Your rules must beat that.`),
      open ? [column("The locked 20%", t), el("ul", { className: "plain" }, r.checks.map(([n, ok, v]) => el("li", {}, `${ok ? "✓ Passed" : "✗ Not passed"}: ${n} (${v})`))), muted(`You have checked ${r.tries} ${r.tries === 1 ? "idea" : "different ideas"} on the locked part of ${r.tf}. Each one makes the check stricter, because with enough tries something always looks good.`)]
        : b.trades >= r.min_show && el("div", { className: "actions" }, button("Check on the locked 20%", () => { const all = keep.get("opened", {}), mine = print(r.plan); if (!(all[r.tf] || []).includes(mine)) { (all[r.tf] ||= []).push(mine); keep.set("opened", all); } open = true; paint(); }, { className: "main" }), muted("Do this only when you are done changing the rules. It counts."))),
      box("Six equal periods", el("div", { className: "spans" }, r.spans.map((s) => { const hide = s.locked && !open, v = s.average_r; return el("div", { className: "span" }, el("div", { className: "bar-box" }, hide ? el("span", { className: "muted" }, "🔒") : v != null && el("i", { className: v >= 0 ? "up" : "down", style: `height:${(50 * Math.abs(v)) / top2}%;${v >= 0 ? "bottom" : "top"}:50%` })), el("b", {}, hide ? "Locked" : v == null ? "No trades" : rText(v)), el("small", {}, when(s.from, { month: "short", year: "numeric" }))); })), muted("A good idea earns in most periods, not in one lucky spell.")),
      list.length > 1 && box("Account over all trades, starting at 100", curve, muted("Every trade risks 1% of the account.")),
      box("Trades", el("div", { className: "actions" }, button("Download", () => download("strategy-trades.csv", [["entered (UTC)", "coin", "side", "entry", "exit price", "left (UTC)", "why", "result in R", "part"], ...list.map((x) => [new Date(x.at * 1000).toISOString().slice(0, 16).replace("T", " "), x.symbol, x.side === 1 ? "BUY" : "SELL", x.entry, x.price, new Date(x.exit * 1000).toISOString().slice(0, 16).replace("T", " "), x.why, x.r.toFixed(3), x.part])]))),
        table(["Entered", "Coin", "Side", "Left because", "Result"], list.slice(-25).reverse().map((x) => [when(x.at), short(x.symbol), x.side === 1 ? "▲ BUY" : "▼ SELL", x.why, mark(x.r, (v) => `${v.toFixed(2)}R`)])), list.length > 25 && muted(`The newest 25 of ${fmt(list.length)}. The download has all.`)),
      box("How this was tested", el("ul", {}, el("li", {}, `${r.symbols.map(short).join(", ")} on ${r.tf}, ${r.source}, ${when(r.from, { dateStyle: "medium" })} to ${when(r.to, { dateStyle: "medium" })}, ${fmt(r.candles)} candles.`), el("li", {}, `Costs: ${r.cost}% for each side${r.funding ? ", and real funding payments" : ". Funding is not included, because this source has none"}.`), el("li", {}, "Closed candles only. A trade starts at the open of the next candle. If a candle reaches stop and target, the stop counts."), el("li", {}, "One trade at a time for each coin. Real fills can be worse."), el("li", {}, "1R is the money you risk on one trade."))));
    if (list.length > 1) {
      chart = LWC.createChart(curve, { autoSize: true, layout: { background: { color: color("--surface") }, textColor: color("--soft") }, grid: { vertLines: { visible: false }, horzLines: { color: color("--grid") } }, rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false } });
      let v = 100, was = 0; const pts = []; for (const x of list) { v *= Math.max(0, 1 + x.r / 100); x.exit === was ? (pts[pts.length - 1].value = v) : pts.push({ time: x.exit, value: v }); was = x.exit; }
      chart.addSeries(LWC.LineSeries, { color: color("--accent"), lineWidth: 2 }).setData(pts); chart.timeScale().fitContent();
    }
  }
  fill(place, el("div", { className: "bar" }, el("h1", {}, "My strategy")), testTabs(true), muted("Build an idea, test it on years of prices with all costs, and find out before you risk money. "), build, out);
  draw();
  return () => { gone = true; chart?.remove(); };
}
