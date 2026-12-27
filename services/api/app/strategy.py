"""Your own rules on past prices: entries from a list of signs, one stop, one target, all costs, and a locked last part.

Closed candles only. A trade starts at the open of the next candle. If a candle reaches stop and target, the stop counts.
Every rule is written for buying. For selling it is turned upside down.
"""
import random
from collections import deque

from . import hours, patterns
from .backtest import hold, stats
from .engine import C, H, L, O, T, X, Engine, trend_at, trend_line

DAYS = {"5m": 60, "15m": 180, "1h": 1095, "4h": 2190, "1D": 3650}
LOCKED = 20                                                 # percent of the history kept for the final check

# key: (name, kind, number, lowest, highest). "now" is a state of this candle. "event" may be a few candles old.
RULES = {
    "trend": ("The trend on this timeframe goes this way", "now", None, 0, 0),
    "higher": ("The trend on the next higher timeframe goes this way", "now", None, 0, 0),
    "average": ("Price is beyond the slow average (EMA 50)", "now", None, 0, 0),
    "candle": ("The candle closes this way, in the outer half of its range", "now", None, 0, 0),
    "volume": ("Volume is at least this many times normal", "now", 1.5, 0.5, 10),
    "rsi_low": ("RSI is below this (for selling: above 100 minus it)", "now", 40, 5, 95),
    "breakout": ("Price closes beyond the highest high of this many candles", "event", 20, 3, 300),
    "rsi_turn": ("RSI comes back above this (for selling: below 100 minus it)", "event", 30, 5, 60),
    "ema_cross": ("The fast average crosses the slow one", "event", None, 0, 0),
    "macd": ("MACD crosses its signal line", "event", None, 0, 0),
    "zone": ("Price touches support (for selling: resistance)", "event", None, 0, 0),
    "block": ("Price touches an order block", "event", None, 0, 0),
    "gap": ("Price comes back into a fair value gap", "event", None, 0, 0),
    "sweep": ("Lows were swept (for selling: highs)", "event", None, 0, 0),
    "bos": ("Break of structure (BOS)", "event", None, 0, 0),
    "choch": ("Change of character (CHoCH)", "event", None, 0, 0),
    "pattern": ("A chart pattern breaks or is confirmed this way", "event", None, 0, 0),
}
EXITS = {"stop": (2.0, 0.3, 15), "target": (2.0, 0, 20), "limit": (50, 1, 1000), "recent": (3, 1, 30)}
KINDS = {"order block": "block", "fair value gap": "gap", "support": "zone", "resistance": "zone"}


def tidy(plan: dict) -> dict:
    """The plan with every value checked. Anything unknown is an error, never a silent guess."""
    rules = {}
    for key, value in dict(plan.get("rules") or {}).items():
        if key not in RULES:
            raise ValueError(f"Unknown rule: {key}")
        name, _, number, low, high = RULES[key]
        if number is not None:
            value = float(value)
            if not low <= value <= high:
                raise ValueError(f"“{name}” needs a number between {low:g} and {high:g}.")
        rules[key] = value if number is not None else True
    if not rules:
        raise ValueError("Choose at least one rule for the entry.")
    out = {"rules": rules, "side": plan.get("side", "both"), "trail": bool(plan.get("trail"))}
    if out["side"] not in ("buy", "sell", "both"):
        raise ValueError("Choose buy, sell or both.")
    for key, (normal, low, high) in EXITS.items():
        out[key] = float(plan.get(key, normal))
        if not low <= out[key] <= high:
            raise ValueError(f"The value for “{key}” must be between {low:g} and {high:g}.")
    out["limit"], out["recent"] = int(out["limit"]), int(out["recent"])
    if not out["target"] and not out["trail"] and out["limit"] > 500:
        raise ValueError("Without a target or a trailing stop, use a time limit of 500 candles or less.")
    return out


def study(candles, higher, params, has_volume=True):
    """Everything the rules can ask, once for each candle. It takes the time, so several plans can share it."""
    e = Engine(params, has_volume, lambda t: hours.day_of("crypto", t), lambda t: hours.week_of("crypto", t))
    line, up, seen = trend_line(higher, params) if higher else None, [], {k: {1: bytearray(), -1: bytearray()} for k in ("zone", "block", "gap", "sweep", "bos", "choch", "pattern")}
    for i, c in enumerate(candles):
        e.step(c)
        up.append(trend_at(line, c[X]) if line else None)
        event = e.events[-1] if e.events and e.events[-1]["at"] == i else None
        swept = {1 if s["kind"] == "L" else -1 for s in e.sweeps[-3:] if s["at"] == i and s["major"]}
        for d in (1, -1):
            kinds = {KINDS[t[0]] for t in e.touched[d]}
            for k in ("zone", "block", "gap"):
                seen[k][d].append(k in kinds)
            seen["sweep"][d].append(d in swept)
            seen["bos"][d].append(bool(event and event["kind"] == "BOS" and event["side"] == d))
            seen["choch"][d].append(bool(event and event["kind"] == "CHoCH" and event["side"] == d))
            seen["pattern"][d].append(False)
    turns, known, k, done = patterns.pivots(candles, e.atr, params["pattern.swing_atr"]), [], 0, set()
    for i in range(len(candles)):
        while k < len(turns) and turns[k]["at"] <= i:
            known.append(turns[k])
            k += 1
        got = patterns.shape(known[-6:], candles, i, e.atr[i], params)
        if got and got["state"] != "forming" and (got["key"], got["from"]) not in done:
            done.add((got["key"], got["from"]))
            side = {"broke up": 1, "broke down": -1}.get(got["state"]) or patterns.NAMES[got["key"]][1]
            seen["pattern"][side][i] = True
    return {"candles": candles, "atr": e.atr, "rsi": e.rsi, "fast": e.fast, "slow": e.slow, "hist": e.hist, "rvol": e.rvol, "trend": e.trend, "higher": up, "seen": seen}


def _rule(key, value, s, d):
    """True or False for each candle."""
    cs, n = s["candles"], len(s["candles"])
    if key in s["seen"]:
        return s["seen"][key][d]
    if key == "trend":
        return [t == d for t in s["trend"]]
    if key == "higher":
        return [t == d for t in s["higher"]]
    if key == "average":
        return [(c[C] - a) * d > 0 for c, a in zip(cs, s["slow"])]
    if key == "candle":
        return [(c[C] - c[O]) * d > 0 and (c[C] - (c[H] + c[L]) / 2) * d >= 0 for c in cs]
    if key == "volume":
        return [v is not None and v >= value for v in s["rvol"]]
    if key == "rsi_low":
        return [r < value if d == 1 else r > 100 - value for r in s["rsi"]]
    if key == "rsi_turn":
        r = s["rsi"]
        return [False] + [(r[i - 1] < value <= r[i]) if d == 1 else (r[i - 1] > 100 - value >= r[i]) for i in range(1, n)]
    if key in ("ema_cross", "macd"):
        v = [a - b for a, b in zip(s["fast"], s["slow"])] if key == "ema_cross" else s["hist"]
        return [False] + [v[i - 1] * d <= 0 < v[i] * d for i in range(1, n)]
    look, out = int(value), []                              # breakout: the candle itself is not part of the high it must beat
    edge = [c[H] if d == 1 else -c[L] for c in cs]
    best = deque()
    for i in range(n):
        out.append(i >= look and cs[i][C] * d > edge[best[0]])
        while best and edge[best[-1]] <= edge[i]:
            best.pop()
        best.append(i)
        if best[0] <= i - look:
            best.popleft()
    return out


def entries(plan, s, d, warm):
    """Candles on which all rules became true together. A state that simply stays true gives one entry, not one per candle."""
    n, every = len(s["candles"]), None
    for key, value in plan["rules"].items():
        ok = _rule(key, value, s, d)
        if RULES[key][1] == "event" and plan["recent"] > 1:
            last, wide = -10 ** 9, []
            for i in range(n):
                last = i if ok[i] else last
                wide.append(i - last < plan["recent"])
            ok = wide
        every = [bool(a) for a in ok] if every is None else [a and bool(b) for a, b in zip(every, ok)]
    return [i for i in range(max(1, warm), n - 1) if every[i] and not every[i - 1]]


def trade(plan, s, i, d, cost, funding):
    """One trade that starts at the open of candle i + 1. Returns None when there is no room for a stop."""
    cs, k = s["candles"], i + 1
    entry, far = cs[k][O], plan["stop"] * s["atr"][i]
    stop = entry - d * far
    if far <= 0 or stop <= 0:
        return None
    goal, risk, first = entry + d * far * plan["target"] if plan["target"] else None, far, k
    while True:
        o, h, low, cl = cs[k][O], cs[k][H], cs[k][L], cs[k][C]
        worst, best = (low, h) if d == 1 else (h, low)
        out = None
        if k > first and (o - stop) * d <= 0:
            out = (o, "gap past the stop")
        elif (worst - stop) * d <= 0:
            out = (stop, "trailing stop" if (stop - (entry - d * far)) * d > 1e-12 else "stop")
        elif goal is not None and (best - goal) * d >= 0:
            out = (goal, "target")
        elif k - first + 1 >= plan["limit"]:
            out = (cl, "time limit")
        elif k == len(cs) - 1:
            return "open"
        if out:
            price, why = out
            paid = (entry + price) * cost / 100 + sum(r for t, r in funding if cs[first][T] < t <= cs[k][X]) * entry * d
            return {"i": i, "at": cs[i][X], "side": d, "entry": entry, "price": price, "exit": cs[k][X], "why": why, "r": (d * (price - entry) - paid) / risk, "end": k}
        if plan["trail"]:
            stop = max(stop * d, (cl - d * plan["stop"] * s["atr"][k]) * d) * d
        k += 1


def replay(plan, s, params, cost, funding):
    """All trades of one coin, one at a time."""
    warm, out, busy = params["gate.warmup"], [], -1
    sides = {"buy": (1,), "sell": (-1,), "both": (1, -1)}[plan["side"]]
    todo = sorted((i, d) for d in sides for i in entries(plan, s, d, warm))
    for i, d in todo:
        if i <= busy:
            continue
        got = trade(plan, s, i, d, cost, funding)
        if got == "open":
            break
        if got:
            busy = got["end"] - 1                           # the next sign may come on the candle that closed this trade
            out.append(got)
    return out


def luck(plan, s, params, cost, funding, count=400):
    """The same stop, target and costs with entries drawn by chance. A good idea must do better than this."""
    rnd, n, sides = random.Random(7), len(s["candles"]), {"buy": (1,), "sell": (-1,), "both": (1, -1)}[plan["side"]]
    got = [trade(plan, s, rnd.randrange(params["gate.warmup"], n - 1), rnd.choice(sides), cost, funding) for _ in range(count)] if n > params["gate.warmup"] + 10 else []
    return [t["r"] for t in got if isinstance(t, dict)]


def report(plan, studies, params, cost, tf, tries):
    """`studies`: {symbol: (study, funding)}. The last part is measured apart, so an idea can be checked on prices it was not made from."""
    trades, chance, holds, first, last, count = [], [], [], [], [], 0
    for symbol, (s, funding) in studies.items():
        cs = s["candles"]
        warm = min(params["gate.warmup"], len(cs) - 1)
        cut = warm + int((len(cs) - warm) * (100 - LOCKED) / 100)
        for t in replay(plan, s, params, cost, funding):
            if t["i"] < cut <= t["end"]:
                continue                                    # a trade across the border belongs to neither part
            trades.append({**t, "symbol": symbol, "part": "test" if t["i"] >= cut else "build"})
        chance += luck(plan, s, params, cost, funding)
        holds.append((hold(cs[warm:cut]), hold(cs[cut:])))
        first.append(cs[warm][T]), last.append(cs[-1][X])
        count += len(cs)
    trades.sort(key=lambda t: t["exit"])
    risk = params["backtest.risk_pct"]
    mean = [sum(h[k]["return"] for h in holds if h[k]) / max(1, sum(1 for h in holds if h[k])) for k in (0, 1)]
    build = [t for t in trades if t["part"] == "build"]
    test = [t for t in trades if t["part"] == "test"]
    parts = {"build": {**stats(build, risk), "hold": mean[0]}, "test": {**stats(test, risk, max(1, tries)), "hold": mean[1]}}
    begin, end, spans = min(first), max(last), []
    for k in range(6):                                      # six equal periods: a good idea does not live from one lucky spell
        a, b = begin + (end - begin) * k / 6, begin + (end - begin) * (k + 1) / 6
        rs = [t["r"] for t in trades if a <= t["at"] < b]
        spans.append({"from": a, "to": b, "trades": len(rs), "average_r": sum(rs) / len(rs) if rs else None, "locked": b > begin + (end - begin) * (100 - LOCKED) / 100 + 1})
    x, need = parts["test"], params["backtest.min_trades_edge"]
    good = sum((s["average_r"] or 0) > 0 for s in spans)
    checks = [(f"At least {need} trades in the locked part", x["trades"] >= need, str(x["trades"])),
              ("The average is above zero even at the low end of its range", (x.get("r_low") or -1) > 0, "too few trades" if x.get("r_low") is None else f"{x['r_low']:+.2f}R"),
              (f"Profit factor is at least {params['backtest.min_pf']}", (x.get("profit_factor") or 0) >= params["backtest.min_pf"], "not available" if x.get("profit_factor") is None else f"{x['profit_factor']:.2f}"),
              ("At least 4 of 6 periods made money", good >= 4, f"{good} of 6")]
    keep = ("symbol", "at", "side", "entry", "price", "exit", "why", "r", "part")
    for p in parts.values():
        p.pop("curve", None)
    return {"plan": plan, "tf": tf, "symbols": list(studies), "from": begin, "to": end, "candles": count, "parts": parts, "chance": sum(chance) / len(chance) if chance else None, "spans": spans, "checks": checks,
            "edge": all(ok for _, ok, _ in checks), "tries": tries, "cost": cost, "funding": any(f for _, f in studies.values()), "trades": [{k: t[k] for k in keep} for t in trades], "min_show": params["backtest.min_trades_show"]}
