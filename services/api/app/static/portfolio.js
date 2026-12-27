/* Your CoinSwitch account: read only. */
import { el, fill, load, send, status, toast, field, inr, usdt, qty, pct, fmt, priceDigits, result, mark, tile, note, row, cell, NA, price, shares, badge, busy, button, trend, link, muted, problem } from "/static/core.js";
let again = () => {}, last = null, sum = null, demo = false, main = null, views = {};

/* What the rules say about a coin you hold. */
function says(symbol) {
  const v = views[symbol];
  return v && !v.error ? el("span", {}, trend(v.trends[0][1]), ` on ${v.tf}, ${v.decision} `, link("Open chart", `#/chart/crypto/${symbol}/${v.tf}`, "")) : link("Analyse this coin", `#/chart/crypto/${symbol}/1h`, "");
}

/* Everything together, in rupees. */
function whole(o) {
  if (!o) return el("section", { className: "result" }, el("h2", {}, "Overall profit or loss"), busy("Adding up your coins, orders and futures. The first time can take up to a minute…"));
  if (!o.ok) return el("section", {}, el("h2", {}, "Overall profit or loss"), note(o.message || "It could not be worked out right now. The parts below still show what could be read."));
  const total = result(o.total, inr), P = o.parts, names = { held: "coins you hold", sold: "coins you sold", open: "open futures", closed: "closed futures" };
  const out = el("section", { className: `result ${total.cls}` }, el("h2", {}, "Overall profit or loss"), el("div", { className: `hero ${total.cls}` }, el("span", { className: "mark" }, total.text)),
    el("div", { className: "tiles" }, tile("Coins you hold", mark(P.held, inr)), tile("Coins you sold", o.sold.ok && o.sold.coins.length ? mark(P.sold, inr) : o.sold.ok ? "None counted" : NA, "before fees"),
      tile("Open futures", mark(P.open, inr)), tile(`Closed futures, ${o.days} days`, mark(P.closed, inr), "after trading fees")),
    muted(`${o.rate ? `Futures are changed to rupees at CoinSwitch's price of ${inr(o.rate)} for 1 USDT. ` : ""}Not included: selling fees, TDS, income tax, funding payments, and futures closed more than ${o.days} days ago.`));
  if (o.missing.length) out.append(note(`This total is incomplete. Missing: ${o.missing.map((k) => names[k]).join(", ")}.${!o.rate ? " The USDT price in rupees could not be read." : ""}`));
  if (o.sold.ok && o.sold.left_out.length) out.append(note(`Sales not counted: ${o.sold.left_out.join(", ")}. CoinSwitch's order list does not match what you hold, so part of the history is missing (it stops at 500 orders), or the coin was traded in USDT.`));
  if (o.closed.ok && o.closed.approximate.length) out.append(note(`Approximate: ${o.closed.approximate.join(", ")}. These trades began before the ${o.days} days shown, so CoinSwitch's own result is used for them.`));
  const lines = [...(o.sold.ok ? o.sold.coins.map((c) => row(`sold-${c.currency}`, [cell(c.currency, "sold"), cell(qty(c.sold), "quantity", true), cell(mark(c.pnl, inr), "", true)], [["How", "Money received from sales minus what those coins cost, before fees"]])) : []),
    ...(o.closed.ok ? o.closed.symbols.map((r) => row(`shut-${r.symbol}`, [cell(r.symbol, "futures"), cell(fmt(r.fills), r.fills === 1 ? "fill" : "fills", true), cell(mark(r.pnl, usdt), "after fees", true)], [["Trading fees", usdt(r.fees, 4)], ["How", r.exact ? "Worked out from your own fills" : "CoinSwitch's result minus fees"]])) : [])];
  if (lines.length) out.append(el("details", {}, el("summary", {}, "Closed trades, one by one"), el("ul", { className: "rows" }, lines)));
  return out;
}

/* Orders still waiting to be filled. */
function orders(o) {
  if (!o) return "";
  if (!o.ok) return el("section", {}, el("h2", {}, "Open orders"), note(o.message));
  const cash = (x, v, d) => (x.currency === "INR" ? inr(v, d) : x.currency === "USDT" ? usdt(v, d) : `${price(v)} ${x.currency}`);
  return el("section", {}, el("h2", {}, `Open orders (${o.list.length})`), o.problem && note(o.problem),
    o.list.length ? el("ul", { className: "rows" }, o.list.map((x) => row(`order-${x.id}`,
      [cell(x.symbol, x.kind === "futures" ? "futures" : "coins"), cell(x.price ? cash(x, x.price, priceDigits(x.price)) : "Market price", "order price", true), cell(el("span", { className: "mark" }, x.side === "BUY" ? "▲ Buy" : "▼ Sell"), `${qty(x.quantity)}${+x.filled ? `, ${qty(x.filled)} filled` : ""}`, true)],
      [["Value", x.value ? cash(x, x.value) : NA], ["Filled so far", `${qty(x.filled)} of ${qty(x.quantity)}`], ["Type", `${x.type.toLowerCase()}${x.reduce_only ? ", only closes a position" : ""}`], ["Status", x.status.toLowerCase().replaceAll("_", " ")], ["Placed", x.placed ? new Date(x.placed).toLocaleString() : NA], ["Chart analysis", says(x.symbol.split("/")[0].replace(/USDT$/, "") + "USDT")]])))
      : muted("No open orders."), muted("Coins show limit orders. Futures show orders placed in the last 28 days. To change or cancel an order, use the CoinSwitch app."));
}

function spot(s) {
  if (!s.ok) return el("section", {}, el("h2", {}, "Coins"), note(s.message));
  const box = el("section", {},
    el("h2", {}, "Coins you hold"),
    !s.holdings.length && muted("You hold no coins at the moment."),
    el("div", { className: "tiles" }, s.holdings.length > 0 && tile("Profit or loss", mark(s.pnl, inr), s.pnl == null ? "no reliable buy price" : `${pct(s.pnl_pct)} of the money invested, buying fees included`), tile("Coins are worth", inr(s.value)), tile("You invested", inr(s.invested), s.left_out.length ? "known buy prices only" : null), tile("Rupee balance", inr(s.cash))), shares(s.holdings.map((h) => ({ name: h.currency, value: h.value }))));
  if (s.left_out.length) box.append(note(`Not counted in profit or loss: ${s.left_out.join(", ")}. Open the coin to see why.`));
  if (s.holdings.length) box.append(el("ul", { className: "rows" }, s.holdings.map((h) => row(`spot-${h.currency}`,
    [cell(h.currency, h.name), cell(inr(h.value), "value", true), cell(mark(h.pnl, inr), pct(h.pnl_pct), true)],
    [["Quantity", qty(h.quantity)], h.locked && ["In open orders", qty(h.locked)], ["Average buy price", inr(h.average_buy, priceDigits(h.average_buy))], ["CoinSwitch sell price", inr(h.price, priceDigits(h.price))],
      ["Invested, with fees", inr(h.invested)], h.buy_fees != null && ["Buying fees included", inr(h.buy_fees)], h.reason && ["Why no profit or loss", h.reason], h.delisted && ["Status", "Delisted. It can still be sold."], ["Chart analysis", says(`${h.currency}USDT`)]]))));
  return box;
}

function futures(f) {
  if (!f.ok) return el("section", {}, el("h2", {}, "Open positions"), note(f.message));
  const box = el("section", {}, el("h2", {}, `Open positions (${f.positions.length})`),
    el("div", { className: "tiles" }, tile("Profit or loss", f.positions.length ? mark(f.pnl, usdt) : f.missing ? NA : "None open"), tile("Futures wallet", usdt(f.wallet_total)), tile("Available", usdt(f.wallet_available))));
  if (f.missing) box.append(note("CoinSwitch shows money in use for a position but did not list it. Refresh in a moment, or check the CoinSwitch app."));
  if (f.unread?.length) box.append(note(`CoinSwitch sent ${f.unread.join(", ")} in a form this app cannot read yet. Press Check connection and send me the report.`));
  if (f.updating.length) box.append(note(`CoinSwitch is updating ${f.updating.join(", ")}. Refresh in a moment. ${f.updating.length === 1 ? "It is" : "They are"} not counted above.`));
  if (f.positions.length) box.append(el("ul", { className: "rows" }, f.positions.map((p) => row(`fut-${p.symbol}-${p.side}`,
    [cell(p.symbol, `${p.side === "LONG" ? "Long" : "Short"}, ${fmt(p.leverage)}×`), cell(usdt(p.mark, priceDigits(p.mark)), "mark price", true), cell(mark(p.pnl, usdt), p.pnl_pct == null ? "" : `${pct(p.pnl_pct)} of margin`, true)],
    [["Size", qty(p.size)], ["Entry price", usdt(p.entry, priceDigits(p.entry))], ["Margin", usdt(p.margin)], ["Liquidation price", usdt(p.liquidation, priceDigits(p.liquidation))],
      p.liquidation_distance_pct != null && ["Distance to liquidation", pct(p.liquidation_distance_pct)], p.reported_pnl != null && ["CoinSwitch reports", result(p.reported_pnl, usdt).text], ["Chart analysis", says(p.symbol)]]))));
  const odd = f.positions.filter((p) => p.reported_pnl != null).map((p) => p.symbol);
  if (odd.length) box.append(note(`For ${odd.join(", ")}, CoinSwitch reports a different result from its own entry and mark prices. This page shows the calculated one. Check it in the CoinSwitch app.`));
  return box;
}

/* The keys go to this app only, which keeps them in a private file. They are never shown again. */
function connect(d) {
  const api = el("input", { autocomplete: "off", spellcheck: false, placeholder: "64 characters" }), secret = el("input", { type: "password", autocomplete: "off", placeholder: "64 characters" });
  return el("section", {}, el("h2", {}, d.code === "not_connected" ? "Connect CoinSwitch" : "Connect again"), d.code !== "not_connected" && note(d.message),
    el("ol", {}, el("li", {}, "In CoinSwitch PRO, open Profile, then API Trading, and generate a key pair. Both keys are shown only once, and a new pair cancels the old one."), el("li", {}, "Paste both keys here.")),
    el("div", { className: "fields" }, field("API key", api), field("Secret key", secret)),
    el("div", { className: "actions" }, button("Connect", async () => { await send("/api/coinswitch-keys", { api_key: api.value, secret_key: secret.value }); api.value = secret.value = ""; await status(true); toast("Connected. Reading your account…"); await again(true); }, { className: "main" }), link("See an example", "#/portfolio/demo")),
    muted("The keys stay on the computer or server that runs this app. Treat them as able to trade, and never paste them into a chat."));
}

/* What CoinSwitch answers to each request. Names of fields only, so it is safe to send to someone who helps you. */
async function checkUp(place) {
  fill(place, el("section", {}, busy("Asking CoinSwitch for each part…")));
  const r = await load("/api/coinswitch-check"), empty = r.rows.length > 0 && r.rows.every((x) => x.ok) && !r.rows.some((x) => x.count && !["Futures wallet", "USDT price in rupees"].includes(x.name));
  const text = [`Trading Analyst ${r.version}`, r.message, r.pair === false ? "The two keys do not look like one pair." : "", ...r.rows.map((x) => `${x.name}: ${x.ok ? `ok, ${x.count} found` : `failed, HTTP ${x.status}, "${x.said}"`}\n  ${JSON.stringify(x.fields)}`)].filter(Boolean).join("\n");
  const copy = el("textarea", { rows: 8, readOnly: true, value: text });
  fill(place, el("section", {}, el("h2", {}, "Connection check"), r.message && note(r.message),
    el("ul", { className: "plain" }, r.rows.map((x) => el("li", {}, `${x.ok ? "✓" : "✕"} ${x.name}: `, x.ok ? `${x.count} found` : `CoinSwitch said "${x.said}"${x.status ? ` (HTTP ${x.status})` : ""}`))),
    empty && note("CoinSwitch accepted your key but says this account is empty. The API reads the CoinSwitch PRO account that made the key, so check that your coins and positions appear there."),
    r.pair === false && note("The API key and secret key do not look like one pair. Copy both again from the same place."),
    el("details", {}, el("summary", {}, "Report to send if something is missing"), muted("It holds field names and counts. It has no keys, amounts or prices."), copy, el("div", { className: "actions" }, button("Copy report", async () => { copy.select(); await navigator.clipboard?.writeText(text).catch(() => document.execCommand("copy")); toast("Copied."); }))),
    el("div", { className: "actions" }, button("Close", () => fill(place, )))));
}

const keysRefused = (d) => d.spot?.code === "refused" && d.futures?.code === "refused";
function draw() {
  if (!last) return;
  const refused = keysRefused(last);
  const connected = last.spot && !refused;
  fill(main, ...(connected ? [whole(sum), futures(last.futures), orders(last.orders), spot(last.spot)] : [connect(refused ? last.spot : last)]));
}

export async function show(place, parts) {
  main = el("div", {}); demo = parts[0] === "demo"; last = null; sum = null;
  const report = el("div", {}), head = el("span", {}, badge("Loading")), read = el("span", { className: "muted" });
  fill(place, el("header", { className: "bar" }, el("h1", {}, "CoinSwitch portfolio"), head, read, el("span", { className: "grow" }), !demo && button("Check connection", () => checkUp(report)), button("Refresh", () => refresh(true))),
    report,
    demo && el("p", { className: "demo-banner" }, "DEMO. These are made-up numbers, not your account. ", link("Leave the example", "#/portfolio", "")), main, muted("Read only. This app has no way to place, change or cancel an order."));
  main.append(busy("Reading your CoinSwitch account…"));
  async function refresh(fresh = false) {
    try {
      const [next, all] = await Promise.all([load("/api/portfolio" + (demo ? "?demo=true" : fresh === true ? "?fresh=true" : "")), load("/api/overview").catch(() => ({ rows: [] }))]);
      views = {};
      for (const v of all.rows) if (v.market === "crypto" && (!views[v.symbol] || v.tf === "4h")) views[v.symbol] = v;
      const at = (d) => new Date(d.read_at).toLocaleTimeString();
      if (next.label === "NO DATA" && last?.label === "LIVE" && !keysRefused(next)) { fill(head, badge("STALE")); read.textContent = `${next.spot.message} Showing ${at(last)}`; return; }
      last = next;
      fill(head, badge(last.label)); read.textContent = last.spot ? `Read at ${at(last)}` : "";
      draw();
      if (last.spot) load("/api/overall" + (demo ? "?demo=true" : "")).then((x) => { sum = x.ok || !sum?.ok ? x : sum; draw(); }).catch((e) => { sum ??= { ok: false, message: e.message }; draw(); });
    } catch (e) {
      fill(head, badge(last ? "STALE" : "NO DATA")); read.textContent = last ? `Showing ${new Date(last.read_at).toLocaleTimeString()}` : "";
      if (!last) fill(main, problem(e, refresh));
    }
  }
  again = refresh;
  await refresh();
  const timer = setInterval(() => { if (!document.hidden && last?.spot) refresh(); }, 30000);
  return () => clearInterval(timer);
}
