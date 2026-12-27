"""Measures the Brandt-inspired strategy on past prices of six coins and writes config/brandt.json for the app.

    services/api/.venv/bin/python tools/brandt_history.py
Same function as the live answer: closed candles, entry at the next open, all costs. Binance spot has no funding, so that is missing here.
"""
import asyncio
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/api"))
from app import brandt  # noqa: E402
from app.config import DEFAULTS, HIGHER, TIMEFRAMES  # noqa: E402
from app.sources import Binance, Web  # noqa: E402

SYMBOLS, COST = ("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"), 0.07


def work(job):
    tf, symbol, cs, higher = job
    return tf, symbol, cs, brandt.walk(cs, higher, DEFAULTS, COST)


def judge(job):
    tf, got = job
    r = brandt.report({s: (cs, f, []) for s, cs, f in got}, DEFAULTS, brandt.tidy({}), COST, tf)
    keep = ("trades", "win_rate", "average_r", "r_low", "profit_factor", "drawdown", "sqn")
    return tf, {**{k: r[k] for k in ("from", "to", "found", "chance", "edge", "patterns")}, **{k: {n: r[k].get(n) for n in keep} for k in ("all", "long", "short")}, "test": {n: r["parts"]["test"].get(n) for n in keep}, "good": sum((s["average_r"] or 0) > 0 for s in r["spans"])}


async def load():
    b, now, jobs = Binance(Web(), spot=True), time.time(), []

    async def get(s, tf, days):
        return [c for c in await b.candles(s, tf, now - days * 86400) if c[6] <= now]

    async def one(s, tf):
        hs = [h for h in HIGHER[tf] if h]
        cs, *higher = await asyncio.gather(get(s, tf, brandt.DAYS[tf]), *(get(s, h, brandt.DAYS[tf] + 150 * TIMEFRAMES[h] / 86400) for h in hs))
        jobs.append((tf, s, cs, higher))
    await asyncio.gather(*(one(s, tf) for s in SYMBOLS for tf in brandt.DAYS))
    return jobs


def main():
    jobs = sorted(asyncio.run(load()), key=lambda j: -len(j[2]))
    with ProcessPoolExecutor() as pool:
        got = [g for g in pool.map(work, jobs)]
    rows = dict(judge((tf, [(s, cs, f) for t, s, cs, f in got if t == tf])) for tf in brandt.DAYS)
    out = {"symbols": [s.replace("USDT", "") for s in SYMBOLS], "source": "Binance spot", "cost": COST, "made": time.strftime("%Y-%m-%d", time.gmtime()), "tf": rows}
    (ROOT / "config/brandt.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    for tf, r in rows.items():
        print(tf, r["all"], "last 20%:", r["test"]["trades"], r["test"]["average_r"], "chance", r["chance"], "edge", r["edge"], "good periods", r["good"])


if __name__ == "__main__":
    main()
