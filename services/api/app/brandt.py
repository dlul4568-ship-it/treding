"""A strategy inspired by classical chart trading: patterns, breakouts and small fixed risk.

It is NOT Peter Brandt's own strategy, and he has nothing to do with it. Classical parts: the chart patterns, a close beyond
the boundary, the measured move, one stop fixed before the entry, and a small risk on each trade. Added by this app: the exact
numbers, the score, the higher timeframes and every indicator.

Closed candles only. The live answer, the journal and the backtest all come from the same function: walk().
"""
import json
import math
import random

from . import hours, patterns
from .backtest import hold, stats
from .config import ROOT
from .engine import C, H, L, O, T, V, X, Engine, trend_at, trend_line

PAST = json.loads((ROOT / "config/brandt.json").read_text(encoding="utf-8"))       # made by tools/brandt_history.py

PATTERNS = {"head-shoulders": -1, "inverse-shoulders": 1, "double-top": -1, "double-bottom": 1, "ascending": 0, "descending": 0, "symmetrical": 0, "range": 0,
            "bull-flag": 1, "bear-flag": -1, "bull-pennant": 1, "bear-pennant": -1}      # 0: may break either way
NAMES = {k: ("Rectangle" if k == "range" else patterns.NAMES[k][0]) for k in PATTERNS}
VIEW = ("5m", "15m", "1h", "4h", "1D", "1W")                # timeframes of the overview
TRADE = ("5m", "15m", "1h", "4h", "1D")                     # timeframes a setup can come from
DAYS = {"5m": 60, "15m": 180, "1h": 1095, "4h": 2190, "1D": 3650}
FILTERS = {"rsi": "RSI is not stretched (under 75 for a long, over 25 for a short)", "macd": "MACD points the same way", "ema": "EMA 20 is on the right side of EMA 50", "ema200": "Price is on the right side of EMA 200",
           "vwap": "Price is on the right side of today's VWAP", "volume": "Volume is at least 1.5 times normal", "bands": "The candle closes outside its Bollinger Band", "profile": "Price is beyond the most traded price of the last 200 candles", "atr": "Candles are not unusually large"}
ALERTS = {"setup": "New LONG or SHORT setup", "exit": "Stop or target reached", "break": "Any breakout or breakdown", "fail": "A breakout fails", "level": "Price is rejected at support or resistance"}
DEFAULT = {"account": 1000.0, "risk": 0.5, "leverage": 3, "margin": "isolated", "min_score": 65, "daily": 2.0, "losses": 3, "filters": {k: False for k in FILTERS}, "alerts": {k: k in ("setup", "exit") for k in ALERTS}}
RANGE = {"account": (10, 1e9), "risk": (0.1, 3), "min_score": (50, 95), "daily": (0.5, 20), "losses": (1, 20)}
LEVERAGE = (1, 2, 3, 5, 10, 20)
FRESH, FAR, TOO_FAR, MIN_RR, LIMIT, SHARE = 3, 1.5, 4.0, 1.5, 100, (0.5, 0.25, 0.25)
MAX_COST_R, MMR = 0.2, 0.005                                # costs in R; an example maintenance margin of 0.5%
PARTS = (("Higher timeframes", 20), ("Pattern quality", 20), ("Breakout", 20), ("Volume", 10), ("Support and resistance", 10), ("Reward to risk", 10), ("Momentum", 10))


def tidy(x: dict) -> dict:
    """Settings with every value checked."""
    out = {**DEFAULT, "filters": dict(DEFAULT["filters"]), "alerts": dict(DEFAULT["alerts"])}
    for k, v in (x or {}).items():
        if k in RANGE:
            low, high = RANGE[k]
            if not low <= float(v) <= high:
                raise ValueError(f"“{k}” must be between {low:g} and {high:g}.")
            out[k] = int(v) if k in ("min_score", "losses") else float(v)
        elif k == "leverage":
            if int(v) not in LEVERAGE:
                raise ValueError("Leverage must be 1, 2, 3, 5, 10 or 20.")
            out[k] = int(v)
        elif k == "margin":
            if v not in ("isolated", "cross"):
                raise ValueError("Margin is isolated or cross.")
            out[k] = v
        elif k in ("filters", "alerts"):
            out[k] |= {n: bool(on) for n, on in dict(v).items() if n in out[k]}
        else:
            raise ValueError(f"Unknown setting: {k}")
    return out


def clamp(x, low=0.0, high=1.0):
    return max(low, min(high, x))


def ema(values, length):
    out = []
    for v in values:
        out.append(v if not out else out[-1] + (v - out[-1]) * 2 / (length + 1))
    return out


def profile(cs, i, count=200, rows=40):
    """The price with the most volume in the last candles (point of control). Volume is spread evenly over each candle."""
    part = cs[max(0, i - count + 1):i + 1]
    low, high = min(c[L] for c in part), max(c[H] for c in part)
    step = (high - low) / rows or 1
    box = [0.0] * rows
    for c in part:
        a, b = min(rows - 1, int((c[L] - low) / step)), min(rows - 1, int((c[H] - low) / step))
        for k in range(a, b + 1):
            box[k] += c[V] / (b - a + 1)
    k = max(range(rows), key=box.__getitem__)
    return low + (k + 0.5) * step


def at(line, x):
    """A boundary at candle x. A line is (x1, x2, y1, y2)."""
    x1, x2, y1, y2 = line
    return y1 if x1 == x2 else y1 + (y2 - y1) * (x - x1) / (x2 - x1)


def boundary(got, d):
    """The line whose break in direction d counts."""
    if got.get("confirm") is not None:
        return got["lines"][0]
    return got["lines"][0 if d == 1 else 1]


def quality(got, cs, turns, i, a):
    """0 to 20: clear touches (8), a worthwhile size (6), and volume that dries up while the pattern forms (6)."""
    first = got["from"]
    near = sum(1 for t in turns if t["i"] >= first and min(abs(t["price"] - at(ln, t["i"])) for ln in got["lines"]) <= 0.75 * a)
    inside = [c[V] for c in cs[first:i]]
    half = len(inside) // 2
    early, late = sum(inside[:half]) / max(1, half), sum(inside[half:]) / max(1, len(inside) - half)
    dry = clamp((1.1 - late / early) / 0.4) if early > 0 and half >= 3 else 0.0
    return 8 * clamp((near - 2) / 3) + 6 * clamp((got["height"] / a - 2) / 4) + 6 * dry, near, dry


def extra(e, cs, i, d, more):
    """The optional filters: {name: passed}."""
    c, day = cs[i], more["day"]
    k, pv, vol = i, 0.0, 0.0
    while k >= 0 and day(cs[k][T]) == day(c[T]) and i - k < 300:
        pv, vol, k = pv + (cs[k][H] + cs[k][L] + cs[k][C]) / 3 * cs[k][V], vol + cs[k][V], k - 1
    last = [x[C] for x in cs[max(0, i - 19):i + 1]]
    mid = sum(last) / len(last)
    sd = math.sqrt(sum((x - mid) ** 2 for x in last) / len(last))
    rsi = e.rsi[i] if d == 1 else 100 - e.rsi[i]
    return {"rsi": rsi < 75, "macd": e.hist[i] * d > 0, "ema": (e.fast[i] - e.slow[i]) * d > 0, "ema200": (c[C] - more["ema200"][i]) * d > 0, "vwap": not vol or (c[C] - pv / vol) * d > 0,
            "volume": (e.rvol[i] or 0) >= 1.5, "bands": (c[C] - (mid + 2 * sd * d)) * d > 0, "profile": (c[C] - profile(cs, i)) * d > 0, "atr": e.atr_pct[i] <= 95}


def setup(e, cs, i, got, d, turns, higher, more, cost):
    """Judges a break on candle i: the plan, the score and every reason against it. Nothing after candle i is used."""
    c, a, edge = cs[i], e.atr[i], at(boundary(got, d), i)
    entry, size = c[C], got["height"]
    opposite = [t["price"] for t in turns if t["i"] >= got["from"] and (t["kind"] == "L") == (d == 1)]
    half = edge - d * size / 2                              # back in the middle of the pattern: the break has failed
    inner = opposite[-1] if opposite and (edge - opposite[-1]) * d > 0 else half
    stop = (max(inner, half) if d == 1 else min(inner, half)) - d * 0.25 * a
    if (entry - stop) * d < a:
        stop = entry - d * a
    risk = (entry - stop) * d
    move = got["pole"] or size                              # flags and pennants are measured by the move before them
    t1, t3 = edge + d * move, edge + d * move * 1.618
    walls = sorted((((z["lo"] if d == 1 else z["hi"]) for z in e.zones if z["side"] == -d and z["touches"] >= e.p["sr.min_touches"] and e.strength(z, i) >= e.p["sr.min_strength"])), key=lambda p: p * d)
    beyond = next((p for p in walls if (p - t1) * d > 0.3 * a and (t3 - p) * d > 0.3 * a), None)
    t2 = beyond if beyond is not None else (t1 + t3) / 2
    ahead = next((p for p in walls if (p - entry) * d > 0), None)
    room = clamp((ahead - entry) * d / max(1e-12, (t1 - entry) * d)) if ahead is not None and (t1 - entry) * d > 0 else 1.0
    rr = (t1 - entry) * d / risk
    paid = 2 * cost / 100 * entry / risk
    past, rng = (entry - edge) * d / a, c[H] - c[L]
    outer = ((c[C] - c[L]) if d == 1 else (c[H] - c[C])) / rng if rng else 0
    good, near, dry = quality(got, cs, turns, i, a)
    votes = [t for t in higher if t != "none"]
    trend = sum((1.0 if t == d else 0.5 if t in (0, None) else 0.0) for t in votes) / len(votes) if votes else 0.5
    rv, rsi = e.rvol[i] or 0.0, e.rsi[i] if d == 1 else 100 - e.rsi[i]
    word = {1: "up", -1: "down", 0: "sideways", None: "unknown"}
    points = [20 * trend, good, 8 * clamp((past - 0.25) / 0.5) + 6 * clamp((outer - 0.5) / 0.3) + 6 * clamp((FAR - past) / 0.75), 10 * clamp((rv - 0.9) / 0.9), 10 * room, 10 * clamp((rr - 1) / 1.5), 5 * (50 < rsi < 75) + 5 * ((e.hist[i] - e.hist[i - 1]) * d > 0)]
    why = [f"Higher timeframes point {' and '.join(word[t] for t in votes) or 'nowhere yet'}", f"{near} clean touches, {size / a:.1f} candle sizes high, volume {'dried up' if dry > 0.5 else 'did not dry up'} inside it", f"Closed {past:.1f} candle sizes past the boundary, in the outer {100 - 100 * outer:.0f}% of the candle",
           f"Volume was {rv:.1f}× normal", "No strong zone before target 1" if room >= 1 else f"A strong zone stands after {100 * room:.0f}% of the way to target 1", f"Target 1 pays {rr:.1f} times the risk", f"RSI {e.rsi[i]:.0f}, MACD {'supports' if (e.hist[i] - e.hist[i - 1]) * d > 0 else 'does not support'} it"]
    fails = []
    for bad, title, text in (
            (votes and all(t == -d for t in votes), "Against the trend", "Every higher timeframe points the other way."),
            (past > FAR, "Too late", f"Price has already run {past:.1f} candle sizes past the boundary. More than {FAR:g} is chasing."),
            (risk > TOO_FAR * a, "Stop too far", f"The stop would be {risk / a:.1f} candle sizes away. The most is {TOO_FAR:g}."),
            (rr < MIN_RR, "Not enough reward", f"Target 1 pays {rr:.1f} times the risk. It needs {MIN_RR:g}."),
            (paid > MAX_COST_R, "Costs too high", f"Fees and slippage would take {100 * paid:.0f}% of the money at risk."),
            (e.atr_pct[i] > 98, "Wild market", "Candles are among the largest of the recent past.")):
        if bad:
            fails.append((title, text))
    return {"i": i, "time": c[X], "key": got["key"], "name": NAMES[got["key"]], "side": d, "from": got["from"], "edge": edge, "line": boundary(got, d), "lines": got["lines"], "height": size, "score": sum(points),
            "parts": [(n, p, m, w) for (n, m), p, w in zip(PARTS, points, why)], "fails": fails, "filters": extra(e, cs, i, d, more), "quality": 5 * good,
            "plan": {"side": d, "entry": entry, "zone": edge, "stop": stop, "t1": t1, "t2": t2, "t3": t3, "risk": risk, "rr": rr, "rr2": (t2 - entry) * d / risk, "rr3": (t3 - entry) * d / risk, "cost_r": paid}}


def verdict(s, settings):
    """All reasons against a setup under these settings. An empty list means LONG or SHORT."""
    out = list(s["fails"])
    for k, on in settings["filters"].items():
        if on and not s["filters"][k]:
            out.append(("Your filter", f"Not met: {FILTERS[k]}."))
    if s["score"] < settings["min_score"]:
        out.append(("Weak", f"It scores {s['score']:.0f} of 100. It needs {settings['min_score']}."))
    return out


def _day(t):
    return hours.day_of("crypto", t)


def _week(t):
    return hours.week_of("crypto", t)


def walk(cs, higher, params, cost):
    """Every break of a complete pattern, judged on its own candle, plus the engine and the turns at the end."""
    light = Engine(params, light=True)
    for c in cs:
        light.step(c)
    turns, known, k, seen, out = patterns.pivots(cs, light.atr, params["pattern.swing_atr"]), [], 0, set(), []
    e = Engine(params, True, _day, _week)
    lines = [trend_line(h, params) if h is not None else None for h in higher]
    more = {"ema200": ema([c[C] for c in cs], 200), "day": _day}
    got = None
    for i, c in enumerate(cs):
        e.step(c)
        while k < len(turns) and turns[k]["at"] <= i:
            known.append(turns[k])
            k += 1
        got = patterns.shape(known[-6:], cs, i, e.atr[i], params)
        if not got or got["key"] not in PATTERNS or got["state"] == "forming" or (got["key"], got["from"]) in seen:
            continue
        seen.add((got["key"], got["from"]))
        d = {"broke up": 1, "broke down": -1}.get(got["state"]) or PATTERNS[got["key"]]
        if i + 1 < params["gate.warmup"]:
            continue
        s = setup(e, cs, i, got, d, known[-6:], [trend_at(x, c[X]) for x in lines if x is not None], more, cost)
        if PATTERNS[got["key"]] == -d:
            s["fails"].insert(0, ("Pattern failed", f"A {s['name'].lower()} that breaks {'up' if d == 1 else 'down'} did not do what it should."))
        out.append(s)
    return {"breaks": out, "engine": e, "turns": known, "now": got if got and got["key"] in PATTERNS else None, "more": more, "lines": lines}


def after(s, cs, a):
    """What became of a break: holding, retest held, or back inside (false)."""
    d, state, touched = s["side"], "holding", False
    for j in range(s["i"] + 1, len(cs)):
        edge = at(s["line"], j)
        if (cs[j][C] - edge) * d < 0:
            return {"state": "false break" if not touched and j - s["i"] <= 5 else "failed later", "at": j}
        if ((cs[j][L] if d == 1 else cs[j][H]) - edge) * d <= 0.25 * a:
            touched, state = True, "retest held"
    return {"state": state, "at": None}


def follow(plan, cs, first, cost, funding=()):
    """One trade from the open of cs[first]. Half leaves at target 1, then the stop moves to the entry. The rest leaves at targets 2 and 3."""
    d, entry, fee = plan["side"], cs[first][O], cost / 100
    stop, goals = plan["stop"], [plan["t1"], plan["t2"], plan["t3"]]
    risk = (entry - stop) * d
    if risk <= 0 or (goals[0] - entry) * d < risk:          # the open jumped too far: the plan no longer pays
        return None
    left, r, hit, events = 1.0, 0.0, 0, [(cs[first][T], "filled", entry)]

    def leave(price, share, when, why):
        nonlocal left, r
        paid = (entry + price) * fee + sum(x for t, x in funding if cs[first][T] < t <= when) * entry * d
        r += share * (d * (price - entry) - paid) / risk
        left -= share
        events.append((when, why, price))
    for k in range(first, len(cs)):
        o, h, low, cl, end = cs[k][O], cs[k][H], cs[k][L], cs[k][C], cs[k][X]
        worst, best = (low, h) if d == 1 else (h, low)
        name = "stop at entry" if hit else "stop"
        if k > first and (o - stop) * d <= 0:
            leave(o, left, end, name)
        elif (worst - stop) * d <= 0:
            leave(stop, left, end, name)
        else:
            while hit < 3 and (best - goals[hit]) * d >= 0:
                hit += 1
                leave(goals[hit - 1], left if hit == 3 else SHARE[hit - 1], end, f"target {hit}")
            if hit and left > 1e-9:
                stop = max(stop * d, entry * d) * d
            if left > 1e-9 and k - first + 1 >= LIMIT:
                leave(cl, left, end, "time limit")
        if left <= 1e-9:
            return {"r": r, "entry": entry, "exit": events[-1][0], "why": events[-1][1], "price": events[-1][2], "end": k, "events": events, "done": True}
    return {"r": None, "entry": entry, "events": events, "done": False}


def trades(found, cs, settings, cost, funding, least=None):
    """The backtest of one coin: one trade at a time, entry at the open of the next candle."""
    out, busy, rules = [], -1, {**settings, "min_score": settings["min_score"] if least is None else least}
    for s in found["breaks"]:
        if s["i"] <= busy or s["i"] + 1 >= len(cs) or verdict(s, rules):
            continue
        t = follow(s["plan"], cs, s["i"] + 1, cost, funding)
        if t is None:
            continue
        if not t["done"]:
            break
        busy = t["end"] - 1
        out.append({"i": s["i"], "end": t["end"], "at": s["time"], "side": s["side"], "pattern": s["name"], "score": s["score"], "entry": t["entry"], "stop": s["plan"]["stop"], "target": s["plan"]["t1"], "price": t["price"], "exit": t["exit"], "why": t["why"], "r": t["r"]})
    return out


def chance(found, cs, cost, funding, params, count=300):
    """The same plans (stop and targets in the same distances) started on candles drawn by chance."""
    rnd, plans, out = random.Random(5), [(s["plan"], found["engine"].atr[s["i"]]) for s in found["breaks"] if not s["fails"]], []
    if not plans or len(cs) < params["gate.warmup"] + 50:
        return out
    for _ in range(count):
        p, a = rnd.choice(plans)
        k, d = rnd.randrange(params["gate.warmup"], len(cs) - 1), p["side"]
        f = found["engine"].atr[k] / a
        o = cs[k + 1][O]
        t = follow({"side": d, **{n: o + (p[n] - p["entry"]) * f for n in ("stop", "t1", "t2", "t3")}}, cs, k + 1, cost, funding)
        if t and t["done"]:
            out.append(t["r"])
    return out


def summary(rows, risk, variants=1):
    s = stats(rows, risk, variants)
    s.pop("curve", None)
    rs = [t["r"] for t in rows]
    if len(rs) > 1:
        mean = sum(rs) / len(rs)
        sd = math.sqrt(sum((r - mean) ** 2 for r in rs) / (len(rs) - 1))
        s["sqn"] = mean / sd * math.sqrt(min(100, len(rs))) if sd else None
    return s


def report(data, params, settings, cost, tf):
    """`data`: {symbol: (candles, found, funding)}. The last 20% of the history is measured apart."""
    rows, luck, holds, begin, end, count, tries = [], [], [], [], [], 0, (65, 70, 75, 80)
    ladder = {k: [] for k in tries}
    for symbol, (cs, found, funding) in data.items():
        warm = min(params["gate.warmup"], len(cs) - 1)
        cut = warm + int((len(cs) - warm) * 0.8)
        for t in trades(found, cs, settings, cost, funding):
            if not t["i"] < cut <= t["end"]:
                rows.append({**t, "symbol": symbol, "part": "test" if t["i"] >= cut else "build"})
        for k in tries:
            ladder[k] += trades(found, cs, settings, cost, funding, k)
        luck += chance(found, cs, cost, funding, params)
        holds.append((hold(cs[warm:cut]), hold(cs[cut:])))
        begin.append(cs[warm][T]), end.append(cs[-1][X])
        count += len(cs)
    rows.sort(key=lambda t: t["exit"])
    a, b, spans, forward = min(begin), max(end), [], []
    for k in range(6):
        lo, hi = a + (b - a) * k / 6, a + (b - a) * (k + 1) / 6
        rs = [t["r"] for t in rows if lo <= t["at"] < hi]
        spans.append({"from": lo, "to": hi, "trades": len(rs), "average_r": sum(rs) / len(rs) if rs else None})
        if k >= 2:                                          # walk-forward: the score limit is chosen on everything before, then used once
            def score(limit):
                old = [t["r"] for t in ladder[limit] if t["exit"] < lo]
                return sum(old) / len(old) if len(old) >= 10 else -9
            limit = max(tries, key=score)
            new = [t["r"] for t in ladder[limit] if lo <= t["at"] < hi]
            forward.append({"from": lo, "to": hi, "limit": limit, "trades": len(new), "average_r": sum(new) / len(new) if new else None})
    risk = settings["risk"]
    mean = [sum(h[k]["return"] for h in holds if h[k]) / max(1, sum(1 for h in holds if h[k])) for k in (0, 1)]
    parts = {k: {**summary([t for t in rows if t["part"] == k], risk), "hold": mean[n]} for n, k in enumerate(("build", "test"))}
    x, need, good = parts["test"], params["backtest.min_trades_edge"], sum((s["average_r"] or 0) > 0 for s in spans)
    checks = [(f"At least {need} trades in the last 20%", x["trades"] >= need, str(x["trades"])), ("The average is above zero even at the low end of its range", (x.get("r_low") or -1) > 0, "too few trades" if x.get("r_low") is None else f"{x['r_low']:+.2f}R"),
              (f"Profit factor is at least {params['backtest.min_pf']}", (x.get("profit_factor") or 0) >= params["backtest.min_pf"], "not available" if x.get("profit_factor") is None else f"{x['profit_factor']:.2f}"), ("At least 4 of 6 periods made money", good >= 4, f"{good} of 6")]
    kinds = sorted({t["pattern"] for t in rows})
    return {"tf": tf, "symbols": list(data), "from": a, "to": b, "candles": count, "found": sum(len(f["breaks"]) for _, f, _ in data.values()), "parts": parts, "all": summary(rows, risk), "long": summary([t for t in rows if t["side"] == 1], risk), "short": summary([t for t in rows if t["side"] == -1], risk),
            "patterns": [{"name": k, **{n: v for n, v in summary([t for t in rows if t["pattern"] == k], risk).items() if n in ("trades", "win_rate", "average_r")}} for k in kinds], "chance": sum(luck) / len(luck) if luck else None, "spans": spans, "forward": forward, "checks": checks,
            "edge": all(ok for _, ok, _ in checks), "cost": cost, "funding": any(f for _, _, f in data.values()), "settings": settings, "trades": rows}


def position(plan, settings, equity, cost, funding=None):
    """How much to trade so that a stop costs only the chosen risk, and whether the exchange would close it first."""
    d, entry, stop, lev = plan["side"], plan["entry"], plan["stop"], settings["leverage"]
    lose = abs(entry - stop) + (entry + stop) * cost / 100
    money = equity * settings["risk"] / 100
    size = money / lose
    value = size * entry
    liq = None if lev == 1 and d == 1 else entry * (1 - d / lev) / (1 - d * MMR)
    warn = []
    if value / lev > equity:
        warn.append(f"This needs {value / lev:,.2f} USDT of margin, more than the account holds. The size would have to be smaller.")
    if liq is not None and (stop - liq) * d <= 0:
        warn.append("DANGER: at this leverage the exchange would close the position before your stop. Choose a lower leverage.")
    elif liq is not None and (stop - liq) * d < 0.25 * abs(entry - stop):
        warn.append("The estimated liquidation price is very close behind the stop. Choose a lower leverage.")
    if settings["margin"] == "cross":
        warn.append("Cross margin: a loss can take money from your whole futures account, not only from this position.")
    safe = max((x for x in LEVERAGE if (stop - entry * (1 - d / x) / (1 - d * MMR)) * d >= 0.25 * abs(entry - stop) or (x == 1 and d == 1)), default=1)
    return {"size": size, "value": value, "margin": value / lev, "loss": money, "fees": value * cost / 100 * 2, "funding_day": None if funding is None else value * funding * 3 * d, "liquidation": liq, "safe_leverage": safe,
            "gains": [size * ((plan[k] - entry) * d - (entry + plan[k]) * cost / 100) for k in ("t1", "t2", "t3")], "warnings": warn}


def past(tf) -> dict:
    """What the measurement on six coins says about this timeframe, in one sentence and one word."""
    r = PAST["tf"][tf]
    x, luck = r["all"], r["chance"] or 0
    say = lambda v: f"{v:+.2f}R".replace("-", "\u2212")
    if x["trades"] < 30:
        word, text = "few", "That is too few trades to judge."
    elif x["average_r"] <= 0:
        word, text = "lost", "It lost money after costs."
    elif r["edge"]:
        word, text = "passed", "It passed all checks. That is evidence, not proof."
    elif x["average_r"] <= luck + 0.03:
        word, text = "chance", "Entries drawn by chance did about as well."
    else:
        word, text = "open", "It made money, but not clearly enough to rule out luck."
    return {"word": word, "text": f"Past prices of {', '.join(PAST['symbols'])} on {tf}: {x['trades']} trades, average {say(x['average_r'] or 0)} for each trade (chance: {say(luck)}). {text}"}
