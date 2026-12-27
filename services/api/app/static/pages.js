/* Home, scanner, backtest, signal log and settings. */
import * as LWC from "/static/vendor/lightweight-charts.mjs";
import { syncRecord, outcome, DEFAULT_TF, change, el, fill, load, send, keep, status, color, price, fmt, rText, when, trend, call, badge, tile, note, muted, box, button, link, field, select, table, toast, busy, problem, mark, move, spark, chips, pull, result, row, cell, SETUPS, MARKETS, NA, svg, logo, guard } from "/static/core.js";

const short = (x) => x.split("|").pop();
const to = (r) => `#/chart/${r.market}/${encodeURIComponent(r.symbol)}/${r.tf}`;
const face = (cls, ...rest) => el("section", { className: `result ${cls}` }, ...rest);
const every = (ms, act) => { const t = setInterval(() => !document.hidden && act(), ms); return () => clearInterval(t); };
const top = (title, ...rest) => el("header", { className: "bar" }, el("h1", {}, title), ...rest);

export async function home(place) {
  const body = el("div", {}, busy("Reading the markets…")), lead = el("div", {}, face("", busy("Reading the markets…"))), act = el("div", {});
  const hour = new Date().getHours(), hello = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  fill(place, top(hello, el("span", { className: "muted" }, new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }))), el("div", { className: "split" }, lead, act), body);
  let live = {}, before = {}; const mine = keep.get("tf", DEFAULT_TF);
  const now = (r) => live[r.market]?.[r.symbol] ?? r.price, change = (r) => (r.was ? 100 * (now(r) / r.was - 1) : null);
  /* Only the numbers change, so the cards do not flicker. */
  async function tick() {
    live = (await load("/api/prices")).prices;
    for (const node of place.querySelectorAll("[data-price]")) {
      const [m, x] = node.dataset.price.split("|"), v = live[m]?.[x], was = before[node.dataset.price]; if (v == null) continue;
      node.textContent = price(v);
      if (was != null && v !== was) { node.classList.remove("rise", "fall"); void node.offsetWidth; node.classList.add(v > was ? "rise" : "fall"); }
    }
    for (const node of place.querySelectorAll("[data-move]")) { const [m, x] = node.dataset.move.split("|"), v = live[m]?.[x], was = +node.dataset.was; if (v != null && was) fill(node, move(100 * (v / was - 1))); }
    for (const [m, list] of Object.entries(live)) for (const [x, v] of Object.entries(list)) before[`${m}|${x}`] = v;
  }
  const figure = (r, cls) => el("div", { className: cls, "data-price": `${r.market}|${r.symbol}` }, price(now(r))), moved = (r) => el("span", { "data-move": `${r.market}|${r.symbol}`, "data-was": r.was ?? "" }, move(change(r)));
  async function draw() {
    const [st, o] = await Promise.all([status(), load("/api/overview")]), out = [], need = st.params.find((p) => p.name === "gate.min_score").value;
    const best = (m, sym) => { const rows = o.rows.filter((r) => r.market === m && r.symbol === sym); return rows.find((x) => x.tf === mine && !x.error) || rows.find((x) => !x.error); };
    const first = st.choices.watch.map(([m, x]) => best(m, x)).find(Boolean);
    if (first) {
      const way = first.was ? (now(first) >= first.was ? "up" : "down") : "";
      fill(lead, face(`lead ${way}`, el("div", { className: "bar", style: "margin:0" }, el("h2", { style: "margin:0" }, short(first.symbol)), badge(first.label), el("span", { className: "grow" }), link("Open chart", to({ ...first, tf: mine }), "button main")), figure(first, "hero"), el("p", { style: "margin:0 0 12px;font-size:18px" }, moved(first), " in 24 hours"), chips(first.trends),
        el("div", { className: "bar", style: "margin:16px 0 0" }, el("span", {}, `On ${first.tf}: `, outcome(first), first.decision === "NO TRADE" ? el("span", { className: "muted" }, ", not a signal") : ""), link("What does this mean?", "#/learn/lean", "")), pull(first.scores.buy, first.scores.sell, need), spark(first.spark, way)));
    }
    fill(act, box("Signals running now", o.active.length ? el("ul", { className: "rows" }, o.active.map((s) => row(`act-${s.id}`, [cell(`${short(s.symbol)} ${s.tf}`, SETUPS[s.setup]), cell(price(s.plan.entry), "entry", true), cell(call(s.decision), s.events.at(-1)?.event || "waiting for entry", true)],
      [["Stop", price(s.plan.stop)], ["Target 1", price(s.plan.t1)], ["Target 2", price(s.plan.t2)], ["Score, not a chance of winning", `${s.score.toFixed(0)} of 100`], ["Signal time", when(s.time)], ["Chart", link("Open chart", to(s), "")]])))
      : [el("p", {}, "None. That is normal: the rules say NO TRADE most of the time."), el("div", { className: "actions" }, link("Open the scanner", "#/scanner"), link("Past signals", "#/signals"))],
      el("h3", {}, "New to charts?"), muted("The Learn tab explains every word and drawing used here, with pictures."), link("Start learning", "#/learn")));
    for (const m of Object.keys(MARKETS)) {
      const info = st.markets[m], list = st.choices.watch.filter(([x, y]) => x === m && !(first && first.market === m && first.symbol === y)); if (!list.length) continue;      // the first one is shown large above
      const cards = list.map(([, sym]) => { const r = best(m, sym), bad = o.rows.find((x) => x.market === m && x.symbol === sym && x.error);
        return el("a", { className: "card", href: `#/chart/${m}/${encodeURIComponent(sym)}/${mine}` }, el("div", { className: "top" }, el("b", {}, short(sym)), r ? badge(r.label) : ""), r ? [figure(r, "big"), moved(r), el("div", { className: "chips", style: "padding-bottom:0" }, el("span", { className: "chip" }, `${r.tf} `, outcome(r))), chips(r.trends), spark(r.spark, r.was ? (now(r) >= r.was ? "up" : "down") : "")] : bad?.code === "waiting" ? busy("Getting prices through this device…") : bad ? el("p", { className: "muted" }, bad.error) : busy("Reading…")); });
      out.push(el("div", { className: "bar", style: "margin:20px 0 10px" }, el("h2", { style: "margin:0" }, MARKETS[m]), el("span", { className: "muted" }, `${info.text}. ${o.rows.find((r) => r.market === m && r.source)?.source || info.source}${m === "crypto" && st.spot_instead ? ", because Binance futures did not answer" : ""}`)), el("div", { className: "cards" }, cards));
    }
    if (st.problem) out.push(note(`The background check had a problem: ${st.problem}`));
    fill(body, ...out);
  }
  await draw(); tick().catch(() => {});
  const a = every(10000, () => draw().catch(() => {})), b = every(2000, () => tick().catch(() => {}));
  return () => { a(); b(); };
}

export async function scanner(place) {
  const st = await status(), need = st.params.find((p) => p.name === "gate.min_score").value, f = keep.get("scan", { market: "", tf: "", what: "" }), body = el("div", {}, busy("Scanning…"));
  const pick = (k, options) => select(options, f[k], (v) => { f[k] = v; keep.set("scan", f); draw(); });
  fill(place, top("Scanner", el("span", { className: "grow" }), link("Signal record", "#/signals")), box(null, el("div", { className: "fields" }, field("Timeframe", pick("tf", [["", "All timeframes"], ...st.choices.scan.map((t) => [t, t])])), field("Show", pick("what", [["", "Everything"], ["signal", "BUY or SELL only"], ["setup", "Any setup"], ...Object.entries(SETUPS)]))), body));
  let data = null;
  async function draw(fresh) {
    if (fresh || !data) data = await load("/api/overview");
    const rows = data.rows.filter((r) => (!f.tf || r.tf === f.tf) && (!f.what || (!r.error && (f.what === "signal" ? r.decision !== "NO TRADE" : f.what === "setup" ? r.setup : r.setup === f.what)))).sort((a, b) => (b.decision !== "NO TRADE") - (a.decision !== "NO TRADE") || !!b.setup - !!a.setup || (b.score || 0) - (a.score || 0));
    fill(body, rows.length ? table(["Symbol", "Result", "Setup", "Sell and buy score", "Trend", "Main reason", "Candle closed"], rows.map((r) => r.error ? [link(`${short(r.symbol)} ${r.tf}`, to(r), ""), "No data", "", "", "", r.error, ""] : [link(`${short(r.symbol)} ${r.tf}`, to(r), ""), outcome(r), r.setup ? SETUPS[r.setup] : "None", pull(r.scores.buy, r.scores.sell, need, true), trend(r.trends[0][1]), r.why ? `${r.why[0]}. ${r.why[1]}` : "All checks passed", when(r.time)])) : muted(data.rows.length ? "Nothing matches these filters right now." : "The first scan is still running. This takes a few seconds."), muted("Scores count agreeing conditions. They are not a probability of winning. Closed candles only."));
  }
  await draw(true); return every(8000, () => draw(true).catch(() => {}));
}

export async function signals(place) {
  await syncRecord().catch(() => {});
  const d = await load("/api/signals"); d.signals = d.signals.filter((s) => s.setup !== "brandt");          // that strategy has its own journal
  const done = d.signals.filter((s) => s.r != null), sum = done.reduce((a, s) => a + s.r, 0), won = done.filter((s) => s.r > 0), lost = done.filter((s) => s.r <= 0), day = (t) => (t ? new Date(t * 1000).toISOString().slice(0, 16).replace("T", " ") : "");
  const csv = () => download("signals.csv", [["signal time (UTC)", "coin", "timeframe", "side", "setup", "score", "entry", "stop", "target 1", "target 2", "what happened", "result in R", "price source"], ...d.signals.map((s) => [day(s.time), s.symbol, s.tf, s.decision, SETUPS[s.setup], s.score.toFixed(0), s.plan.entry, s.plan.stop, s.plan.t1, s.plan.t2, s.events.map((e) => e.event).join(" / "), s.r == null ? "" : s.r.toFixed(3), s.source])]);
  fill(place, top("Signal record", el("span", { className: "grow" }), d.signals.length > 0 && button("Download", csv), link("Scanner", "#/scanner")),
    box("Every live signal, losses included", el("div", { className: "tiles" }, tile("Signals", fmt(d.signals.length)), tile("Finished trades", fmt(done.length)), tile("Average result", done.length ? rText(sum / done.length) : NA, "after costs"), tile("Won", done.length ? `${won.length} of ${done.length}` : NA), tile("Profit factor", lost.length && sum !== 0 ? (won.reduce((a, s) => a + s.r, 0) / -lost.reduce((a, s) => a + s.r, 0)).toFixed(2) : NA)),
      muted("This record survives restarts: each phone or computer you use keeps a copy and puts back what the server has forgotten. "), muted(d.untouched ? "Checked: no signal here has been changed." : ""), !d.untouched && note("WARNING: the signal records do not match their fingerprints. The database file was changed from outside the app."), done.length < 30 && done.length > 0 && note(`${done.length} results are too few to judge. Wait for at least 30, better 100.`)),
    box(null, d.signals.length ? table(["Signal", "Side", "Setup", "Score", "Entry", "Stop", "Target 1", "What happened", "Result"], d.signals.map((s) => [link(`${short(s.symbol)} ${s.tf}, ${when(s.time)}`, to(s), ""), call(s.decision), SETUPS[s.setup], s.score.toFixed(0), price(s.plan.entry), price(s.plan.stop), price(s.plan.t1), s.events.map((e) => e.event).join(", ") || "Waiting for entry", s.r == null ? (s.done ? "No trade" : "Running") : mark(s.r, (v) => `${v.toFixed(2)}R`)])) : [el("p", {}, "No live signals yet. The strict rules give few of them, and a signal is written only while the app is awake, at the moment a candle closes. It is never added afterwards."), el("div", { className: "actions" }, link("Test an idea on past prices instead", "#/tester", "button main"))]),
    d.gaps.length > 0 && box("Times the app was off", muted("Signals in these periods are missing on purpose. They are never filled in later."), el("ul", {}, d.gaps.map((g) => el("li", {}, `${when(g.begin)} to ${when(g.finish)}`)))));
}

/* The two sides of the Backtest screen. */
export const testTabs = (mine) => el("div", { className: "pills tests" }, el("a", { href: "#/backtest", "aria-current": mine ? null : "true" }, "The app's rules"), el("a", { href: "#/tester", "aria-current": mine ? "true" : null }, "My strategy"));
/* Save rows as a file that Excel and Google Sheets open. */
export function download(name, rows) {
  const text = rows.map((r) => r.map((x) => { const t = x == null ? "" : String(x); return /^[=+@]/.test(t) || /[",\n]/.test(t) ? `"${t.replace(/^(?=[=+@])/, "'").replaceAll('"', '""')}"` : t; }).join(",")).join("\r\n");
  const a = el("a", { href: URL.createObjectURL(new Blob(["\ufeff" + text], { type: "text/csv" })), download: name }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

export async function backtest(place, [market, symbol, tf]) {
  const st = await status(), list = st.choices.watch;
  if (!symbol) [market, symbol] = list[0] || ["crypto", "BTCUSDT"];
  tf = tf || "4h";
  const go = (m, x, t) => (location.hash = `#/backtest/${m}/${encodeURIComponent(x)}/${t}`), body = el("div", {}, busy("Loading…")), q = `market=${market}&symbol=${encodeURIComponent(symbol)}&tf=${tf}`;
  const run = button("Run the test", async () => { await send("/api/backtest", { market, symbol, tf }); await draw(); }, { className: "main" });
  fill(place, top("Backtest"), testTabs(false), box(null, el("div", { className: "fields" }, field("Symbol", select((list.some(([m, x]) => m === market && x === symbol) ? list : [[market, symbol], ...list]).map(([m, x]) => [`${m}|${x}`, short(x)]), `${market}|${symbol}`, (v) => { const i = v.indexOf("|"); go(v.slice(0, i), v.slice(i + 1), tf); })), field("Timeframe", select(st.timeframes.map((t) => [t, t]), tf, (t) => go(market, symbol, t))), run)), body);
  let shown = 0, charted = null;
  async function draw() {
    const d = await load(`/api/backtest?${q}`), r = d.result; run.disabled = d.job.state === "running";
    if (d.job.state === "running") { shown = 0; fill(body, box(null, busy(d.job.text), muted("Downloading years of candles can take up to a minute."))); return; }
    if (d.job.state === "failed" && !r) return fill(body, box(null, note(d.job.text)));
    if (!r) return fill(body, box("Not tested yet", el("p", {}, "The test replays history candle by candle with the same rules as the live signals, and includes fees, slippage and careful fills.")));
    if (shown === r.at) return; shown = r.at; charted?.remove(); charted = null;
    const P = [["training", "Training"], ["validation", "Validation"], ["test", "Locked test"]], t = r.parts.test, n1 = (v, k = 2) => (v == null ? NA : v.toFixed(k)), per = (v) => (v == null ? NA : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}%`);
    const line = (name, get) => [name, ...P.map(([k]) => (r.parts[k].trades ? get(r.parts[k]) : NA))], curve = el("div", { className: "curve" });
    fill(body, d.job.state === "failed" ? note(d.job.text) : "", d.rules !== r.rules ? note("Your settings changed after this test. Run it again.") : "",
      box(null, el("p", { className: "verdict" }, r.edge ? "Passed all four checks on past data" : "■ No edge shown after costs"), el("p", {}, r.edge ? "This is evidence, not proof. Markets change, and past results do not promise future profit." : "On this history the rules did not show that they make money. Do not rely on these signals for real trades."),
        el("ul", { className: "plain" }, r.checks.map(([name, ok, v]) => el("li", {}, `${ok ? "✓ Passed" : "✗ Not passed"}: ${name} (${v})`))), muted(`${short(r.symbol)} ${r.tf}, ${r.source}, ${when(r.from, { dateStyle: "medium" })} to ${when(r.to, { dateStyle: "medium" })}, ${fmt(r.candles)} candles. ${fmt(r.setups)} setups were found. This locked test has been looked at ${r.looks} ${r.looks === 1 ? "time" : "times"}: the more often you change settings and look again, the less it proves.`)),
      box("Results", table(["", ...P.map((p) => p[1])], [["Number of trades", ...P.map(([k]) => fmt(r.parts[k].trades))], line("Win rate", (s) => `${s.win_rate.toFixed(0)}% (range ${s.win_low.toFixed(0)} to ${s.win_high.toFixed(0)}%)`), line("Profit factor", (s) => n1(s.profit_factor)), line("Expectancy per trade", (s) => rText(s.average_r)), line("Average win", (s) => rText(s.average_win)), line("Average loss", (s) => rText(s.average_loss)), line("Maximum drawdown", (s) => `${s.drawdown.toFixed(1)}%`), line("Return at your risk per trade", (s) => per(s.return)),
        ["Buy and hold return", ...P.map(([k]) => per(r.parts[k].hold?.return))], ["Buy and hold drawdown", ...P.map(([k]) => (r.parts[k].hold ? `${r.parts[k].hold.drawdown.toFixed(1)}%` : NA))], ["Signals never filled", ...P.map(([k]) => fmt(r.parts[k].unfilled))]]), muted("1R is the money risked on a trade. Only the locked test column counts as evidence."), P.some(([k]) => r.parts[k].trades > 0 && r.parts[k].trades < 30) && note("Fewer than 30 trades in a column is too few to judge.")),
      r.trades.length > 1 ? box("Account value over every trade in this backtest, starting at 100", curve) : "",
      box("Walk-forward windows", r.walk.length ? table(["Window", "Score limit chosen before it", "Trades", "Average", "Return"], r.walk.map((w) => [`${when(w.from, { dateStyle: "medium" })} to ${when(w.to, { dateStyle: "medium" })}`, w.limit, w.trades, rText(w.average_r), per(w.return)])) : muted("Not enough history for walk-forward windows on this timeframe.")),
      box("By setup, all parts together", table(["Setup", "Trades", "Win rate", "Average", "Profit factor"], Object.entries(r.by_setup).map(([k, s]) => [k, s.trades, s.trades ? `${s.win_rate.toFixed(0)}%` : NA, rText(s.average_r), n1(s.profit_factor)]))),
      box("What this test cannot tell you", el("ul", {}, el("li", {}, `Costs are an assumption of ${r.cost}% per side for fees and slippage. Check them against your exchange and change them in Settings.`), market === "crypto" ? el("li", {}, r.funding_from ? `Funding is included from ${when(r.funding_from, { dateStyle: "medium" })}. Earlier trades have none.` : "Funding costs are not included, because this source does not provide them.") : "", el("li", {}, "Survivorship: these symbols are watched because they did well enough to survive. That flatters any test on old data."), el("li", {}, "Real fills can be worse than assumed, above all in fast markets."))));
    if (r.trades.length > 1) {
      charted = LWC.createChart(curve, { autoSize: true, layout: { background: { color: color("--surface") }, textColor: color("--soft") }, grid: { vertLines: { visible: false }, horzLines: { color: color("--grid") } }, rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false } });
      let v = 100, was = 0; const risk = st.params.find((p) => p.name === "backtest.risk_pct").value, pts = [];
      for (const x of [...r.trades].sort((a, b) => a.exit - b.exit)) { v *= Math.max(0, 1 + (x.r * risk) / 100); x.exit === was ? (pts[pts.length - 1].value = v) : pts.push({ time: x.exit, value: v }); was = x.exit; }
      charted.addSeries(LWC.LineSeries, { color: color("--accent"), lineWidth: 2 }).setData(pts); charted.timeScale().fitContent();
    }
  }
  await draw(); const stop = every(2000, () => draw().catch(() => {}));
  return () => { stop(); charted?.remove(); };
}

/* ---------- settings ---------- */
const PIC = { user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.500 20c1.200-3.600 4-5 7.500-5s6.300 1.400 7.500 5", look: "M12 3v2M12 19v2M3 12h2M19 12h2M5.600 5.600 7 7M17 17l1.400 1.400M5.600 18.400 7 17M17 7l1.400-1.400M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z", coins: "M12 3 3.500 8 12 13l8.500-5zM3.500 12.500 12 17.500l8.500-5M3.500 16.500 12 21.500l8.500-5", feed: "M4 18c2-6 4-9 6-4s4 3 5-3 3-6 5-5M4 21h16", bell: "M6 16v-5a6 6 0 1 1 12 0v5l1.500 2h-15zM10 21h4", cost: "M5 19 19 5M7.500 9.500a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM16.500 18.500a2 2 0 1 0 0-4 2 2 0 0 0 0 4z", talk: "M5 5h14v10H11l-5 4v-4H5zM9 9h6M9 12h4", rules: "M5 7h9M18 7h1M5 12h2M11 12h8M5 17h7M16 17h3M16 5v4M9 10v4M14 15v4" };
const pic = (k) => svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: PIC[k] }));
const part = (k, title, text, ...rest) => el("section", { className: `part ${k}` }, el("header", {}, el("span", { className: "part-pic" }, pic(k)), el("div", {}, el("h2", {}, title), text && muted(text))), ...rest);
/* One choice out of a few, shown as cards. */
function choose(label, options, value, act) {
  const cards = options.map(([v, name, hint, show]) => { const b = el("button", { type: "button", role: "radio", className: "option" }, show, el("span", {}, el("b", {}, name), hint && el("small", {}, hint))); b.value = v; b.onclick = () => guard(b, async () => { await act(v); mark2(v); }); return b; });
  const mark2 = (v) => cards.forEach((b) => b.setAttribute("aria-checked", String(b.value === String(v))));
  mark2(value); return el("div", {}, el("h3", {}, label), el("div", { className: "options", role: "radiogroup", "aria-label": label }, cards));
}
/* An on and off switch. If saving fails it goes back. */
function flick(name, hint, on, act) {
  const i = el("input", { type: "checkbox", role: "switch", checked: on });
  i.onchange = () => Promise.resolve().then(() => act(i.checked)).catch((e) => { i.checked = !i.checked; toast(e.message, true); });
  return el("label", { className: "flick" }, el("span", {}, el("b", {}, name), hint && el("small", {}, hint)), i);
}
const theme = (page, surface, line) => el("span", { className: "mini", style: `background:${page};border-color:${line}` }, el("i", { style: `background:${surface}` }), el("i", { style: `background:${line}` }), el("i", { style: `background:${line}` }));
const sample = (up, down) => el("span", { className: "mini sticks", style: "background:var(--page)" }, [[up, 14], [down, 9], [up, 18], [up, 24], [down, 12]].map(([c, h]) => el("i", { style: `background:${c};height:${h}px` })));

export async function settings(place) {
  const st = await status(true), c = st.choices, save = async (x, text = "Saved.") => { await change(x); toast(text); }, num = (v) => el("input", { type: "number", step: "any", value: v });
  const look = (k, v) => { keep.set(k, v); document.documentElement.dataset[k === "look" ? "theme" : "colours"] = v; };
  const alerts = el("div", {}), coins = el("div", { className: "coins" }), sym = el("input", { placeholder: "Add a coin, such as XRP", "aria-label": "Coin to add", autocapitalize: "characters", spellcheck: false });
  async function listAlerts() { const a = (await load("/api/alerts")).filter((x) => x.active); fill(alerts, a.length ? el("div", { className: "coins" }, a.map((x) => el("span", { className: "coin" }, `${short(x.symbol)} ${x.side} ${price(x.price)}`, button("✕", async () => { await send(`/api/alerts/${x.id}/remove`); await listAlerts(); }, { "aria-label": `Remove the alert for ${short(x.symbol)}` })))) : muted("None yet. Set one with the Alert button on a chart.")); }
  const listCoins = () => fill(coins, c.watch.map(([, x], i) => el("span", { className: "coin" }, el("b", {}, short(x).replace("USDT", "")), c.watch.length > 1 && button("✕", async () => { const left = c.watch.filter((_, k) => k !== i); await save({ watch: left }, `${short(x)} removed.`); c.watch = left; listCoins(); }, { "aria-label": `Remove ${short(x)}` }))));
  const add = async () => {
    let x = sym.value.trim().toUpperCase(); if (!x) throw new Error("Type a coin first."); if (!/USD[TC]$/.test(x)) x += "USDT";
    if (c.watch.some(([, y]) => y === x)) throw new Error(`${x} is already in your list.`);
    await load(`/api/tail?market=crypto&symbol=${encodeURIComponent(x)}&tf=1h`).catch(() => { throw new Error(`${x} was not found at this price source.`); });
    const more = [...c.watch, ["crypto", x]]; await save({ watch: more }, `${x} added.`); c.watch = more; sym.value = ""; listCoins();
  };
  const cost = num(c.cost.crypto), groups = {}; for (const p of st.params) (groups[p.name.split(".")[0]] ||= []).push(p);
  const inputs = Object.fromEntries(st.params.map((p) => [p.name, num(p.value)])), title = { atr: "Candle size (ATR)", swing: "Swings", trend: "Trend", structure: "Structure", sr: "Support and resistance", ob: "Order blocks", liq: "Liquidity", fvg: "Fair value gaps", momentum: "Momentum", volume: "Volume", volatility: "Volatility", weights: "Score weights", crypto: "Funding", setup: "Setups, stops and targets", gate: "NO TRADE checks", pattern: "Chart patterns", backtest: "Backtest" };
  const scan = el("div", { className: "pills" }, st.timeframes.map((t) => { const b = el("button", { type: "button", "aria-pressed": String(c.scan.includes(t)) }, t); b.onclick = () => guard(b, async () => { const next = c.scan.includes(t) ? c.scan.filter((x) => x !== t) : [...c.scan, t]; await save({ scan: next }); c.scan = next; b.setAttribute("aria-pressed", String(next.includes(t))); }); return b; }));
  const start = el("div", { className: "pills" }, st.timeframes.map((t) => { const b = el("button", { type: "button", "aria-pressed": String(t === keep.get("tf", DEFAULT_TF)) }, t); b.onclick = () => { keep.set("tf", t); for (const x of start.children) x.setAttribute("aria-pressed", String(x === b)); toast(`Charts open on ${t}.`); }; return b; }));
  const people = () => {
    if (!st.hosted) return muted("On your own computer there is no login.");
    if (st.platform) return muted("To change the ID or password, edit APP_USER and APP_PASSWORD under Environment in Render.");
    const user = el("input", { value: st.user, autocomplete: "username", autocapitalize: "none", spellcheck: false }), old = el("input", { type: "password", autocomplete: "current-password" }), fresh = el("input", { type: "password", autocomplete: "new-password" });
    return el("details", {}, el("summary", {}, "Change ID or password"), el("div", { className: "fields" }, field("ID", user), field("New password", fresh, "12 characters or more. Leave empty to keep it"), field("Current password", old), button("Save sign-in", async () => { await send("/api/password", { user: user.value, old: old.value, new: fresh.value }); old.value = fresh.value = ""; toast("Saved. Other devices were signed out."); })));
  };
  fill(place, el("div", { className: "me" }, logo(), el("div", { className: "grow" }, el("h1", {}, st.hosted ? st.user : "Settings"), muted(st.hosted ? "Signed in" : "On this computer", ` · version ${st.version} · prices from ${st.markets.crypto.source}`), people()), st.hosted && button("Sign out", async () => { await send("/api/logout"); location.reload(); })),
    el("div", { className: "parts2" },
      part("look", "Look", "Saved on this device.", choose("Theme", [["dark", "Dark", null, theme("#0b101b", "#121a2b", "#243049")], ["light", "Light", null, theme("#f3f5fa", "#ffffff", "#d8dfeb")]], keep.get("look", "dark"), (v) => look("look", v)),
        choose("Up and down colours", [["blue", "Blue and orange", null, sample("#4c9bf5", "#ec7636")], ["green", "Green and red", null, sample("#33c27a", "#f0686a")]], keep.get("colours", "blue"), (v) => look("colours", v)),
        choose("Candles", [["candles", "Candles"], ["bars", "Bars"], ["hollow", "Hollow"]], keep.get("shape", "candles"), (v) => keep.set("shape", v)), el("h3", {}, "Charts open on"), start),
      part("coins", "Coins", "Shown on Home and in the Scanner.", coins, el("div", { className: "add" }, sym, button("Add", add, { className: "main" })), el("h3", {}, "Timeframes to scan"), scan),
      part("feed", "Prices", null, choose("Source", [["binance", "Binance futures", "With funding data"], ["binance-spot", "Binance spot", "No funding data"], ["bybit", "Bybit futures", "New, with funding data"], ["okx", "OKX futures", "OKX lists India as restricted"]], c.crypto_source, (v) => save({ crypto_source: v }, "Source changed.")), st.crypto_note && note(st.crypto_note)),
      part("bell", "Alerts", null, el("div", { className: "flicks" }, flick("Alerts on this device", "While the app is open", globalThis.Notification?.permission === "granted", async (on) => { if (!on) throw new Error("Switch this off in the browser's site settings."); if (!("Notification" in globalThis)) throw new Error("This browser has no notifications."); if (await Notification.requestPermission() !== "granted") throw new Error("The browser blocked it. Allow notifications in its site settings."); toast("Alerts are on."); }),
        flick("Telegram", st.keys.TELEGRAM_BOT_TOKEN ? "Connected" : "Needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID on the server", c.telegram, (on) => { if (on && !st.keys.TELEGRAM_BOT_TOKEN) throw new Error("Add the two Telegram values on the server first. README.md shows how."); return save({ telegram: on }); })), st.keys.TELEGRAM_BOT_TOKEN && button("Send a test", async () => { await send("/api/telegram-test"); toast("Test sent."); }), el("h3", {}, "Price alerts"), alerts),
      part("cost", "Trading costs", "Fees plus slippage for each side, in percent. Used by signals and backtests. Check your exchange's fees.", el("div", { className: "add" }, cost, button("Save", () => save({ cost: { crypto: +cost.value } })))),
      part("talk", "Explanations", "Fixed rules write them. Claude can word the same facts instead.", el("div", { className: "flicks" }, flick("Use Claude for the wording", `${st.claude === "works" ? "Your key works. " : st.claude ? `Your key: ${st.claude}. ` : ""}Paid by use. Stays off for Binance prices, because Binance's data terms do not allow it`, c.ai, (on) => { if (on && !st.keys.ANTHROPIC_API_KEY) throw new Error("Add ANTHROPIC_API_KEY on the server first."); return save({ ai: on }); }))),
      part("rules", "Rules", `Rules version ${st.rules}. Changing them until a backtest looks good usually makes the future worse, not better.`, el("div", { className: "groups" }, Object.entries(groups).map(([g, list]) => el("details", {}, el("summary", {}, title[g] || g), el("div", { className: "fields" }, list.map((p) => field(p.label, inputs[p.name], `${p.min} to ${p.max}. Default ${p.default}`)))))),
        el("div", { className: "actions" }, button("Save rules", () => save({ params: Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, +i.value])) }, "Rules saved. New signals use them. Old signals stay as they were."), { className: "main" }), button("Back to defaults", async () => { await save({ params: {} }, "Defaults restored."); dispatchEvent(new Event("restyle")); })))),
    st.platform && muted("Free hosting forgets everything when it restarts. This device keeps your settings and drawings and puts them back when you open the app. It does the same for the signal record. Only price alerts are lost."));
  sym.onkeydown = (e) => { if (e.key === "Enter") e.target.nextSibling.click(); };
  listCoins(); await listAlerts();
}
