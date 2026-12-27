"""Read-only CoinSwitch PRO connector.

CoinSwitch's documentation offers no read-only key, so a key may be able to trade.
This client therefore can only GET the paths in READ_PATHS, plus one list that CoinSwitch answers only to a POST: your open
futures orders. That request can carry nothing but the exchange, a page size and a time range, so it cannot describe an order.
Docs: https://api-trading.coinswitch.co
"""
import asyncio
import re
import time
from collections import defaultdict, deque

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

BASE_URL = "https://coinswitch.co"
TIME = "/trade/api/v2/time"
PORTFOLIO = "/trade/api/v2/user/portfolio"
FUTURES_WALLET = "/trade/api/v2/futures/wallet_balance"
FUTURES_POSITIONS = "/trade/api/v2/futures/positions"
FUTURES_FILLS = "/trade/api/v2/futures/user_trades"
SPOT_ORDERS = "/trade/api/v2/orders"
TICKER = "/trade/api/v2/24hr/ticker"
FUTURES_OPEN_ORDERS = "/trade/api/v2/futures/orders/open"
READ_PATHS = frozenset({TIME, PORTFOLIO, SPOT_ORDERS, TICKER, FUTURES_WALLET, FUTURES_POSITIONS, FUTURES_FILLS})
LIST_FIELDS = frozenset({"exchange", "limit", "from_time", "to_time"})

DAY_MS = 86_400_000
PAGE = 200                      # largest page CoinSwitch allows for fills
CALLS_PER_MINUTE = 18           # futures endpoints allow 20 a minute each
MOST_SYMBOLS = 8                # positions are asked for one symbol at a time


class CoinSwitchError(Exception):
    def __init__(self, code: str, message: str, status: int = 0, said: str = ""):
        super().__init__(message)
        self.code, self.message, self.status, self.said = code, message, status, said


def clean(key: str) -> str:
    """Copying often adds spaces, line breaks, quotes or 0x."""
    return "".join(key.split()).strip("\"'").removeprefix("0x")


def load_key(api_key: str, secret_key: str) -> tuple[Ed25519PrivateKey, bool]:
    """The signing key, and whether the two keys look like one pair. CoinSwitch has the last word on that."""
    if not api_key or not secret_key:
        raise CoinSwitchError("not_connected", "No CoinSwitch keys are set yet.")
    try:
        secret, public = bytes.fromhex(secret_key), bytes.fromhex(api_key)
        key = Ed25519PrivateKey.from_private_bytes(secret[:32] if len(secret) == 64 else secret)
    except ValueError:
        raise CoinSwitchError("bad_keys", "The keys are not in the expected format. Each one is 64 characters, using 0-9 and a-f. Check that nothing was cut off when you copied them.") from None
    return key, key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw) == public


def listed(data, *names) -> list[dict]:
    """The records in an answer. Real answers do not always have the documented layout: a list can come bare, inside a
    named box, keyed by symbol or exchange, or as null when it is empty."""
    if not data:
        return []
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for name in (*names, "data", "list", "items", "result", "rows"):
            if name in data and (data[name] is None or isinstance(data[name], (list, dict))):
                return listed(data[name], *names)
        if any(k in data for k in ("symbol", "currency", "order_id", "position_id")):
            return [data]
        if all(v is None or isinstance(v, (list, dict)) for v in data.values()):
            return [x for v in data.values() for x in listed(v, *names)]
        if not any(isinstance(v, (list, dict)) for v in data.values()):
            return []                                       # only counters and cursors, so an empty page
    raise CoinSwitchError("unexpected", "CoinSwitch sent an answer in an unexpected format.")


def amount(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def outline(x, deep=0):
    """Field names and types only, never a value. Used in the report you can send to get help."""
    if isinstance(x, dict):
        return {("SYMBOL" if re.fullmatch(r"[A-Z0-9]{2,}([/_-][A-Z0-9]+)?", str(k)) else str(k)): outline(v, deep + 1) for k, v in list(x.items())[:40]} if deep < 5 else "more"
    if isinstance(x, list):
        return [f"{len(x)} items", outline(x[0], deep + 1)] if x else "empty list"
    return "null" if x is None else "empty text" if x == "" else type(x).__name__


class CoinSwitchClient:
    def __init__(self, api_key: str, secret_key: str, transport: httpx.AsyncBaseTransport | None = None):
        api_key, secret_key = clean(api_key), clean(secret_key)
        self._key, self._pair = load_key(api_key, secret_key)
        self._api_key = api_key
        self._all_positions = True              # until CoinSwitch says that it wants a symbol
        self._offset_ms: int | None = None
        self._calls: dict[str, deque] = defaultdict(deque)
        self._http = httpx.AsyncClient(base_url=BASE_URL, timeout=15, transport=transport,
                                       headers={"User-Agent": "trading-analyst/0.1", "Content-Type": "application/json"})

    def __repr__(self) -> str:
        return "CoinSwitchClient(keys hidden)"

    async def close(self) -> None:
        await self._http.aclose()

    async def _wait_turn(self, path: str) -> None:
        """Stay inside CoinSwitch's limits. The long trade history may wait. Everything else says so at once."""
        calls = self._calls[path]
        while True:
            now = time.monotonic()
            while calls and now - calls[0] >= 60:
                calls.popleft()
            if len(calls) < CALLS_PER_MINUTE:
                calls.append(now)
                return
            wait = 60 - (now - calls[0])
            if path != FUTURES_FILLS and wait > 3:
                raise CoinSwitchError("too_many", f"CoinSwitch allows a limited number of requests a minute. This updates again in {wait:.0f} seconds.")
            await asyncio.sleep(wait)

    async def _get(self, path: str, params: dict | None = None):
        if path not in READ_PATHS:
            raise PermissionError(f"{path} is not on the read-only list")
        return await self._ask("GET", path, params, None)

    async def _list_open_futures_orders(self, body: dict):
        if not set(body) <= LIST_FIELDS:
            raise PermissionError("Only the exchange, page size and time range may be sent")
        return await self._ask("POST", FUTURES_OPEN_ORDERS, None, body)

    async def _ask(self, method: str, path: str, params: dict | None, body: dict | None):
        if not (method == "GET" and path in READ_PATHS and body is None or method == "POST" and path == FUTURES_OPEN_ORDERS and set(body) <= LIST_FIELDS):
            raise PermissionError(f"{method} {path} is not allowed")
        full = path + ("?" + "&".join(f"{k}={v}" for k, v in params.items()) if params else "")
        headers = {}
        if path != TIME:
            if self._offset_ms is None:                 # use CoinSwitch's clock, not this computer's
                server = await self._get(TIME)
                self._offset_ms = int(server["serverTime"]) - int(time.time() * 1000)
            await self._wait_turn(path)
            epoch = str(int(time.time() * 1000) + self._offset_ms)
            headers = {"X-AUTH-APIKEY": self._api_key, "X-AUTH-EPOCH": epoch,
                       "X-AUTH-SIGNATURE": self._key.sign((method + full + epoch).encode()).hex()}
        try:
            r = await (self._http.get(full, headers=headers) if body is None else self._http.post(FUTURES_OPEN_ORDERS, json=body, headers=headers))
        except httpx.HTTPError:
            raise CoinSwitchError("unreachable", "Could not reach CoinSwitch. Check your internet connection.") from None
        if r.status_code >= 300:
            try:
                said = str(r.json().get("message") or "")[:160]
            except (ValueError, AttributeError):
                said = ""
            quote = f' It said: "{said}"' if said else ""
            if r.status_code == 401:
                self._offset_ms = None
                hint = "" if self._pair else " The API key and secret key do not look like one pair, so copy both again from the same place."
                raise CoinSwitchError("refused", f"CoinSwitch refused the key.{quote}{hint}", 401, said)
            if r.status_code == 429:
                raise CoinSwitchError("too_many", "CoinSwitch asked us to slow down. Wait a minute and refresh.", 429, said)
            raise CoinSwitchError("coinswitch_error", f"CoinSwitch returned an error (HTTP {r.status_code}).{quote}", r.status_code, said)
        try:
            answer = r.json()
            return answer if path == TIME else answer["data"]
        except (ValueError, KeyError, TypeError):
            raise CoinSwitchError("unexpected", "CoinSwitch sent an answer in an unexpected format.") from None

    async def portfolio(self) -> list[dict]:
        return listed(await self._get(PORTFOLIO), "portfolio", "holdings", "balances")

    async def spot_orders(self, open_now: bool) -> list[dict]:
        return listed(await self._get(SPOT_ORDERS, {"open": "true", "count": 100} if open_now else {"open": "false", "count": 500}), "orders")

    async def futures_orders(self) -> list[dict]:
        """Open futures orders placed in the last 28 days. CoinSwitch allows 7 days per request."""
        end, seen = int(time.time() * 1000) + (self._offset_ms or 0) + 60_000, {}
        for _ in range(4):
            to = end
            for _ in range(3):
                got = await self._list_open_futures_orders({"exchange": "EXCHANGE_2", "limit": 50, "from_time": end - 7 * DAY_MS, "to_time": to})
                page = listed(got, "orders")
                fresh = [o for o in page if o["order_id"] not in seen]
                seen.update((o["order_id"], o) for o in page)
                if len(page) < 50 or not fresh or not isinstance(got, dict) or not got.get("cursor"):
                    break
                to = int(got["cursor"])
            end -= 7 * DAY_MS
        return list(seen.values())

    async def usdt_in_rupees(self) -> str | None:
        rows = listed(await self._get(TICKER, {"exchange": "coinswitchx", "symbol": "USDT/INR"}))
        return rows[0].get("lastPrice") if rows else None

    async def futures(self, also: set[str] = frozenset()) -> tuple[dict, list[dict]]:
        """Wallet and every open position."""
        wallet = await self._get(FUTURES_WALLET)
        wallet = wallet if isinstance(wallet, dict) else {}
        assets = [a for a in wallet.get("asset") or [] if isinstance(a, dict) and a.get("symbol")]
        busy = {str(a["symbol"]).upper() for a in assets if any(amount(a.get(k)) for k in ("position_margin", "blocked_balance"))}
        in_use = any(amount((b.get("balances") or {}).get("total_position_margin")) for b in wallet.get("base_asset_balances") or [] if isinstance(b, dict))
        found = {}

        def add(rows):
            for p in rows:
                found[p.get("position_id") or (p.get("symbol"), p.get("position_side"))] = p
        if self._all_positions:                             # CoinSwitch's own sample asks this way: no symbol means all of them
            try:
                add(listed(await self._get(FUTURES_POSITIONS, {"exchange": "EXCHANGE_2"}), "positions"))
            except CoinSwitchError as e:
                if e.status not in (400, 404, 422):
                    raise
                self._all_positions = False                 # the written documentation says a symbol is needed
        here = {str(p.get("symbol", "")).upper() for p in found.values()}
        if not self._all_positions or busy - here or (in_use and not found):
            if in_use and not busy and not found:           # money is in use but no symbol is named: look at recent trades
                busy = {str(f["symbol"]).upper() for f in (await self.futures_fills(28))[0]}
            for symbol in (sorted(busy - here) + sorted({s.upper() for s in also} - busy - here))[:MOST_SYMBOLS]:
                if re.fullmatch(r"[A-Z0-9]+", symbol):
                    add(listed(await self._get(FUTURES_POSITIONS, {"exchange": "EXCHANGE_2", "symbol": symbol}), "positions"))
        return wallet, list(found.values())

    async def check(self) -> list[dict]:
        """Ask for everything once and report what came back: whether it worked, CoinSwitch's own words, how many records,
        and the names of the fields. No amounts, no prices and no keys."""
        now = int(time.time() * 1000) + (self._offset_ms or 0)
        week = {"exchange": "EXCHANGE_2", "from_time": now - 7 * DAY_MS, "to_time": now}
        out = []
        for name, ask in [("Coins you hold", lambda: self._get(PORTFOLIO)), ("Open coin orders", lambda: self._get(SPOT_ORDERS, {"open": "true", "count": 100})),
                          ("Finished coin orders", lambda: self._get(SPOT_ORDERS, {"open": "false", "count": 500})), ("Futures wallet", lambda: self._get(FUTURES_WALLET)),
                          ("Futures positions", lambda: self._get(FUTURES_POSITIONS, {"exchange": "EXCHANGE_2"})), ("Open futures orders", lambda: self._list_open_futures_orders({**week, "limit": 50})),
                          ("Futures trades, 7 days", lambda: self._get(FUTURES_FILLS, {**week, "limit": 50})), ("USDT price in rupees", lambda: self._get(TICKER, {"exchange": "coinswitchx", "symbol": "USDT/INR"}))]:
            row = {"name": name, "ok": True, "status": 200, "said": "", "count": None, "fields": None}
            try:
                data = await ask()
                row["fields"] = outline(data)
                row["count"] = 1 if name in ("Futures wallet", "USDT price in rupees") else len(listed(data, "orders", "positions", "portfolio"))
            except CoinSwitchError as e:
                row |= {"ok": False, "status": e.status, "said": e.said or e.message}
            out.append(row)
        return out

    async def futures_fills(self, days: int, now_ms: int | None = None) -> tuple[list[dict], bool]:
        """Own fills, newest first, and whether the list is complete. CoinSwitch allows 7 days per request."""
        end = now_ms or int(time.time() * 1000)
        oldest, seen, complete = end - days * DAY_MS, {}, True
        while end > oldest:
            start, to = max(oldest, end - 7 * DAY_MS), end
            while True:
                page = listed(await self._get(FUTURES_FILLS, {"exchange": "EXCHANGE_2", "limit": PAGE, "from_time": start, "to_time": to}), "trades", "fills")
                seen.update((f["trade_id"], f) for f in page)
                if len(page) < PAGE:
                    break
                next_to = int(page[-1]["created_at"]) + 1   # documented paging rule
                if next_to >= to:                           # a full page inside one millisecond: cannot go further
                    complete = False
                    break
                to = next_to
            end = start
        return list(seen.values()), complete
