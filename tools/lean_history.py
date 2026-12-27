"""Measures what followed a lean (the side with the higher score) on past prices, and writes config/lean.json for the app.

Run it from the folder with start.py, after the first start (needs internet, a few minutes):
    services/api/.venv/bin/python tools/lean_history.py
It uses closed candles only. Cases of one symbol never overlap, so one long move is not counted many times.
"""
import asyncio
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/api"))
from app import backtest, hours  # noqa: E402
from app.config import DEFAULTS, HIGHER, RULES  # noqa: E402
from app.engine import C, T, X, Engine, trend_at, trend_line  # noqa: E402
from app.lean import strength  # noqa: E402
from app.sources import Binance, Web  # noqa: E402

SYMBOLS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
DAYS = {"5m": 120, "15m": 365, "1h": 1095, "4h": 2190, "1D": 2190}
AFTER, COST = 12, 0.07                                      # candles later; percent for each side
LOOSER = {"today": (set(), 65), "score50": ({"Weak", "Conflicting"}, 50), "anylean": ({"Weak", "Conflicting", "Against the big trend", "No setup"}, 50)}


def work(job):
    tf, cs, highers = job
    e = Engine(DEFAULTS, True, lambda t: hours.day_of("crypto", t), lambda t: hours.week_of("crypto", t))
    lines, found, every, decided, last = [trend_line(h, DEFAULTS) if h else None for h in highers], [], [], [], {}
    for i, c in enumerate(cs):
        e.step(c)
        if i < DEFAULTS["gate.warmup"]:
            continue
        d = e.decide([trend_at(x, c[X]) for x in lines], COST)
        decided.append((d, {name for name, _ in d["fails"]}))
        if i + AFTER >= len(cs):
            continue
        move = 100 * (cs[i + AFTER][C] / c[C] - 1)
        if i % AFTER == 0:
            every.append(move)
        lead = d["scores"]["buy"] - d["scores"]["sell"]
        key = ("buy" if lead > 0 else "sell", strength(abs(lead)))
        if key[1] and i >= last.get(key, -99) + AFTER:
            last[key] = i
            found.append((key, move if lead > 0 else -move))
    loose = {}
    for name, (skip, score) in LOOSER.items():
        trades, _ = backtest.simulate(e, [d for d, fails in decided if not fails - skip and d["score"] >= score], cs, DEFAULTS, COST, [], 0, 0, len(cs))
        loose[name] = [t["r"] for t in trades]
    return tf, found, every, loose, cs[0][T], cs[-1][X]


async def load():
    b, now = Binance(Web(), spot=True), time.time()

    async def one(symbol, tf):
        days = max(DAYS.get(tf, 0), 2400 if tf in ("1D", "1W") else 1200 if tf in ("1h", "4h") else 0)
        return [c for c in await b.candles(symbol, tf, now - days * 86400) if c[X] <= now]
    keys = [(s, tf) for s in SYMBOLS for tf in ("5m", "15m", "1h", "4h", "1D", "1W")]
    return dict(zip(keys, await asyncio.gather(*(one(*k) for k in keys))))


def main():
    data, now = asyncio.run(load()), time.time()
    jobs = [(tf, [c for c in data[(s, tf)] if c[T] > now - DAYS[tf] * 86400], [data[(s, h)] if h else None for h in HIGHER[tf]]) for s in SYMBOLS for tf in DAYS]
    jobs.sort(key=lambda j: -len(j[1]))
    with ProcessPoolExecutor() as pool:
        got = list(pool.map(work, jobs))
    out = {"symbols": [s.replace("USDT", "") for s in SYMBOLS], "source": "Binance spot", "after": AFTER, "cost": 2 * COST, "rules_version": RULES["rules_version"], "made": time.strftime("%Y-%m-%d", time.gmtime(now)), "tf": {}}
    for tf in DAYS:
        mine = [g for g in got if g[0] == tf]
        every = [m for g in mine for m in g[2]]
        row = {"from": min(g[4] for g in mine), "to": max(g[5] for g in mine), "usual_up": round(100 * sum(m > 0 for m in every) / len(every), 1), "leans": {}, "looser": {}}
        for side in ("buy", "sell"):
            for kind in ("slight", "clear", "strong"):
                v = [m for g in mine for k, m in g[1] if k == (side, kind)]
                mean = sum(v) / len(v)
                row["leans"][f"{side} {kind}"] = {"n": len(v), "right": round(100 * sum(m > 0 for m in v) / len(v), 1), "move": round(mean, 3), "give": round(1.96 * math.sqrt(sum((m - mean) ** 2 for m in v)) / len(v), 3)}
        for name in LOOSER:
            v = [r for g in mine for r in g[3][name]]
            row["looser"][name] = {"trades": len(v), "average_r": round(sum(v) / len(v), 3) if v else None, "won": round(100 * sum(r > 0 for r in v) / len(v)) if v else None}
        out["tf"][tf] = row
    (ROOT / "config/lean.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    for tf, row in out["tf"].items():
        print(tf, "usual up", row["usual_up"], {k: (v["n"], v["right"], v["move"], v["give"]) for k, v in row["leans"].items()}, {k: tuple(v.values()) for k, v in row["looser"].items()})


if __name__ == "__main__":
    main()
