"""Honest backtests: the live engine, careful fills, real costs, a locked final part, and walk-forward windows."""
import math
from statistics import NormalDist

from . import hours
from .engine import C, SETUP_NAMES, T, X, Engine, Trade, trend_at, trend_line

DAYS = {"1m": 30, "5m": 90, "15m": 365, "1h": 1095, "4h": 2190, "1D": 3650}


def funding_side(rates, at, window_days, pct, k):
    """1 when longs are crowded, -1 when shorts are, otherwise None. Uses only funding known at that time."""
    recent = [r for _, r in rates[max(0, k - window_days * 3):k]]
    if len(recent) < 30:
        return None
    now = recent[-1]
    share = 100 * sum(r <= now for r in recent) / len(recent)
    return 1 if now > 0 and share >= pct else -1 if now < 0 and 100 - 100 * sum(r < now for r in recent) / len(recent) >= pct else None


def edge_of_session(market, tf, close_time, params):
    """Stocks: no signals in the first or last minutes of the day on timeframes below 1D."""
    if market == "crypto" or tf in ("1D", "1W"):
        return None
    s = hours.session(market, hours.day_of(market, close_time - 1))
    if not s:
        return None
    if close_time < s[0] + params["gate.open_skip_min"] * 60:
        return f"The first {params['gate.open_skip_min']} minutes are skipped."
    if close_time > s[1] - params["gate.close_skip_min"] * 60:
        return f"The last {params['gate.close_skip_min']} minutes are skipped."
    return None


def find_signals(market, tf, candles, higher, params, cost, funding, has_volume, delay=0):
    """Run the live engine over history. Returns the engine and every setup that passes all checks except the score limit."""
    e = Engine(params, has_volume, *((None, None) if tf in ("1D", "1W") else (lambda t: hours.day_of(market, t), lambda t: hours.week_of(market, t))))
    lines, out, k, n = [trend_line(h, params) if h is not None else None for h in higher], [], 0, 0
    times = [t for t, _ in funding]
    for i, c in enumerate(candles):
        e.step(c)
        if i + 1 < params["gate.warmup"]:
            continue
        while k < len(times) and times[k] <= c[X]:
            k += 1
        side = funding_side(funding, c[X], params["crypto.funding_window_days"], params["crypto.funding_extreme_pct"], k) if k else None
        edge = edge_of_session(market, tf, c[X], params)
        d = e.decide([trend_at(x, c[X]) for x in lines], cost, side, [("Session edges", edge)] if edge else [], min_score=0, only_setups=True)
        if d:
            n += 1
            if not d["fails"]:
                out.append(d)
    return e, out, n


def simulate(engine, signals, candles, params, cost, funding, low_score, first, last):
    """Follow each signal. A direction with a trade still running takes no new one."""
    turns = {(ev["at"], ev["side"]) for ev in engine.events if ev["kind"] == "CHoCH"}
    busy, out, unfilled = {1: -1, -1: -1}, [], 0
    for s in signals:
        i, d = s["i"], s["side"]
        if s["score"] < low_score or i < first or i >= last or i <= busy[d]:
            continue
        trade = Trade(s["plan"], params, cost, funding)
        j = i
        while trade.status in ("waiting", "open") and j + 1 < len(candles):
            j += 1
            trade.step(candles[j], (j, -d) in turns)
        busy[d] = j
        if trade.status == "closed":
            out.append({"i": i, "at": s["time"], "side": d, "setup": s["setup"], "score": s["score"], "r": trade.r, "why": trade.events[-1][1], "exit": trade.exit_time, "entry": trade.fill * d})
        elif trade.status != "open":
            unfilled += 1
    return out, unfilled


def stats(trades, risk_pct=1.0, variants=1):
    """Win rate, profit factor and the rest, in R (1R = the money risked). None where it cannot be known."""
    n = len(trades)
    if not n:
        return {"trades": 0}
    rs = [t["r"] for t in sorted(trades, key=lambda t: t["exit"])]
    wins, losses = [r for r in rs if r > 0], [r for r in rs if r <= 0]
    mean = sum(rs) / n
    sd = math.sqrt(sum((r - mean) ** 2 for r in rs) / (n - 1)) if n > 1 else 0
    z, z95 = NormalDist().inv_cdf(1 - 0.025 / variants), 1.96
    share = len(wins) / n
    mid, half = (share + z95 ** 2 / (2 * n)) / (1 + z95 ** 2 / n), z95 * math.sqrt(share * (1 - share) / n + z95 ** 2 / (4 * n * n)) / (1 + z95 ** 2 / n)
    equity = peak = 1.0
    drop, curve = 0.0, []
    for r in rs:
        equity *= max(0.0, 1 + r * risk_pct / 100)
        peak = max(peak, equity)
        drop = max(drop, 1 - equity / peak)
        curve.append(equity)
    return {"trades": n, "win_rate": 100 * share, "win_low": 100 * max(0, mid - half), "win_high": 100 * min(1, mid + half), "average_r": mean,
            "r_low": mean - z * sd / math.sqrt(n) if n > 1 else None, "r_high": mean + z * sd / math.sqrt(n) if n > 1 else None,
            "profit_factor": sum(wins) / -sum(losses) if losses and sum(losses) else None, "average_win": sum(wins) / len(wins) if wins else None,
            "average_loss": sum(losses) / len(losses) if losses else None, "drawdown": 100 * drop, "return": 100 * (equity - 1), "curve": curve}


def hold(candles):
    """Buy at the start, sell at the end."""
    if len(candles) < 2:
        return None
    peak, drop = candles[0][C], 0.0
    for c in candles:
        peak = max(peak, c[C])
        drop = max(drop, 1 - c[C] / peak)
    return {"return": 100 * (candles[-1][C] / candles[0][C] - 1), "drawdown": 100 * drop}


def report(market, symbol, tf, candles, higher, params, cost, funding, has_volume, windows):
    """Everything the Backtest screen shows."""
    engine, signals, setups = find_signals(market, tf, candles, higher, params, cost, funding, has_volume)
    n, warm, gap = len(candles), params["gate.warmup"], params["backtest.embargo"]
    usable = max(0, n - warm)
    a = warm + int(usable * params["backtest.train_pct"] / 100)
    b = a + int(usable * params["backtest.validate_pct"] / 100)
    parts = {"training": (warm, max(warm, a - gap)), "validation": (a, max(a, b - gap)), "test": (b, n)}
    limit, tries = params["gate.min_score"], (0, 5, 10)
    risk, out, all_trades = params["risk.risk_pct"], {}, []
    for name, (lo, hi) in parts.items():
        trades, unfilled = simulate(engine, signals, candles, params, cost, funding, limit, lo, hi)
        for t in trades:
            t["part"] = name
        all_trades += trades
        out[name] = {**stats(trades, risk, len(tries) if name == "test" else 1), "unfilled": unfilled, "hold": hold(candles[lo:hi]),
                     "from": candles[lo][T] if lo < n else None, "to": candles[min(hi, n) - 1][X] if hi > lo else None}
    # walk-forward: choose the score limit on one window, use it on the next, roll on
    walk, train_s, test_s = [], windows[0] * 86400, windows[1] * 86400
    start, times = candles[warm][T] if n > warm else 0, [c[T] for c in candles]
    from bisect import bisect_left
    while usable and start + train_s + test_s <= candles[-1][X]:
        lo, mid, hi = (bisect_left(times, start + x) for x in (0, train_s, train_s + test_s))
        best = max(tries, key=lambda add: (lambda s: s["average_r"] if s["trades"] >= 10 else -9)(stats(simulate(engine, signals, candles, params, cost, funding, limit + add, lo, max(lo, mid - gap))[0])))
        got = stats(simulate(engine, signals, candles, params, cost, funding, limit + best, mid, hi)[0], risk)
        walk.append({"from": times[mid], "to": candles[hi - 1][X], "limit": limit + best, "trades": got["trades"], "average_r": got.get("average_r"), "return": got.get("return", 0.0)})
        start += test_s
    test = out["test"]
    good = sum((w["average_r"] or 0) > 0 for w in walk)
    checks = [
        (f"At least {params['backtest.min_trades_edge']} trades in the locked test", test["trades"] >= params["backtest.min_trades_edge"], str(test["trades"])),
        ("Average result is above zero even at the low end of its range", (test.get("r_low") or -1) > 0, "too few trades" if test.get("r_low") is None else f"{test['r_low']:+.2f}R"),
        (f"Profit factor is at least {params['backtest.min_pf']}", (test.get("profit_factor") or 0) >= params["backtest.min_pf"], "not available" if test.get("profit_factor") is None else f"{test['profit_factor']:.2f}"),
        (f"At least {params['backtest.min_windows_pct']}% of walk-forward windows made money", bool(walk) and 100 * good / len(walk) >= params["backtest.min_windows_pct"], f"{good} of {len(walk)}" if walk else "not enough history"),
    ]
    by_setup = {SETUP_NAMES[s]: {k: v for k, v in stats([t for t in all_trades if t["setup"] == s]).items() if k != "curve"} for s in SETUP_NAMES}
    return {"market": market, "symbol": symbol, "tf": tf, "candles": n, "from": candles[0][T], "to": candles[-1][X], "setups": setups, "passed": len(signals), "parts": out,
            "walk": walk, "checks": checks, "edge": all(ok for _, ok, _ in checks), "by_setup": by_setup, "cost": cost, "funding_from": funding[0][0] if funding else None,
            "trades": all_trades}
