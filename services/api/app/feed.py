"""Keeps recent candles in memory and refreshes only the newest ones."""
import asyncio
import time

from . import hours
from .config import TIMEFRAMES
from .sources import Alpaca, Binance, Demo, Okx, SourceError, Upstox, Web

STRETCH = {("crypto", 0): 1, ("crypto", 1): 1, ("india", 0): 5.8, ("us", 0): 5.6, ("india", 1): 1.5, ("us", 1): 1.5}      # calendar time per trading time


class Feed:
    def __init__(self, crypto_source="binance", web=None):
        self.web = web or Web()
        self.crypto = {"binance": Binance(self.web), "binance-spot": Binance(self.web, spot=True), "okx": Okx(self.web)}
        self.others = {"india": Upstox(self.web), "us": Alpaca(self.web), "demo": Demo()}
        self.crypto_source, self.gone_spot = crypto_source, ""
        self.cache, self.locks, self.extra = {}, {}, {}

    async def settle(self):
        """Asks Binance futures one question at the start, to learn whether it answers this address."""
        self.gone_spot = ""
        if self.crypto_source == "binance":
            try:
                await asyncio.wait_for(self.crypto["binance"].prices(["BTCUSDT"]), 12)
            except (SourceError, TimeoutError):
                pass
        print(f"Crypto prices from {self.crypto[self.crypto_source].name}.", flush=True)

    @property
    def note(self) -> str:
        """What the screen should say about the crypto source, if anything."""
        relay = "Binance does not answer this server's address, which other websites share. Prices come through your phone or computer, so keep the page open."
        host = "data-api.binance.vision" if self.crypto_source == "binance-spot" else "fapi.binance.com" if self.crypto_source == "binance" else ""
        return " ".join(x for x in (self.gone_spot, relay if self.web.paused.get(host, 0) > time.time() else "") if x)

    def _give_way(self, e) -> bool:
        """Futures were refused for this server and for the owner's device too. Spot prices are used until the next start, and the screen says so."""
        if getattr(e, "code", "") != "blocked":
            return False
        if self.crypto_source == "binance":
            self.crypto_source, self.gone_spot = "binance-spot", "Binance futures did not answer, so these are Binance spot prices."
            print(self.gone_spot, flush=True)
            return True
        return bool(self.gone_spot)                         # another request already switched

    async def _or_spot(self, market, work):
        try:
            return await work()
        except SourceError as e:
            if market != "crypto" or not self._give_way(e):
                raise
            return await work()

    def adapter(self, market, demo=False):
        if demo:
            return self.others["demo"]
        return self.crypto[self.crypto_source] if market == "crypto" else self.others[market]

    @staticmethod
    def start_for(market, tf, now, candles=500):
        """History starts at a fixed point that moves only every 500 candles, so zones do not shift with each new one."""
        size = TIMEFRAMES[tf] * candles * STRETCH[(market, int(tf in ("1D", "1W")))]
        return max(0, now // size * size - 2 * size)

    async def series(self, market, symbol, tf, demo=False, max_age=None):
        return await self._or_spot(market, lambda: self._series(market, symbol, tf, demo, max_age))

    async def _series(self, market, symbol, tf, demo=False, max_age=None):
        """(closed candles, forming candle or None, time of last answer)"""
        a, now = self.adapter(market, demo), self.web.now()
        max_age = a.pace * 0.8 if max_age is None else max_age
        k = (a.name, market, symbol, tf)
        async with self.locks.setdefault(k, asyncio.Lock()):
            row, start = self.cache.get(k), self.start_for(market, tf, now)
            if row and row["start"] == start and time.time() - row["asked"] < max_age:
                return row["closed"], row["forming"], row["asked"]
            fresh = not row or row["start"] != start
            since = start if fresh or not row["closed"] else row["closed"][-1][0]
            got = await a.candles(symbol, tf, since)
            if not got and fresh:
                raise SourceError("empty", f"{a.name} has no candles for {symbol} on {tf}.")
            old = [] if fresh else [c for c in row["closed"] if c[0] < (got[0][0] if got else 9e99)]
            now = self.web.now() - a.delay
            closed = old + [c for c in got if c[6] <= now]
            forming = next((c for c in reversed(got) if c[6] > now), None)
            self.cache[k] = {"start": start, "closed": closed, "forming": forming, "asked": time.time()}
            return closed, forming, time.time()

    async def history(self, market, symbol, tf, days):
        return await self._or_spot(market, lambda: self._history(market, symbol, tf, days))

    async def _history(self, market, symbol, tf, days):
        a = self.adapter(market)
        got = await a.candles(symbol, tf, self.web.now() - days * 86400)
        return [c for c in got if c[6] <= self.web.now() - a.delay]

    async def funding(self, market, symbol, days, demo=False):
        return await self._or_spot(market, lambda: self._funding(market, symbol, days, demo))

    async def _funding(self, market, symbol, days, demo=False):
        a = self.adapter(market, demo)
        return await self._keep(("funding", a.name, symbol, days), 600, lambda: a.funding(symbol, time.time() - days * 86400))

    async def open_interest(self, market, symbol, demo=False):
        return await self._or_spot(market, lambda: self._open_interest(market, symbol, demo))

    async def _open_interest(self, market, symbol, demo=False):
        a = self.adapter(market, demo)
        return await self._keep(("oi", a.name, symbol), 300, lambda: a.open_interest(symbol))

    async def _keep(self, k, seconds, work):
        old = self.extra.get(k)
        if old and time.time() - old[0] < seconds:
            return old[1]
        value = await work()
        self.extra[k] = (time.time(), value)
        return value

    def label(self, market, tf, last_close, asked, demo=False):
        """Worked out from facts, never guessed by the screen."""
        if demo:
            return "DEMO", "Made-up prices"
        now, a = self.web.now(), self.adapter(market)
        open_now = hours.state(market, now)["open"]
        if time.time() - asked > 60:
            return "STALE", "No recent answer from the source"
        if not open_now:
            return "CLOSED", "The market is closed. These are the last prices"
        if a.delay:
            return "DELAYED", f"{a.delay // 60} minutes old"
        if tf not in ("1D", "1W") and now - last_close > 1.5 * TIMEFRAMES[tf]:
            return "STALE", "The source has stopped sending new candles"
        return "LIVE", "Refreshed every second" if a.pace <= 1 else f"Refreshed every {a.pace:.0f} seconds"

    def wait(self, market, demo=False):
        """Seconds until the page should ask for the next price."""
        a = self.adapter(market, demo)
        return a.pace if demo or hours.state(market, self.web.now())["open"] else 60

    async def prices(self, market, symbols):
        return await self._or_spot(market, lambda: self._prices(market, symbols))

    async def _prices(self, market, symbols):
        """Newest price of each symbol, for the Home screen: {symbol: price}. One symbol failing does not hide the others."""
        a = self.adapter(market)
        if hasattr(a, "prices"):
            return await self._keep(("prices", a.name, tuple(symbols)), a.pace * 0.8, lambda: a.prices(symbols))
        out = {}
        for s in symbols:
            try:
                closed, forming, _ = await self.series(market, s, "15m", max_age=20 if market == "india" else 60)
                out[s] = (forming or closed[-1])[4]
            except SourceError:
                pass
        return out
