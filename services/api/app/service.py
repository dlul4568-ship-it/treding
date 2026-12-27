"""Analyses markets, watches them in the background, logs signals once and follows their results."""
import asyncio
import hashlib
import json
import time
from collections import OrderedDict

import httpx

from . import backtest, hours, patterns, strategy
from .config import DEFAULTS, HIGHER, RULES, TIMEFRAMES, key
from .engine import C, H, L, SETUP_NAMES, T, X, Engine, Trade, trend_at, trend_line
from .feed import Feed
from .lean import lean
from .sources import SourceError
from .store import DONE, Store



def near(zones, price, n):
    """The closest few on each side, so the chart stays readable."""
    up = sorted((z for z in zones if z["lo"] > price), key=lambda z: z["lo"])[:n]
    down = sorted((z for z in zones if z["lo"] <= price), key=lambda z: -z["hi"])[:n]
    return up + down


class Service:
    def __init__(self, store: Store | None = None, feed: Feed | None = None):
        self.store = store or Store()
        self.said = ""
        self.studies, self.tests, self.count = OrderedDict(), OrderedDict(), 0
        self.feed = feed or Feed(self.store.choices()["crypto_source"])
        self.memory, self.latest, self.jobs, self.problem = {}, {}, {}, ""
        self.task = None

    # ---------- settings ----------

    def choices(self):
        return self.store.choices()

    def params(self):
        return {**DEFAULTS, **self.choices()["params"]}

    def rules_id(self):
        return RULES["rules_version"] + "-" + hashlib.sha256(json.dumps(self.params(), sort_keys=True).encode()).hexdigest()[:8]

    # ---------- one analysis ----------

    async def analyse(self, market, symbol, tf, demo=False):
        closed, forming, asked = await self.feed.series(market, symbol, tf, demo)
        if not closed:
            raise SourceError("empty", "No finished candles yet.")
        a, params, picks = self.feed.adapter(market, demo), self.params(), self.choices()
        cost = picks["cost"][market]
        memo = (a.name, market, symbol, tf, closed[-1][T], closed[0][T], self.rules_id(), cost)
        kept = self.memory.get(memo[:4])
        if not kept or kept["memo"] != memo:
            higher = []
            for h in HIGHER[tf]:
                higher.append((await self.feed.series(market, symbol, h, demo, max_age=30))[0] if h else None)
            funding, oi = [], None
            if market == "crypto":
                try:
                    funding = await self.feed.funding(market, symbol, params["crypto.funding_window_days"], demo)
                    oi = await self.feed.open_interest(market, symbol, demo)
                except SourceError:
                    pass                                    # shown as "not available"
            if self.feed.adapter(market, demo) is not a:         # the source changed on the way: never mix two sources in one chart
                return await self.analyse(market, symbol, tf, demo)
            kept = await asyncio.to_thread(self._study, market, symbol, tf, closed, higher, funding, oi, a, params, cost)
            kept["memo"] = memo
            self.memory[memo[:4]] = kept
        out = dict(kept["view"])
        label, why = self.feed.label(market, tf, closed[-1][X], asked, demo)
        price = (forming or closed[-1])[C]
        out |= {"label": label, "label_why": why, "price": price, "forming": forming, "asked": asked, "hours": hours.state(market, time.time())["text"]}
        out["decision"] = self._decide(kept, market, symbol, tf, closed, label, a, params, cost, demo)
        out["similar"] = None if demo else self.similar(out["decision"], market, symbol, tf, a.name)
        return out

    def _study(self, market, symbol, tf, closed, higher, funding, oi, a, params, cost):
        whole = tf in ("1D", "1W")
        e = Engine(params, a.has_volume(symbol), None if whole else lambda t: hours.day_of(market, t), None if whole else lambda t: hours.week_of(market, t))
        vwap, bands, day, pv, vol = [], [], None, 0.0, 0.0
        for n, c in enumerate(closed):
            e.step(c)
            today = hours.day_of(market, c[T])
            if today != day:
                day, pv, vol = today, 0.0, 0.0
            pv, vol = pv + (c[H] + c[L] + c[C]) / 3 * c[5], vol + c[5]
            vwap.append(pv / vol if vol and a.has_volume(symbol) and not whole else None)
            if n >= 19:
                last = [x[C] for x in closed[n - 19:n + 1]]
                mid = sum(last) / 20
                sd = (sum((x - mid) ** 2 for x in last) / 20) ** 0.5
                bands.append((mid - 2 * sd, mid + 2 * sd))
            else:
                bands.append((None, None))
        lines = [trend_line(h, params) if h is not None else None for h in higher]
        levels = [trend_at(x, closed[-1][X]) for x in lines]
        crowd = backtest.funding_side(funding, closed[-1][X], params["crypto.funding_window_days"], params["crypto.funding_extreme_pct"], len(funding)) if funding else None
        i, price = len(closed) - 1, closed[-1][C]

        def at(n):
            return closed[n][T]
        zones = [{"lo": z["lo"], "hi": z["hi"], "from": at(z["i"]), "side": z["side"], "touches": z["touches"], "strength": e.strength(z, i)} for z in e.zones if z["touches"] >= params["sr.min_touches"]]
        blocks = [{"lo": b["lo"], "hi": b["hi"], "from": at(b["i"]), "side": d, "state": b["state"]} for d in (1, -1) for b in e.blocks[d]]
        gaps = [{"lo": g["lo"], "hi": g["hi"], "from": at(g["i"]), "side": d, "state": g["state"], "session": g["session"]} for d in (1, -1) for g in e.gaps[d]]
        levels_out = [{"lo": v["price"], "hi": v["price"], "price": v["price"], "kind": k, "from": at(v["i"]), "source": v["source"]} for k in "HL" for v in e.levels[k]]
        band = params["liq.band_atr"] * e.atr[-1]
        view = {
            "market": market, "symbol": symbol, "tf": tf, "source": a.name, "candles": [c[:7] for c in closed], "now": self.feed.web.now(), "rules": self.rules_id(), "cost": cost, "has_volume": a.has_volume(symbol),
            "lines": {"ema_fast": e.fast, "ema_slow": e.slow, "vwap": vwap, "bb_low": [b[0] for b in bands], "bb_high": [b[1] for b in bands], "rsi": e.rsi, "macd": e.macd, "macd_signal": e.macd_sig, "macd_hist": e.hist, "atr": e.atr},
            "zones": near([z for z in zones if z["strength"] >= 20], price, 4), "blocks": near(blocks, price, 3), "gaps": near(gaps, price, 3), "liquidity": near(levels_out, price, 4), "band": band,
            "equals": [{"price": q["price"], "from": at(q["i"]), "to": at(q["i2"]), "kind": q["kind"], "state": q["state"]} for q in e.equals[-8:]],
            "sweeps": [{"time": at(s["at"]), "from": at(s["i"]), "price": s["price"], "kind": s["kind"]} for s in e.sweeps if s["major"]][-8:],
            "events": [{"time": at(v["at"]), "from": at(v["i"]), "kind": v["kind"], "side": v["side"], "price": v["price"]} for v in e.events[-12:]],
            "trends": [(tf, e.trend[-1])] + [(h, None if t == "none" else t) for h, t in zip(HIGHER[tf], levels) if h], "rsi": e.rsi[-1], "atr": e.atr[-1], "atr_pct": e.atr_pct[-1],
            "funding": funding[-1][1] if funding else None, "oi": None, "pattern": None,
        }
        shape = patterns.find(closed, e.atr, params)
        if shape:
            view["pattern"] = {**shape, "from": at(shape["from"]), "lines": [{"from": at(x), "to": at(y), "a": v, "b": w} for x, y, v, w in shape["lines"]]}
        if oi and oi["before"]:
            change = 100 * (oi["now"] / oi["before"] - 1)
            old = next((c[C] for c in reversed(closed) if c[X] <= closed[-1][X] - oi["hours"] * 3600), closed[0][C])
            rising = price > old
            view["oi"] = {**oi, "change": change, "text": f"{'up' if change > 0 else 'down'} {abs(change):.1f}% in {oi['hours']} hours while price {'rose' if rising else 'fell'}: {'new positions are being opened' if change > 0 else 'positions are being closed'}"}
        return {"engine": e, "levels": levels, "crowd": crowd, "view": view}

    def _decide(self, kept, market, symbol, tf, closed, label, a, params, cost, demo):
        step, e, out = TIMEFRAMES[tf], kept["engine"], []
        if label == "STALE":
            out.append(("Stale data", "The newest prices are too old to trust."))
        recent = closed[-50:]
        broken = [1 for x, y in zip(recent, recent[1:]) if y[T] > x[X] + 1]
        if broken:
            out.append(("Stale data", "Candles are missing in the last 50."))
        if a.delay > params["gate.max_delay_tf"] * step:
            out.append(("Delayed data", f"A {a.delay // 60}-minute delay is too long for this timeframe. Use 1h or higher."))
        d = e.decide(kept["levels"], cost, kept["crowd"], out)
        d["lean"] = lean(d["scores"], market, tf)
        if d["setup"] and not demo and d["decision"] != "NO TRADE":
            mine = self.signal_name(a.name, market, symbol, tf, d)
            if any(s["side"] == d["side"] and s["name"] != mine for s in self.open_signals(market, symbol, tf)):
                d["fails"].append(("Already open", "An earlier signal in this direction is still running."))
                d["decision"] = "NO TRADE"
        return d

    @staticmethod
    def signal_name(source, market, symbol, tf, d):
        return f"{source}|{market}|{symbol}|{tf}|{int(d['time'])}|{d['side']}"

    def open_signals(self, market=None, symbol=None, tf=None):
        return [s for s in self.store.signals(500) if not s["done"] and (market is None or (s["market"], s["symbol"], s["tf"]) == (market, symbol, tf))]

    def similar(self, d, market, symbol, tf, source):
        """Past out-of-sample trades with the same setup, direction, market, timeframe and score band."""
        if not d["setup"]:
            return None
        band = 85 if d["score"] >= 85 else 75 if d["score"] >= 75 else 65
        rows = self.store.rows("SELECT r, at AS exit FROM run_trades WHERE part='test' AND market=? AND tf=? AND setup=? AND side=? AND score>=? AND score<? AND run IN (SELECT MAX(id) FROM runs GROUP BY name)",
                               market, tf, d["setup"], d["side"], band, {65: 75, 75: 85, 85: 101}[band])
        tested = bool(self.store.rows("SELECT 1 FROM runs WHERE name=?", f"{source}|{market}|{symbol}|{tf}"))
        s = {k: v for k, v in backtest.stats(rows).items() if k != "curve"}
        return {**s, "band": f"{band}+" if band == 85 else f"{band} to {band + 9}", "tested": tested, "enough": s["trades"] >= self.params()["backtest.min_trades_show"]}

    # ---------- background watcher ----------

    async def watch(self):
        beat = self.store.rows("SELECT body FROM settings WHERE name='_beat'")
        if beat and time.time() - json.loads(beat[0]["body"]) > 180:
            self.store.run("INSERT INTO gaps(begin,finish) VALUES(?,?)", json.loads(beat[0]["body"]), time.time())
        while True:
            try:
                await self.round()
                self.problem = ""
                self._say()
            except asyncio.CancelledError:
                raise
            except Exception as e:                          # one bad round must not stop the watcher
                self.problem = f"{type(e).__name__}: {e}"
            self.store.choose("_beat", time.time())
            await asyncio.sleep(4 if any(r.get("code") == "waiting" for r in self.latest.values()) else 10)

    def _say(self):
        """One line in the server's log whenever the state of the data changes. It holds nothing private."""
        good, bad = [r for r in self.latest.values() if not r.get("error")], [r for r in self.latest.values() if r.get("error")]
        crypto = [r for r in good if r["market"] == "crypto"]
        text = f"Charts ready: {len(good)}, {', '.join(sorted({r['label'] + ' from ' + r['source'] for r in good})) or 'none'}. Funding data: {'yes' if any(r['funding'] for r in crypto) else 'no'}. Problems: {', '.join(sorted({r['market'] + ' ' + r['tf'] + ' ' + r['code'] + ' ' + r['error'][-12:] for r in bad})) or 'none'}."
        if text != self.said:
            self.said = text
            print(text, flush=True)

    async def round(self):
        picks, now = self.choices(), self.feed.web.now()
        for market, symbol in picks["watch"]:
            for tf in picks["scan"]:
                old, k = self.latest.get((market, symbol, tf)), (market, symbol, tf)
                if old and old.get("error") and now - old["checked"] < (4 if old["code"] == "waiting" and self.feed.web.device.here() else 60):
                    continue
                if old and not old.get("error") and old["source"] == self.feed.adapter(market).name:
                    wait = old["time"] + TIMEFRAMES[tf] + self.feed.adapter(market).delay + 3
                    if now < wait or (now - old["checked"] < (30 if hours.state(market, now)["open"] else 900)):
                        continue
                try:
                    a = await self.analyse(market, symbol, tf)
                except SourceError as e:
                    self.latest[k] = {"market": market, "symbol": symbol, "tf": tf, "error": e.message, "code": e.code, "checked": self.feed.web.now()}
                    if e.code in ("blocked", "refused", "unreachable", "too_many", "waiting"):
                        break
                    continue
                d = a["decision"]
                self.latest[k] = {"market": market, "symbol": symbol, "tf": tf, "price": a["price"], "label": a["label"], "source": a["source"], "time": d["time"], "decision": d["decision"], "side": d["side"], "setup": d["setup"],
                                  "score": d["score"], "scores": d["scores"], "lean": {k: d["lean"][k] for k in ("side", "kind")}, "trends": a["trends"], "why": d["fails"][0] if d["fails"] else None, "plan": d["plan"], "checked": self.feed.web.now(), "funding": a["funding"] is not None,
                                  "was": self._was(a["candles"], now), "spark": [c[C] for c in a["candles"][-40:]]}
                await self.log(a)
        await self.follow()
        await self.price_alerts()

    @staticmethod
    def _was(candles, now):
        """The price a day ago, so the page can show the change against the live price."""
        return next((c[C] for c in reversed(candles) if c[T] <= now - 86400), None)

    async def log(self, a):
        """Written once, right after the candle closes. If the app was off at that moment, the signal is never added later."""
        d = a["decision"]
        late = self.feed.web.now() - d["time"] - self.feed.adapter(a["market"]).delay
        if d["decision"] == "NO TRADE" or a["label"] in ("DEMO", "STALE") or late > max(120, TIMEFRAMES[a["tf"]] / 4):
            return
        body = {k: a[k] for k in ("market", "symbol", "tf", "source", "label", "rules", "cost")} | {k: d[k] for k in ("side", "decision", "setup", "score", "scores", "parts", "plan", "time")}
        body["changed_settings"] = self.choices()["params"]
        if self.store.add_signal(self.signal_name(a["source"], a["market"], a["symbol"], a["tf"], d), body):
            p = d["plan"]
            await self.tell(f"{d['decision']} {a['symbol']} {a['tf']}", f"{SETUP_NAMES[d['setup']]}, score {d['score']:.0f} of 100 (not a chance of winning). Entry {p['entry']:.6g}, stop {p['stop']:.6g}, target {p['t1']:.6g}. Data: {a['label']}.",
                            f"#/chart/{a['market']}/{a['symbol']}/{a['tf']}")

    async def tell(self, title, text, link=""):
        self.store.notice(title, text, link)
        if self.choices()["telegram"]:
            await self.telegram(f"{title}\n{text}")

    async def telegram(self, text):
        token, chat = key("TELEGRAM_BOT_TOKEN"), key("TELEGRAM_CHAT_ID")
        if not (token and chat):
            return "Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to the .env file first."
        try:
            r = await self.feed.web.http.get(f"https://api.telegram.org/bot{token}/sendMessage", params={"chat_id": chat, "text": text})
            return "" if r.status_code == 200 else f"Telegram refused the message (HTTP {r.status_code}). Check the token and chat ID."
        except httpx.HTTPError:
            return "Telegram could not be reached."

    # ---------- following signals ----------

    async def _candles_after(self, market, symbol, tf, since):
        """Closed candles from `since`, and the changes of character that could cancel a waiting trade."""
        closed, _, _ = await self.feed.series(market, symbol, tf)
        kept = self.memory.get((self.feed.adapter(market).name, market, symbol, tf))
        if closed[0][T] > since or not kept or kept["memo"][4] != closed[-1][T]:
            if closed[0][T] > since:
                closed = await self.feed.history(market, symbol, tf, (time.time() - since) / 86400 + 400 * TIMEFRAMES[tf] / 86400 * (6 if market != "crypto" else 1))
            e = Engine(self.params(), light=True)
            for c in closed:
                e.step(c)
        else:
            e = kept["engine"]
        turns = {(closed[v["at"]][T], v["side"]) for v in e.events if v["kind"] == "CHoCH" and v["at"] < len(closed)}
        return [c for c in closed if c[T] >= since], turns

    async def follow(self):
        for s in self.open_signals():
            if s["source"] != self.feed.adapter(s["market"]).name:
                continue                                    # results must come from the same source as the signal
            try:
                candles, turns = await self._candles_after(s["market"], s["symbol"], s["tf"], s["time"])
                funding = await self.feed.funding(s["market"], s["symbol"], 90) if s["market"] == "crypto" else []
            except SourceError:
                continue
            t = Trade(s["plan"], {**DEFAULTS, **s["changed_settings"]}, s["cost"], funding)
            for c in candles:
                t.step(c, (c[T], -s["side"]) in turns)
            seen = {e["event"] for e in s["events"]}
            for when, what, price in t.events:
                if what not in seen:
                    final = what in DONE
                    self.store.run("INSERT OR IGNORE INTO signal_events(signal,at,event,price,r) VALUES(?,?,?,?,?)", s["id"], when, what, price, t.r if final and t.status == "closed" else None)
                    await self.tell(f"{s['symbol']} {s['tf']}: {what}", f"The {s['decision']} signal: {what} at {price:.6g}." + (f" Result {t.r:+.2f}R after costs." if final and t.status == "closed" else ""), "#/signals")

    async def price_alerts(self):
        for a in self.store.rows("SELECT * FROM alerts WHERE active=1"):
            try:
                closed, forming, _ = await self.feed.series(a["market"], a["symbol"], "15m", max_age=8)
            except SourceError:
                continue
            c = forming or closed[-1]
            if (a["side"] == "above" and c[C] >= a["price"]) or (a["side"] == "below" and c[C] <= a["price"]):
                self.store.run("UPDATE alerts SET active=0 WHERE id=?", a["id"])
                await self.tell(f"{a['symbol']} is {a['side']} {a['price']:g}", f"Price is {c[C]:g}.", f"#/chart/{a['market']}/{a['symbol']}/1h")

    # ---------- backtest ----------

    def start_backtest(self, market, symbol, tf):
        name = f"{self.feed.adapter(market).name}|{market}|{symbol}|{tf}"
        job = self.jobs.get(name)
        if not job or job["state"] != "running":
            self.jobs[name] = {"state": "running", "text": "Downloading history…", "since": time.time()}
            self.jobs[name]["task"] = asyncio.create_task(self._backtest(name, market, symbol, tf))
        return name

    async def _backtest(self, name, market, symbol, tf):
        job, p, picks = self.jobs[name], self.params(), self.choices()
        try:
            days = backtest.DAYS[tf]
            candles = await self.feed.history(market, symbol, tf, days)
            if len(candles) < p["gate.warmup"] + 100:
                raise SourceError("short", f"Only {len(candles)} candles are available. At least {p['gate.warmup'] + 100} are needed.")
            higher = []
            for h in HIGHER[tf]:
                higher.append(await self.feed.history(market, symbol, h, days + 150 * TIMEFRAMES[h] / 86400 * (1 if market == "crypto" else 6 if h in ("1h", "4h", "15m") else 1.5)) if h else None)
            funding = await self.feed.funding(market, symbol, days) if market == "crypto" else []
            job["text"] = f"Testing {len(candles):,} candles…"
            if self.feed.adapter(market).name != name.split("|")[0]:
                raise SourceError("changed", "The price source changed during the test. Please run it again.")
            r = await asyncio.to_thread(backtest.report, market, symbol, tf, candles, higher, p, picks["cost"][market], funding, self.feed.adapter(market).has_volume(symbol), RULES["walk_forward_days"][tf])
            looks = len(self.store.rows("SELECT 1 FROM runs WHERE name=?", name)) + 1
            r |= {"source": self.feed.adapter(market).name, "rules": self.rules_id(), "looks": looks, "at": time.time()}
            run = self.store.run("INSERT INTO runs(name,at,body) VALUES(?,?,?)", name, time.time(), json.dumps(r))
            for t in r["trades"]:
                self.store.run("INSERT INTO run_trades VALUES(?,?,?,?,?,?,?,?,?,?)", run, market, symbol, tf, t["setup"], t["side"], t["score"], t["part"], t["at"], t["r"])
            job |= {"state": "done", "text": ""}
        except SourceError as e:
            job |= {"state": "failed", "text": e.message}
        except Exception as e:
            job |= {"state": "failed", "text": f"The test stopped because of a problem in the app ({type(e).__name__})."}

    # ---------- your own strategy ----------

    def start_test(self, plan, symbols, tf, tries):
        plan = strategy.tidy(plan)
        if tf not in strategy.DAYS:
            raise ValueError(f"Strategies can be tested on {', '.join(strategy.DAYS)}.")
        if any(t["state"] == "running" for t in self.tests.values()):
            raise ValueError("A test is already running. Wait until it is done.")
        self.count += 1
        number = f"{int(time.time())}-{self.count}"
        job = self.tests[number] = {"state": "running", "text": "Starting…", "result": None}
        while len(self.tests) > 4:
            self.tests.popitem(last=False)
        job["task"] = asyncio.create_task(self._test(job, plan, symbols, tf, tries))
        return number

    async def _studied(self, job, symbol, tf, params):
        """The slow part, kept for a few hours: changing a rule then takes a moment, not a minute."""
        k = (self.feed.adapter("crypto").name, symbol, tf, self.rules_id())
        kept = self.studies.get(k)
        if kept and time.time() - kept[0] < 3 * 3600:
            self.studies.move_to_end(k)
            return kept[1], kept[2]
        days, h = strategy.DAYS[tf], HIGHER[tf][0]
        job["text"] = f"{symbol}: downloading history…"
        candles = await self.feed.history("crypto", symbol, tf, days)
        if len(candles) < params["gate.warmup"] + 200:
            raise SourceError("short", f"{symbol} has only {len(candles)} candles on {tf}. Choose another timeframe or coin.")
        higher = await self.feed.history("crypto", symbol, h, days + 150 * TIMEFRAMES[h] / 86400) if h else None
        funding = await self.feed.funding("crypto", symbol, days)
        if self.feed.adapter("crypto").name != k[0]:
            raise SourceError("changed", "The price source changed during the test. Please run it again.")
        job["text"] = f"{symbol}: reading {len(candles):,} candles…"
        found = await asyncio.to_thread(strategy.study, candles, higher, params)
        self.studies[k] = (time.time(), found, funding)
        while len(self.studies) > 4:                        # keeps the memory of a small server free
            self.studies.popitem(last=False)
        return found, funding

    async def _test(self, job, plan, symbols, tf, tries):
        params = self.params()
        try:
            ready = {}
            for symbol in symbols:
                ready[symbol] = await self._studied(job, symbol, tf, params)
            job["text"] = "Replaying your rules…"
            r = await asyncio.to_thread(strategy.report, plan, ready, params, self.choices()["cost"]["crypto"], tf, tries)
            job |= {"state": "done", "text": "", "result": {**r, "source": self.feed.adapter("crypto").name}}
        except SourceError as e:
            job |= {"state": "failed", "text": e.message}
        except Exception as e:
            print(f"Strategy test failed: {type(e).__name__}: {e}", flush=True)
            job |= {"state": "failed", "text": f"The test stopped because of a problem in the app ({type(e).__name__})."}
