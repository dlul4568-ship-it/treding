"""Market data adapters. Each source is one class with the same methods, so any of them can be replaced.

They can only read (GET). A failure is an error on screen: nothing here ever falls back to demo data.
"""
import asyncio
import json
import math
import random
import re
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Protocol
from urllib.parse import quote, urlencode, urlsplit

import httpx

from . import hours
from .config import TIMEFRAMES, key

INDIA = {"NIFTY 50": "NSE_INDEX|Nifty 50", "BANKNIFTY": "NSE_INDEX|Nifty Bank", "SENSEX": "BSE_INDEX|SENSEX", "RELIANCE": "NSE_EQ|INE002A01018",
         "HDFCBANK": "NSE_EQ|INE040A01034", "ICICIBANK": "NSE_EQ|INE090A01021", "TCS": "NSE_EQ|INE467B01029", "INFY": "NSE_EQ|INE009A01021", "SBIN": "NSE_EQ|INE062A01020"}


class SourceError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class MarketAdapter(Protocol):
    name: str
    delay: int                      # seconds behind the market
    pace: float                     # seconds between two price updates, chosen to stay well inside the source's limits

    def has_volume(self, symbol: str) -> bool: ...
    async def candles(self, symbol: str, tf: str, start: float) -> list[tuple]: ...     # oldest first, may end with the forming one
    async def funding(self, symbol: str, start: float) -> list[tuple]: ...              # [(time, rate)]
    async def open_interest(self, symbol: str) -> dict | None: ...


class Device:
    """Your phone or computer as a helper. Binance pauses addresses that ask too much, and on free hosting many websites share one address.
    A signed-in page then reads the same public prices itself and hands them over. Only these hosts, only reading."""
    HOSTS = ("fapi.binance.com", "data-api.binance.vision")

    def __init__(self):
        self.jobs, self.open, self.seen, self.count, self.bell = deque(), {}, 0.0, 0, asyncio.Event()

    def here(self) -> bool:
        return time.time() - self.seen < 30

    async def work(self, seconds=20) -> list[dict]:
        """Waits until there is something to fetch, so the page does not have to keep asking."""
        self.seen = time.time()
        if not self.jobs:
            self.bell.clear()
            try:
                await asyncio.wait_for(self.bell.wait(), seconds)
            except TimeoutError:
                pass
        self.seen = time.time()
        return [self.jobs.popleft() for _ in range(min(6, len(self.jobs)))]

    async def ask(self, url: str) -> tuple[int, str]:
        self.count += 1
        number, answer = self.count, asyncio.get_running_loop().create_future()
        self.open[number] = answer
        self.jobs.append({"id": number, "url": url})
        self.bell.set()
        try:
            return await asyncio.wait_for(answer, 20)
        except TimeoutError:
            raise SourceError("waiting", "Your device did not hand over the prices in time. Trying again.") from None
        finally:
            del self.open[number]

    def answer(self, number: int, status: int, text: str):
        self.seen = time.time()
        if number in self.open and not self.open[number].done():
            self.open[number].set_result((status, text))


class Web:
    """The only way out to a data source: a GET request."""
    def __init__(self, transport=None):
        self.http = httpx.AsyncClient(timeout=20, transport=transport, headers={"User-Agent": "trading-analyst/1.0", "Accept": "application/json"})
        self.ahead, self.device, self.paused = 0.0, Device(), {}            # paused: {host: until when this server's address must not ask}

    def now(self) -> float:
        """The real time. A computer clock that is minutes wrong would otherwise freeze the newest candle."""
        return time.time() + self.ahead

    def _check_clock(self, r):
        try:
            wrong = parsedate_to_datetime(r.headers["date"]).timestamp() + 0.5 - time.time()
        except (KeyError, ValueError, TypeError):
            return
        self.ahead = wrong if abs(wrong) > 3 else 0.0

    async def _through_device(self, url, params, who):
        if not self.device.here():
            raise SourceError("waiting", f"{who} does not answer this server's address. Prices arrive through your phone or computer while this page is open.")
        status, text = await self.device.ask(url + ("?" + urlencode(params) if params else ""))
        if status != 200:                                   # 0: the browser was not allowed to read the answer
            raise SourceError("blocked" if status in (0, 403, 418, 451) else "source_error", f"{who} did not answer your device (HTTP {status}).")
        try:
            return json.loads(text)
        except ValueError:
            raise SourceError("unexpected", f"{who} sent an answer in an unexpected format.") from None

    async def json(self, url: str, params=None, headers=None, who="The data source"):
        host = urlsplit(url).hostname
        if self.paused.get(host, 0) > time.time():
            return await self._through_device(url, params, who)
        for attempt in range(3):
            try:
                r = await self.http.get(url, params=params, headers=headers)
            except httpx.HTTPError:
                if attempt < 2:
                    await asyncio.sleep(1 + attempt)
                    continue
                raise SourceError("unreachable", f"{who} could not be reached. Check your internet connection.") from None
            if r.status_code == 429 and attempt < 2:
                await asyncio.sleep(3 * (attempt + 1))
                continue
            break
        self._check_clock(r)
        if host in Device.HOSTS and r.status_code in (418, 451, 403):
            until = re.search(r"banned until (\d{13})", r.text)
            self.paused[host] = max(int(until[1]) / 1000 if until else 0, time.time() + (300 if r.status_code == 418 else 86400))
            print(f"{who} refuses this server's address (HTTP {r.status_code}). Prices now come through the owner's device.", flush=True)
            return await self._through_device(url, params, who)
        if r.status_code in (401, 403):
            raise SourceError("refused", f"{who} refused the key or plan (HTTP {r.status_code}).")
        if r.status_code == 429:
            raise SourceError("too_many", f"{who} asked us to slow down. Wait a minute.")
        if r.status_code >= 400:
            print(f"{who} answered HTTP {r.status_code} to {r.request.url.path}: {r.text[:140]!r}", flush=True)
            raise SourceError("source_error", f"{who} returned an error (HTTP {r.status_code}).")
        try:
            return r.json()
        except ValueError:
            raise SourceError("unexpected", f"{who} sent an answer in an unexpected format.") from None


def tidy(rows: list[tuple]) -> list[tuple]:
    """Oldest first, no repeats, and no impossible candles."""
    good = {r[0]: r for r in rows if all(math.isfinite(x) for x in r) and 0 < r[3] <= min(r[1], r[4]) and r[2] >= max(r[1], r[4]) and r[5] >= 0}
    return [good[t] for t in sorted(good)]


class Binance:
    delay, pace = 0, 1.0

    def __init__(self, web: Web, spot=False):
        self.web, self.spot = web, spot
        self.name = "Binance spot" if spot else "Binance futures"
        self.url = "https://data-api.binance.vision/api/v3/klines" if spot else "https://fapi.binance.com/fapi/v1/klines"
        self.page = 1000 if spot else 1500

    def has_volume(self, symbol):
        return True

    async def candles(self, symbol, tf, start):
        out, cur, step = [], int(start * 1000), TIMEFRAMES[tf]
        while True:
            limit = min(self.page, max(2, int((self.web.now() - cur / 1000) / step) + 3))       # small requests cost less of the limit
            rows = await self.web.json(self.url, {"symbol": symbol, "interval": tf.replace("D", "d").replace("W", "w"), "startTime": cur, "limit": limit}, who=self.name)
            out += [(r[0] / 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]), r[0] / 1000 + step) for r in rows]
            if len(rows) < limit:
                return tidy(out)
            cur = rows[-1][0] + 1

    async def prices(self, symbols):
        if self.spot:
            rows = await self.web.json("https://data-api.binance.vision/api/v3/ticker/price", {"symbols": json.dumps(symbols, separators=(",", ":"))}, who=self.name)
        else:
            rows = await self.web.json("https://fapi.binance.com/fapi/v1/ticker/price", who=self.name)
        return {r["symbol"]: float(r["price"]) for r in rows if r["symbol"] in symbols}

    async def funding(self, symbol, start):
        if self.spot:
            return []
        out, cur = [], int(start * 1000)
        while True:
            rows = await self.web.json("https://fapi.binance.com/fapi/v1/fundingRate", {"symbol": symbol, "startTime": cur, "limit": 1000}, who=self.name)
            out += [(r["fundingTime"] / 1000, float(r["fundingRate"])) for r in rows]
            if len(rows) < 1000:
                return out
            cur = rows[-1]["fundingTime"] + 1

    async def open_interest(self, symbol):
        if self.spot:
            return None
        rows = await self.web.json("https://fapi.binance.com/futures/data/openInterestHist", {"symbol": symbol, "period": "1h", "limit": 25}, who=self.name)
        return {"now": float(rows[-1]["sumOpenInterest"]), "before": float(rows[0]["sumOpenInterest"]), "hours": len(rows) - 1} if len(rows) > 1 else None


class Okx:
    name, delay, pace = "OKX futures", 0, 1.0
    root = "https://www.okx.com/api/v5/"

    def __init__(self, web: Web):
        self.web = web

    def has_volume(self, symbol):
        return True

    async def _get(self, path, **params):
        body = await self.web.json(self.root + path, params, who=self.name)
        if body.get("code") != "0":
            raise SourceError("source_error", f"{self.name}: {body.get('msg') or 'unknown error'}")
        return body["data"]

    @staticmethod
    def _id(symbol):
        return symbol.removesuffix("USDT") + "-USDT-SWAP"

    async def candles(self, symbol, tf, start):
        bar = {"1h": "1H", "4h": "4H", "1D": "1Dutc", "1W": "1Wutc"}.get(tf, tf)
        step, out, path, after = TIMEFRAMES[tf], [], "market/candles", {}
        need = min(300, max(2, int((self.web.now() - start) / step) + 3))
        while True:
            rows = await self._get(path, instId=self._id(symbol), bar=bar, limit=need, **after)
            out += [(int(r[0]) / 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[6]), int(r[0]) / 1000 + step) for r in rows]
            if not rows or int(rows[-1][0]) / 1000 <= start:
                return [c for c in tidy(out) if c[0] >= start]
            path, after, need = "market/history-candles", {"after": rows[-1][0]}, 300
            await asyncio.sleep(0.12)

    async def prices(self, symbols):
        got = await asyncio.gather(*(self._get("market/ticker", instId=self._id(s)) for s in symbols))
        return {s: float(rows[0]["last"]) for s, rows in zip(symbols, got) if rows}

    async def funding(self, symbol, start):
        out, after = [], {}
        while True:                                         # OKX keeps about three months
            rows = await self._get("public/funding-rate-history", instId=self._id(symbol), limit=400, **after)
            out += [(int(r["fundingTime"]) / 1000, float(r["realizedRate"] or r["fundingRate"])) for r in rows]
            if len(rows) < 100 or out[-1][0] <= start:
                return sorted(x for x in set(out) if x[0] >= start)
            after = {"after": rows[-1]["fundingTime"]}
            await asyncio.sleep(0.25)

    async def open_interest(self, symbol):
        rows = await self._get("rubik/stat/contracts/open-interest-history", instId=self._id(symbol), period="1H", limit=25)
        return {"now": float(rows[0][2]), "before": float(rows[-1][2]), "hours": len(rows) - 1} if len(rows) > 1 else None


class Upstox:
    """India. Uses the read-only Analytics Token."""
    name, delay, pace = "Upstox", 0, 3.0

    def __init__(self, web: Web):
        self.web = web

    def _key(self, symbol):
        found = INDIA.get(symbol) or (symbol if "|" in symbol else None)
        if not found:
            raise SourceError("unknown_symbol", f"{symbol} is not in the list. Add Indian shares as NSE_EQ| followed by the ISIN, such as NSE_EQ|INE002A01018.")
        return quote(found, safe="")

    def has_volume(self, symbol):
        return "INDEX" not in (INDIA.get(symbol) or symbol)

    async def candles(self, symbol, tf, start):
        token = key("UPSTOX_TOKEN")
        if not token:
            raise SourceError("no_key", "Add your free Upstox token to see Indian markets.")
        unit, n, days = {"1m": ("minutes", 1, 28), "5m": ("minutes", 5, 28), "15m": ("minutes", 15, 28), "1h": ("hours", 1, 85), "4h": ("hours", 4, 85),
                         "1D": ("days", 1, 3600), "1W": ("weeks", 1, 3600)}[tf]
        head, base = {"Authorization": "Bearer " + token}, f"https://api.upstox.com/v3/historical-candle/{self._key(symbol)}/{unit}/{n}"
        today_date = hours.day_of("india", self.web.now())
        first, last, rows = hours.day_of("india", start), today_date, []
        while last >= first and not (first == today_date and tf not in ("1D", "1W")):       # today's candles come from the intraday address below
            begin = max(first, last - timedelta(days=days))
            rows += (await self.web.json(f"{base}/{last}/{begin}", headers=head, who=self.name))["data"]["candles"]
            last = begin - timedelta(days=1)
        if tf != "1W":
            today = f"https://api.upstox.com/v3/historical-candle/intraday/{self._key(symbol)}/{unit}/{n}"
            rows += (await self.web.json(today, headers=head, who=self.name))["data"]["candles"]
        return tidy([self._row(r, tf) for r in rows])

    def _row(self, r, tf):
        t = datetime.fromisoformat(r[0]).timestamp()
        return (t, *(float(x) for x in r[1:6]), closes_at("india", t, tf))

    async def funding(self, symbol, start):
        return []

    async def open_interest(self, symbol):
        return None


def closes_at(market, t, tf):
    """When a stock candle is finished: at its length, or when the market closes if that comes first."""
    day = hours.day_of(market, t)
    if tf == "1W":
        day += timedelta(days=4 - day.weekday())
    s = hours.session(market, day)
    if tf in ("1D", "1W"):
        while not s:
            day -= timedelta(days=1)
            s = hours.session(market, day)
        return s[1]
    return min(t + TIMEFRAMES[tf], s[1]) if s else t + TIMEFRAMES[tf]


class Alpaca:
    """US shares and ETFs, all exchanges, 15 minutes old (free plan). Regular session only."""
    name, delay, pace = "Alpaca", 900, 15.0

    def __init__(self, web: Web):
        self.web = web

    def has_volume(self, symbol):
        return True

    async def candles(self, symbol, tf, start):
        k, s = key("ALPACA_KEY"), key("ALPACA_SECRET")
        if not (k and s):
            raise SourceError("no_key", "Add your free Alpaca keys to see US markets.")
        unit = {"1m": "1Min", "5m": "5Min", "15m": "15Min", "1h": "30Min", "4h": "30Min", "1D": "1Day", "1W": "1Week"}[tf]

        def text(t):
            return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        params = {"timeframe": unit, "feed": "sip", "adjustment": "split", "limit": 10000, "start": text(start), "end": text(self.web.now() - 960)}
        rows = []
        while True:
            body = await self.web.json(f"https://data.alpaca.markets/v2/stocks/{quote(symbol)}/bars", params, {"APCA-API-KEY-ID": k, "APCA-API-SECRET-KEY": s}, self.name)
            rows += body.get("bars") or []
            if not body.get("next_page_token"):
                break
            params["page_token"] = body["next_page_token"]
        raw = [(datetime.fromisoformat(b["t"].replace("Z", "+00:00")).timestamp(), *(float(b[x]) for x in "ohlcv")) for b in rows]
        if tf in ("1D", "1W"):
            return tidy([(*r, closes_at("us", r[0], tf)) for r in raw])
        return tidy(self.group(raw, tf))

    @staticmethod
    def group(raw, tf):
        """Regular-session bars, joined into 1h or 4h candles that start at the market open."""
        step, out = TIMEFRAMES[tf], {}
        for t, o, h, lo, c, v in raw:
            s = hours.session("us", hours.day_of("us", t))
            if not s or not s[0] <= t < s[1]:
                continue
            begin = s[0] + (t - s[0]) // step * step
            old = out.get(begin)
            out[begin] = (begin, o, h, lo, c, v, min(begin + step, s[1])) if not old else (begin, old[1], max(old[2], h), min(old[3], lo), c, old[5] + v, old[6])
        return list(out.values())

    async def funding(self, symbol, start):
        return []

    async def open_interest(self, symbol):
        return None


class Demo:
    """Made-up prices for trying the screens. Always labelled DEMO, never logged, never used in statistics."""
    name, delay, pace = "Made-up data", 0, 5.0
    def __init__(self):
        self.runs = {}                                      # each made-up chart goes on from where it stopped

    base = {"BTCUSDT": 50000, "ETHUSDT": 1700, "SOLUSDT": 130, "NIFTY 50": 25000, "BANKNIFTY": 56000, "SPY": 650}

    def has_volume(self, symbol):
        return not symbol.startswith(("NIFTY", "BANK", "SENSEX"))

    async def candles(self, symbol, tf, start):
        step, now, base = TIMEFRAMES[tf], time.time(), self.base.get(symbol, 100)
        t, x, drift, rnd, out = self.runs.get((symbol, tf)) or (start // step * step, 0.0, 0.0, random.Random(symbol + tf), [])
        size = 0.004 * (step / 3600) ** 0.4
        while t <= now:
            drift = 0.95 * drift + rnd.gauss(0, size * 0.12)
            o, x = x, x * 0.995 + drift + rnd.gauss(0, size)
            hi, lo = max(o, x) + abs(rnd.gauss(0, size * 0.5)), min(o, x) - abs(rnd.gauss(0, size * 0.5))
            out.append((t, *(base * math.exp(y) for y in (o, hi, lo, x)), 100 * (1 + 40 * abs(x - o)) * rnd.uniform(0.5, 1.6), t + step))
            t += step
        self.runs[(symbol, tf)] = (t, x, drift, rnd, out)
        return [c for c in tidy(out) if c[0] >= start]

    async def funding(self, symbol, start):
        return []

    async def open_interest(self, symbol):
        return None
