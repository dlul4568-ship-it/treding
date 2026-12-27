#!/usr/bin/env python3
"""Checks which market-data sources work from THIS computer or server.

Run:            python3 tools/probe_sources.py

Read-only market data. It has no order functions. Keys come from the environment and
are never printed or saved. Standard library only.
"""
import json, sys, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "market-data-probe/1.0", "Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.load(r)

def ago(ms): return f"{max(0, time.time() - ms/1000):.0f}s ago"

def binance_candles():
    k = get("https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1m&limit=2")
    return f"BTCUSDT 1m, newest candle opened {ago(k[-1][0])}"
def binance_funding():
    f = get("https://fapi.binance.com/fapi/v1/fundingRate?symbol=BTCUSDT&limit=1")[0]
    return f"last funding {float(f['fundingRate'])*100:.4f}%"
def binance_oi_history():
    d = get("https://fapi.binance.com/futures/data/openInterestHist?symbol=BTCUSDT&period=1h&limit=2")
    return f"{len(d)} open interest records"
def bybit_candles():
    d = get("https://api.bybit.com/v5/market/kline?category=linear&symbol=BTCUSDT&interval=1&limit=2")
    if d["retCode"]: raise RuntimeError(d["retMsg"])
    return f"BTCUSDT 1m, newest candle opened {ago(int(d['result']['list'][0][0]))}"
def bybit_oi_two_years():
    t = int((time.time() - 730*86400) * 1000)
    d = get(f"https://api.bybit.com/v5/market/open-interest?category=linear&symbol=BTCUSDT&intervalTime=1d&startTime={t}&endTime={t+5*86400000}&limit=5")
    if d["retCode"] or not d["result"]["list"]: raise RuntimeError("no open interest from two years ago")
    return "open interest history goes back at least 2 years"
def binance_files():
    day = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%d")
    url = f"https://data.binance.vision/data/futures/um/daily/klines/BTCUSDT/1h/BTCUSDT-1h-{day}.zip"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "market-data-probe/1.0"}), timeout=20) as r:
        return f"history file for {day}, {len(r.read()):,} bytes"
def okx_candles():
    d = get("https://www.okx.com/api/v5/market/candles?instId=BTC-USDT-SWAP&bar=1m&limit=2")
    if d["code"] != "0": raise RuntimeError(d["msg"])
    return f"BTC-USDT-SWAP 1m, newest candle opened {ago(int(d['data'][0][0]))}"
CHECKS = [("Binance candles", binance_candles), ("Binance funding", binance_funding), ("Binance open interest", binance_oi_history),
          ("Binance history files", binance_files), ("OKX candles", okx_candles),
          ("Bybit candles", bybit_candles), ("Bybit open interest history", bybit_oi_two_years)]

def explain(e):
    if isinstance(e, urllib.error.HTTPError):
        return {451: "blocked in this country or by this hosting provider (HTTP 451)", 403: "refused (HTTP 403): region, plan or key not allowed",
                401: "key or token not accepted (HTTP 401)", 429: "too many requests (HTTP 429)"}.get(e.code, f"HTTP {e.code}")
    return str(getattr(e, "reason", e))

def main():
    ok, live_crypto = 0, False
    for name, fn in CHECKS:
        try: msg = fn(); state = "SKIP" if msg is None else "OK"; msg = msg or "no key set"
        except Exception as e: state, msg = "FAIL", explain(e)
        ok += state == "OK"; live_crypto |= state == "OK" and name.endswith(" candles") and not name.startswith("Up")
        print(f"[{state:4}] {name:28} {msg}")
    print(f"\n{ok} source checks passed. Live crypto data: {'available' if live_crypto else 'NOT available from here'}.")
    return 0 if live_crypto else 1

if __name__ == "__main__": sys.exit(main())
