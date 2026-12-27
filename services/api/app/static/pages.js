/* Home, scanner, backtest, signal log, paper trading and settings. */
import * as LWC from "/static/vendor/lightweight-charts.mjs";
import { el, fill, load, send, keep, status, color, price, fmt, usdt, inr, pct, rText, when, trend, call, badge, tile, note, muted, box, button, link, field, select, table, toast, busy, problem, mark, move, money, spark, chips, pull, result, row, cell, SETUPS, MARKETS, NA } from "/static/core.js";

const short = (x) => x.split("|").pop();
const to = (r) => `#/chart/${r.market}/${encodeURIComponent(r.symbol)}/${r.tf}`;
const face = (cls, ...rest) => el("section", { className: `result ${cls}` }, ...rest);
const every = (ms, act) => { const t = setInterval(() => !document.hidden && act(), ms); return () => clearInterval(t); };
const top = (title, ...rest) => el("header", { className: "bar" }, el("h1", {}, title), ...rest);

export async function home(place) {
  const body = el("div", {}, busy("Reading the markets…")), mine = el("div", {}), act = el("div", {});
  const hour = new Date().getHours(), hello = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  fill(place, top(hello, el("span", { className: "muted" }, new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }))), el("div", { className: "split" }, mine, act), body);
  let live = {};
  /* Only the numbers change, so the cards do not flicker. */
  async function tick() {
    live = (await load("/api/prices")).prices;
    for (const node of body.querySelectorAll("[data-price]")) { const [m, x] = node.dataset.price.split("|"), v = live[m]?.[x]; if (v != null) node.textContent = price(v); }
    for (const node of body.querySelectorAll("[data-move]")) { const [m, x] = node.dataset.move.split("|"), v = live[m]?.[x], was = +node.dataset.was; if (v != null && was) fill(node, move(100 * (v / was - 1))); }
  }
  async function draw() {
    const [st, o] = await Promise.all([status(), load("/api/overview")]), out = [];
    fill(act, box("Signals running now", o.active.length ? el("ul", { className: "rows" }, o.active.map((s) => row(`act-${s.id}`, [cell(`${short(s.symbol)} ${s.tf}`, SETUPS[s.setup]), cell(price(s.plan.entry), "entry", true), cell(call(s.decision), s.events.at(-1)?.event || "waiting for entry", true)],
      [["Stop", price(s.plan.stop)], ["Target 1", price(s.plan.t1)], ["Target 2", price(s.plan.t2)], ["Score, not a chance of winning", `${s.score.toFixed(0)} of 100`], ["Signal time", when(s.time)], ["Chart", link("Open chart", to(s), "")]])))
      : [el("p", {}, "None. That is normal: the rules say NO TRADE most of the time."), el("div", { className: "actions" }, link("Open the scanner", "#/scanner"), link("Past signals", "#/signals"))]));
    for (const m of Object.keys(MARKETS)) {
      const info = st.markets[m], list = st.choices.watch.filter(([x]) => x === m); if (!list.length) continue;
      const cards = list.map(([, sym]) => { const rows = o.rows.filter((r) => r.market === m && r.symbol === sym), r = rows.find((x) => x.tf === "1h" && !x.error) || rows.find((x) => !x.error), bad = rows.find((x) => x.error);
        return el("a", { className: "card", href: `#/chart/${m}/${encodeURIComponent(sym)}/${r?.tf || "1h"}` }, el("div", { className: "top" }, el("b", {}, short(sym)), r ? badge(r.label) : ""), r ? [el("div", { className: "big", "data-price": `${m}|${sym}` }, price(live[m]?.[sym] ?? r.price)), el("span", { "data-move": `${m}|${sym}`, "data-was": r.was ?? "" }, move(r.was ? 100 * ((live[m]?.[sym] ?? r.price) / r.was - 1) : null)), chips(r.trends), spark(r.spark, r.was ? (r.price >= r.was ? "up" : "down") : "")] : bad ? el("p", { className: "muted" }, bad.error) : busy("Reading…")); });
      out.push(el("div", { className: "bar", style: "margin:20px 0 10px" }, el("h2", { style: "margin:0" }, MARKETS[m]), el("span", { className: "muted" }, `${info.text}. ${info.source}`)), info.ready ? el("div", { className: "cards" }, cards) : box(null, el("p", {}, m === "india" ? "Add your free Upstox token to see Indian markets." : "Add your free Alpaca keys to see US markets."), el("div", { className: "actions" }, link("Set it up", "#/settings"), link("Try with made-up prices", `#/chart/${m}/${encodeURIComponent(list[0][1])}/1h/demo`))));
    }
    if (st.problem) out.push(note(`The background check had a problem: ${st.problem}`));
    fill(body, ...out);
  }
  async function account() {
    const st = await status();
    if (!st.keys.COINSWITCH_API_KEY) return fill(mine, face("", el("h2", {}, "Your CoinSwitch account"), el("div", { className: "hero", style: "font-size:34px" }, "See your profit beside the analysis"), el("p", {}, "Connect CoinSwitch to see your coins, orders and futures here. It is read only."), el("div", { className: "actions" }, link("Connect CoinSwitch", "#/portfolio", "button main"), link("See an example", "#/portfolio/demo"))));
    try {
      const p = await load("/api/portfolio"), whole = el("div", { className: "hero" }, busy("Adding up…"));
      fill(mine, face("", el("h2", {}, "Overall profit or loss on CoinSwitch"), p.spot && whole, !p.spot ? note(p.message) : el("div", { className: "tiles" }, p.spot.ok ? [tile("Coins, profit or loss", mark(p.spot.pnl, inr), p.spot.pnl_pct == null ? null : `${pct(p.spot.pnl_pct)} of money invested`), tile("Coins are worth", inr(p.spot.value))] : tile("Coins", NA, p.spot.message), p.futures.ok ? tile("Open futures", p.futures.positions.length ? mark(p.futures.pnl, usdt) : "None open") : tile("Futures", NA, p.futures.message), p.orders?.ok && tile("Open orders", fmt(p.orders.list.length))), el("div", { className: "actions" }, link("Open portfolio", "#/portfolio"))));
      if (!p.spot) return;
      const all = await load("/api/overall");
      const r = result(all.ok ? all.total : null, inr); fill(whole, el("span", { className: `mark ${r.cls}` }, r.text)); whole.after(muted(all.ok ? (all.missing.length ? "Some parts are missing. Open the portfolio to see which." : "An estimate before some costs. Open the portfolio for details.") : "It could not be worked out right now.")); mine.firstChild.className = `result ${r.cls}`;
    } catch (e) { fill(mine, box("Your CoinSwitch account", note(e.message))); }
  }
  account(); await draw(); tick().catch(() => {});
  const a = every(10000, () => draw().catch(() => {})), b = every(2000, () => tick().catch(() => {})), c = every(60000, account);
  return () => { a(); b(); c(); };
}

export async function scanner(place) {
  const st = await status(), need = st.params.find((p) => p.name === "gate.min_score").value, f = keep.get("scan", { market: "", tf: "", what: "" }), body = el("div", {}, busy("Scanning…"));
  const pick = (k, options) => select(options, f[k], (v) => { f[k] = v; keep.set("scan", f); draw(); });
  fill(place, top("Scanner", el("span", { className: "grow" }), link("Signal log", "#/signals")), box(null, el("div", { className: "fields" }, field("Market", pick("market", [["", "All markets"], ...Object.entries(MARKETS)])), field("Timeframe", pick("tf", [["", "All timeframes"], ...st.choices.scan.map((t) => [t, t])])), field("Show", pick("what", [["", "Everything"], ["signal", "BUY or SELL only"], ["setup", "Any setup"], ...Object.entries(SETUPS)]))), body));
  let data = null;
  async function draw(fresh) {
    if (fresh || !data) data = await load("/api/overview");
    const rows = data.rows.filter((r) => (!f.market || r.market === f.market) && (!f.tf || r.tf === f.tf) && (!f.what || (!r.error && (f.what === "signal" ? r.decision !== "NO TRADE" : f.what === "setup" ? r.setup : r.setup === f.what)))).sort((a, b) => (b.decision !== "NO TRADE") - (a.decision !== "NO TRADE") || !!b.setup - !!a.setup || (b.score || 0) - (a.score || 0));
    fill(body, rows.length ? table(["Symbol", "Result", "Setup", "Sell and buy score", "Trend", "Main reason", "Candle closed"], rows.map((r) => r.error ? [link(`${short(r.symbol)} ${r.tf}`, to(r), ""), "No data", "", "", "", r.error, ""] : [link(`${short(r.symbol)} ${r.tf}`, to(r), ""), call(r.decision), r.setup ? SETUPS[r.setup] : "None", pull(r.scores.buy, r.scores.sell, need, true), trend(r.trends[0][1]), r.why ? `${r.why[0]}. ${r.why[1]}` : "All checks passed", when(r.time)])) : muted(data.rows.length ? "Nothing matches these filters right now." : "The first scan is still running. This takes a few seconds."), muted("Scores count agreeing conditions. They are not a probability of winning. Closed candles only."));
  }
  await draw(true); return every(8000, () => draw(true).catch(() => {}));
}

export async function signals(place) {
  const d = await load("/api/signals"), done = d.signals.filter((s) => s.r != null), sum = done.reduce((a, s) => a + s.r, 0);
  fill(place, top("Signal log", el("span", { className: "grow" }), link("Scanner", "#/scanner")),
    box("Every live signal, losses included", el("div", { className: "tiles" }, tile("Signals", fmt(d.signals.length)), tile("Finished trades", fmt(done.length)), tile("Total result", done.length ? rText(sum) : NA, "after costs"), tile("Won", done.length ? `${done.filter((s) => s.r > 0).length} of ${done.length}` : NA)), muted(d.untouched ? "Checked: no signal has been changed since it was written." : ""), !d.untouched && note("WARNING: the signal records do not match their fingerprints. The database file was changed from outside the app."), done.length < 30 && done.length > 0 && muted("Too few results to judge.")),
    box(null, d.signals.length ? table(["Signal", "Side", "Setup", "Score", "Entry", "Stop", "Target 1", "What happened", "Result"], d.signals.map((s) => [link(`${short(s.symbol)} ${s.tf}, ${when(s.time)}`, to(s), ""), call(s.decision), SETUPS[s.setup], s.score.toFixed(0), price(s.plan.entry), price(s.plan.stop), price(s.plan.t1), s.events.map((e) => e.event).join(", ") || "Waiting for entry", s.r == null ? (s.done ? "No trade" : "Running") : mark(s.r, (v) => `${v.toFixed(2)}R`)])) : el("p", {}, "No live signals yet. Keep the app running: a signal is written only at the moment a candle closes, and never added afterwards.")),
    d.gaps.length > 0 && box("Times the app was off", muted("Signals in these periods are missing on purpose. They are never filled in later."), el("ul", {}, d.gaps.map((g) => el("li", {}, `${when(g.begin)} to ${when(g.finish)}`)))));
}

export async function backtest(place, [market, symbol, tf]) {
  const st = await status(), list = st.choices.watch.filter(([m]) => st.markets[m].ready);
  if (!symbol) [market, symbol] = list[0] || ["crypto", "BTCUSDT"];
  tf = tf || "4h";
  const go = (m, x, t) => (location.hash = `#/backtest/${m}/${encodeURIComponent(x)}/${t}`), body = el("div", {}, busy("Loading…")), q = `market=${market}&symbol=${encodeURIComponent(symbol)}&tf=${tf}`;
  const run = button("Run the test", async () => { await send("/api/backtest", { market, symbol, tf }); await draw(); }, { className: "main" });
  fill(place, top("Backtest"), box(null, el("div", { className: "fields" }, field("Symbol", select((list.some(([m, x]) => m === market && x === symbol) ? list : [[market, symbol], ...list]).map(([m, x]) => [`${m}|${x}`, `${short(x)} · ${MARKETS[m]}`]), `${market}|${symbol}`, (v) => { const i = v.indexOf("|"); go(v.slice(0, i), v.slice(i + 1), tf); })), field("Timeframe", select(st.timeframes.map((t) => [t, t]), tf, (t) => go(market, symbol, t))), run)), body);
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
      box("What this test cannot tell you", el("ul", {}, el("li", {}, `Costs are an assumption of ${r.cost}% per side for fees and slippage. Check them against your broker and change them in Settings.`), market === "crypto" ? el("li", {}, r.funding_from ? `Funding is included from ${when(r.funding_from, { dateStyle: "medium" })}. Earlier trades have none.` : "Funding costs are not included, because this source does not provide them.") : el("li", {}, "Dividends and taxes on profit are not included."), el("li", {}, "Survivorship: these symbols are watched because they did well enough to survive. That flatters any test on old data."), el("li", {}, "Real fills can be worse than assumed, above all in fast markets."))));
    if (r.trades.length > 1) {
      charted = LWC.createChart(curve, { autoSize: true, layout: { background: { color: color("--surface") }, textColor: color("--soft") }, grid: { vertLines: { visible: false }, horzLines: { color: color("--grid") } }, rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false } });
      let v = 100, was = 0; const risk = st.params.find((p) => p.name === "risk.risk_pct").value, pts = [];
      for (const x of [...r.trades].sort((a, b) => a.exit - b.exit)) { v *= Math.max(0, 1 + (x.r * risk) / 100); x.exit === was ? (pts[pts.length - 1].value = v) : pts.push({ time: x.exit, value: v }); was = x.exit; }
      charted.addSeries(LWC.LineSeries, { color: color("--accent"), lineWidth: 2 }).setData(pts); charted.timeScale().fitContent();
    }
  }
  await draw(); const stop = every(2000, () => draw().catch(() => {}));
  return () => { stop(); charted?.remove(); };
}

export async function paper(place) {
  const body = el("div", {}); fill(place, top("Paper trading and journal", el("span", { className: "muted" }, "Practice only. No real orders.")), body); let typing = false;
  async function draw() {
    if (typing) return;
    const d = await load("/api/paper"), now = d.trades.filter((t) => ["waiting", "open"].includes(t.status)), old = d.trades.filter((t) => !["waiting", "open"].includes(t.status)), ended = old.filter((t) => t.status === "closed"), rs = ended.map((t) => t.body.r);
    const plan = (b) => [["Stop", price(b.plan.stop)], ["Target 1", price(b.plan.t1)], ["Target 2", price(b.plan.t2)], ["Size", fmt(b.size, { maximumFractionDigits: 6 })], ["Opened", when(b.opened)], ["Data", b.label], ["Why", b.note || "No note"], b.events.length > 0 && ["What happened", b.events.map((e) => `${e[1]} at ${price(e[2])}`).join(", ")]];
    const name = (t) => cell(`${short(t.body.symbol)} ${t.body.tf}`, t.body.plan.side === 1 ? "▲ Buy" : "▼ Sell");
    const learn = (t) => { const x = el("textarea", { rows: 2, value: t.body.lesson || "", placeholder: "What did you learn?", onfocus: () => (typing = true), onblur: () => (typing = false) }); return el("div", {}, x, button("Save", async () => { await send(`/api/paper/${t.id}/lesson`, { text: x.value }); toast("Saved in your journal."); })); };
    fill(body, box("Today", el("div", { className: "tiles" }, Object.entries(d.limits).filter(([m]) => m === "crypto" || d.trades.some((t) => t.body.market === m)).map(([m, x]) => tile(`${MARKETS[m]}, result today`, mark(x.today, money[m]), `New trades stop after a loss of ${money[m](x.limit)}`)))),
      box("Open", now.length ? el("ul", { className: "rows" }, now.map((t) => { const b = t.body, up = t.status === "open" && t.price && b.fill ? (t.price - b.fill) * b.plan.side * b.size * (b.left ?? 1) : null; return row(`p${t.id}`, [name(t), cell(price(b.fill ?? b.plan.entry), t.status === "open" ? "filled at" : "waiting for", true), cell(t.status === "open" ? mark(up, money[b.market]) : "Not filled yet", t.status === "open" ? "before costs" : "", true)], [...plan(b), ["", button(t.status === "open" ? "Close at current price" : "Cancel", async () => { await send(`/api/paper/${t.id}/close`); await draw(); })]]); })) : [el("p", {}, "No open paper trades."), muted("Open a chart, choose Risk, then “Enter now” or “Wait for the entry price”."), link("Open a chart", "#/chart")], now.length > 0 && muted("Stops and targets are checked each time a candle closes.")),
      box("Journal", ended.length > 0 && el("div", { className: "tiles" }, tile("Closed trades", fmt(ended.length)), tile("Win rate", `${((100 * rs.filter((r) => r > 0).length) / rs.length).toFixed(0)}%`, rs.length < 30 ? "too few to judge" : null), tile("Average", rText(rs.reduce((a, b) => a + b, 0) / rs.length), "after costs")), old.length ? el("ul", { className: "rows" }, old.map((t) => row(`p${t.id}`, [name(t), cell(when(t.body.closed_at, { dateStyle: "medium" }), "", true), cell(t.status === "closed" ? mark(t.body.pnl, money[t.body.market]) : t.status === "expired" ? "Never filled" : "Cancelled", t.status === "closed" ? rText(t.body.r) : "", true)], [...plan(t.body), ["Lesson", learn(t)]]))) : muted("Finished trades appear here with your notes.")));
  }
  await draw(); return every(4000, () => draw().catch(() => {}));
}

export async function settings(place) {
  const st = await status(true), c = st.choices, save = async (x, text = "Saved.") => { await send("/api/settings", x); await status(true); toast(text); };
  const has = (k) => (st.keys[k] ? el("b", {}, "✓ Connected") : el("span", { className: "muted" }, "Not set")), num = (v) => el("input", { type: "number", step: "any", value: v }), tick = (text, on, act) => { const i = el("input", { type: "checkbox", checked: on, onchange: () => Promise.resolve(act(i.checked)).catch((e) => { i.checked = !i.checked; toast(e.message, true); }) }); return el("label", { className: "tick" }, i, text); };
  const alerts = el("div", {}), look = (k, v) => { keep.set(k, v); document.documentElement.dataset[k === "look" ? "theme" : "colours"] = v; };
  async function listAlerts() { const a = (await load("/api/alerts")).filter((x) => x.active); fill(alerts, a.length ? el("ul", {}, a.map((x) => el("li", {}, `${short(x.symbol)} ${x.side} ${price(x.price)} `, button("Remove", async () => { await send(`/api/alerts/${x.id}/remove`); await listAlerts(); })))) : muted("No price alerts. Set one from the Alert button on a chart.")); }
  const market = select(Object.entries(MARKETS), "crypto"), sym = el("input", { placeholder: "Such as XRPUSDT, AAPL or TCS" }), watch = el("div", {});
  function listWatch() { fill(watch, el("ul", {}, c.watch.map(([m, x], i) => el("li", {}, `${short(x)} · ${MARKETS[m]} `, button("Remove", async () => { c.watch.splice(i, 1); await save({ watch: c.watch }); listWatch(); }))))); }
  const cost = Object.fromEntries(Object.keys(MARKETS).map((m) => [m, num(c.cost[m])])), acc = Object.fromEntries(Object.keys(MARKETS).map((m) => [m, num(c.account[m])])), lev = num(c.leverage), mmr = num(c.mmr);
  const groups = {}; for (const p of st.params) (groups[p.name.split(".")[0]] ||= []).push(p);
  const inputs = Object.fromEntries(st.params.map((p) => [p.name, num(p.value)])), title = { atr: "Candle size (ATR)", swing: "Swings", trend: "Trend", structure: "Structure", sr: "Support and resistance", ob: "Order blocks", liq: "Liquidity", fvg: "Fair value gaps", momentum: "Momentum", volume: "Volume", volatility: "Volatility", weights: "Score weights", crypto: "Funding", setup: "Setups, stops and targets", gate: "NO TRADE checks", backtest: "Backtest", risk: "Risk" };
  fill(place, top("Settings"),
    box("Connections", muted("Connect CoinSwitch on its own screen. The other keys go in the file named .env, as README.md shows. Restart is not needed."), table(["Service", "Status", "What it gives you", "Names in .env"], [["CoinSwitch", has("COINSWITCH_API_KEY"), "Your portfolio, read only", el("code", {}, "COINSWITCH_API_KEY, COINSWITCH_SECRET_KEY")], ["Upstox", has("UPSTOX_TOKEN"), "Indian shares and indices. Use the read-only Analytics Token", el("code", {}, "UPSTOX_TOKEN")], ["Alpaca", has("ALPACA_KEY"), "US shares and ETFs, 15 minutes old", el("code", {}, "ALPACA_KEY, ALPACA_SECRET")], ["Telegram", has("TELEGRAM_BOT_TOKEN"), "Alerts on your phone", el("code", {}, "TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID")], ["Claude", has("ANTHROPIC_API_KEY"), "Optional AI wording. Paid by use", el("code", {}, "ANTHROPIC_API_KEY")]]),
      el("div", { className: "fields" }, field("Crypto prices from", select([["binance", "Binance futures"], ["binance-spot", "Binance spot (no funding data)"], ["okx", "OKX futures"]], c.crypto_source, (v) => save({ crypto_source: v }, "Source changed.")), "OKX lists India as restricted. Use only a source that serves your country."))),
    box("Alerts", el("div", { className: "actions" }, button("Allow browser alerts", async () => { if (!("Notification" in globalThis)) throw new Error("This browser has no notifications."); const p = await Notification.requestPermission(); toast(p === "granted" ? "Browser alerts are on while the app is running." : "Browser alerts are blocked. Allow them in the browser's site settings."); }), button("Send a Telegram test", async () => { await send("/api/telegram-test"); toast("Test sent."); })), tick("Send alerts to Telegram", c.telegram, (v) => save({ telegram: v })), el("h3", {}, "Price alerts"), alerts),
    box("Watchlist", watch, el("div", { className: "fields" }, field("Market", market), field("Symbol", sym, "Other Indian shares: NSE_EQ| and the ISIN"), button("Add", async () => { if (!sym.value.trim()) throw new Error("Type a symbol first."); c.watch.push([market.value, sym.value.trim()]); try { await save({ watch: c.watch }); } catch (e) { c.watch.pop(); throw e; } sym.value = ""; c.watch = (await status(true)).choices.watch; listWatch(); })), el("h3", {}, "Timeframes to scan"), el("div", { className: "actions" }, st.timeframes.map((t) => tick(t, c.scan.includes(t), (on) => { c.scan = on ? [...c.scan, t] : c.scan.filter((x) => x !== t); return save({ scan: c.scan }); })))),
    box("Account and costs", muted("Used for position size, paper trades and backtests. Costs are fees plus slippage for each side, in percent. They are estimates: check your broker's current charges."), el("div", { className: "fields" }, Object.entries(MARKETS).flatMap(([m, n]) => [field(`${n} account`, acc[m]), field(`${n} cost per side %`, cost[m])]), field("Default leverage, crypto", lev), field("Maintenance margin %", mmr, "Look it up for your position size")), button("Save", () => save({ account: Object.fromEntries(Object.entries(acc).map(([m, i]) => [m, +i.value])), cost: Object.fromEntries(Object.entries(cost).map(([m, i]) => [m, +i.value])), leverage: +lev.value, mmr: +mmr.value }), { className: "main" })),
    box("Look", el("div", { className: "fields" }, field("Theme", select([["dark", "Dark"], ["light", "Light"]], keep.get("look", "dark"), (v) => look("look", v))), field("Up and down colours", select([["blue", "Blue and orange"], ["green", "Green and red"]], keep.get("colours", "blue"), (v) => look("colours", v))))),
    st.hosted && box("Sign-in", (() => {
      const out = el("div", { className: "actions" }, button("Sign out", async () => { await send("/api/logout"); location.reload(); }));
      if (st.platform) return [muted("You are signed in as ", el("b", {}, st.user), ". To change the ID or password, edit APP_USER and APP_PASSWORD in your hosting platform's environment settings."), out];
      const user = el("input", { value: st.user, autocomplete: "username", autocapitalize: "none", spellcheck: false }), old = el("input", { type: "password", autocomplete: "current-password" }), fresh = el("input", { type: "password", autocomplete: "new-password" });
      return [el("div", { className: "fields" }, field("ID", user), field("New password", fresh, "12 characters or more. Leave empty to keep it"), field("Current password", old), button("Save sign-in", async () => { await send("/api/password", { user: user.value, old: old.value, new: fresh.value }); old.value = fresh.value = ""; toast("Saved. Other devices were signed out."); })), out];
    })()),
    st.platform && note("Free hosting forgets what is saved here when it restarts: watchlist, paper trades, alerts and keys typed into the app. Put your CoinSwitch keys in the platform's environment settings, where they stay."),
    box("AI wording", muted("Off: the explanation is written by fixed rules. On: Claude words the same facts, and any text with a number that is not in the facts is thrown away. The facts are sent to Anthropic, which keeps them for 30 days. It stays off for Binance prices, because Binance's data terms do not allow that."), tick("Use Claude to word explanations", c.ai, (v) => { if (v && !st.keys.ANTHROPIC_API_KEY) throw new Error("Add ANTHROPIC_API_KEY to the .env file first."); return save({ ai: v }); })),
    box("Rules", muted(`App version ${st.version}. Rules version ${st.rules}. Every value can be changed. Changing them until a backtest looks good usually makes the future worse, not better.`), Object.entries(groups).map(([g, list]) => el("details", {}, el("summary", {}, title[g] || g), el("div", { className: "fields" }, list.map((p) => field(p.label, inputs[p.name], `${p.min} to ${p.max}. Default ${p.default}`))))), el("div", { className: "actions" }, button("Save rules", () => save({ params: Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, +i.value])) }, "Rules saved. New signals use them. Old signals stay as they were."), { className: "main" }), button("Back to defaults", async () => { await save({ params: {} }, "Defaults restored."); dispatchEvent(new Event("restyle")); }))),
    Object.values(st.markets).some((m) => !m.calendar_ok) ? note("The holiday table does not cover this year yet. Update config/markets.json.") : "");
  listWatch(); await listAlerts();
}
