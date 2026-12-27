"""The web app and its API. It listens on this computer only. On a server, Caddy stands in front with HTTPS and a login is required."""
import asyncio
import json
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import demo as sample
from . import hours, insight, login
from .coinswitch import CoinSwitchClient, CoinSwitchError, clean
from .config import DEFAULTS, LIMITS, TIMEFRAMES, VERSION, key, save_keys
from .portfolio import closed_futures, futures_report, orders_report, overall, sold_coins, spot_report
from .service import KEYS, Service
from .sources import INDIA, SourceError

STATIC = Path(__file__).parent / "static"
WATCH = True                    # the background scan; tests switch it off
CLOSED_DAYS = 90                # how far back closed futures trades are read
REUSE_SECONDS = 20              # protects CoinSwitch's limits when several tabs are open; memory only


class Portfolio:
    def __init__(self):
        self.client: CoinSwitchClient | None = None
        self.keys: tuple[str, str] | None = None
        self.old: list[CoinSwitchClient] = []
        self.transport = None                   # tests put a stand-in for CoinSwitch here
        self.locks: dict[str, asyncio.Lock] = {}
        self.recent: dict[str, tuple[float, dict]] = {}
        self.trades: tuple[float, list, bool] | None = None

    def connect(self) -> CoinSwitchClient:
        """New keys take effect at once. The old client is closed at the end, because another request may still be using it."""
        now = (key("COINSWITCH_API_KEY"), key("COINSWITCH_SECRET_KEY"))
        if self.client is None or (self.keys is not None and now != self.keys):
            fresh = CoinSwitchClient(*now, transport=self.transport)
            if self.client:
                self.old.append(self.client)
            self.client, self.keys, self.recent, self.trades = fresh, now, {}, None
        return self.client

    async def reuse(self, name: str, build, fresh: bool = False) -> dict:
        """Failures are kept for a moment too, so a part that does not work cannot use up CoinSwitch's request limit."""
        async with self.locks.setdefault(name, asyncio.Lock()):
            when, result = self.recent.get(name, (0, None))
            if result is None or time.monotonic() - when > (3 if fresh else REUSE_SECONDS):
                result = await build()
                self.recent[name] = (time.monotonic(), result)
            return result

    async def fills(self) -> tuple[list, bool]:
        """Your futures fills of the last 90 days, read again at most every 5 minutes because it takes 13 requests."""
        if self.trades is None or time.monotonic() - self.trades[0] > 300:
            self.trades = (time.monotonic(), *await self.connect().futures_fills(CLOSED_DAYS))
        return self.trades[1], self.trades[2]

    async def disconnect(self) -> None:
        for client in (*self.old, *([self.client] if self.client else [])):
            await client.close()
        self.client, self.old = None, []


def stamp(label: str, **parts) -> dict:
    return {"label": label, "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **parts}


async def attempt(work) -> dict:
    """One part failing must not hide the other, and must never look like a zero."""
    try:
        return {"ok": True, **await work}
    except CoinSwitchError as e:
        return {"ok": False, "code": e.code, "message": e.message}
    except (KeyError, TypeError, AttributeError, ValueError, ArithmeticError, RuntimeError):
        return {"ok": False, "code": "unexpected", "message": "CoinSwitch sent an answer in an unexpected format. Press Check connection and send me the report."}


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.portfolio = Portfolio()
    app.state.service = Service()
    app.state.door = login.Door(app.state.service.store)
    task = asyncio.create_task(app.state.service.watch()) if WATCH else None
    yield
    if task:
        task.cancel()
    await app.state.portfolio.disconnect()


app = FastAPI(title="Trading analysis", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def safe_headers(request: Request, call_next):
    if request.method != "GET" and request.headers.get("x-app") != "1":     # another website cannot add this header
        return JSONResponse({"message": "Not allowed."}, 403)
    path = request.url.path
    inside = not login.ONLINE or path.startswith("/static/") or path in ("/sw.js", "/api/login") or request.app.state.door.knows(request.cookies.get(login.COOKIE))
    if inside:
        response = await call_next(request)
    else:
        response = FileResponse(STATIC / "login.html") if path == "/" else JSONResponse({"code": "sign_in", "message": "Sign in first."}, 401)
    if login.ONLINE:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["X-Robots-Tag"] = "noindex"
    response.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; font-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


# Added last so that it runs first: a wrong host name is refused before anything else happens.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", *login.DOMAINS])    # stops other websites reading this page


@app.get("/")
async def page():
    return FileResponse(STATIC / "index.html")


@app.get("/sw.js")
async def worker():
    return FileResponse(STATIC / "sw.js", media_type="text/javascript")


def let_in(request: Request) -> JSONResponse:
    response = JSONResponse({"ok": True})
    response.set_cookie(login.COOKIE, request.app.state.door.open(request.client.host), max_age=login.DAYS * 86400, secure=True, httponly=True, samesite="lax", path="/")
    return response


@app.post("/api/login")
async def sign_in(request: Request, body: dict):
    door, address = request.app.state.door, request.client.host
    if door.blocked(address):
        return JSONResponse({"message": "Too many wrong tries. Wait 15 minutes and try again."}, 429)
    door.failed(address)                                # counted first, so many tries at once cannot slip through
    if not await asyncio.to_thread(login.is_right, str(body.get("user", ""))[:100], str(body.get("password", ""))):
        return JSONResponse({"message": "That ID or password is not right."}, 403)
    return let_in(request)


@app.post("/api/logout")
async def sign_out(request: Request):
    request.app.state.door.close(request.cookies.get(login.COOKIE))
    response = JSONResponse({"ok": True})
    response.delete_cookie(login.COOKIE, path="/", secure=True, httponly=True)
    return response


@app.post("/api/password")
async def change_password(request: Request, body: dict):
    door, address = request.app.state.door, request.client.host
    if not login.ONLINE:
        raise ValueError("There is no login on your own computer.")
    if login.PLATFORM:
        raise ValueError("Change APP_USER and APP_PASSWORD in your hosting platform's environment settings.")
    if door.blocked(address):
        raise ValueError("Too many wrong tries. Wait 15 minutes and try again.")
    door.failed(address)
    old = str(body.get("old", ""))
    if not await asyncio.to_thread(login.is_right, login.user(), old):
        raise ValueError("Your current password is not right.")
    await asyncio.to_thread(login.set_login, str(body.get("user", "")).strip(), str(body.get("new", "")) or old)
    door.close()                                        # signs out every device
    return let_in(request)


@app.get("/api/portfolio")
async def portfolio(request: Request, demo: bool = False, fresh: bool = False):
    if demo:
        return stamp("DEMO", spot={"ok": True, **spot_report(sample.PORTFOLIO)}, futures={"ok": True, **futures_report(sample.WALLET, sample.POSITIONS)},
                     orders={"ok": True, "list": orders_report(sample.SPOT_OPEN, sample.FUTURES_OPEN), "problem": ""})
    state: Portfolio = request.app.state.portfolio
    try:
        client = state.connect()
    except CoinSwitchError as e:
        return stamp("NOT CONNECTED", code=e.code, message=e.message)

    async def spot():
        return spot_report(await client.portfolio())

    async def orders():
        """Coins and futures are read apart, so one failing still shows the other and says so."""
        got, problems = {"coins": [], "futures": []}, []
        for name, read in (("coins", client.spot_orders(True)), ("futures", client.futures_orders())):
            try:
                got[name] = await read
            except CoinSwitchError as e:
                problems.append(f"Open {name} orders could not be read. {e.message}")
        if len(problems) == 2:
            raise CoinSwitchError("coinswitch_error", " ".join(problems))
        return {"list": orders_report(got["coins"], got["futures"]), "problem": " ".join(problems)}

    async def build():
        async def both():
            placed = await attempt(orders())

            async def futures():
                return futures_report(*await client.futures({o["symbol"] for o in placed.get("list", []) if o["kind"] == "futures"}))
            return placed, await attempt(futures())
        coins, (placed, positions) = await asyncio.gather(attempt(spot()), both())
        parts = {"spot": coins, "futures": positions, "orders": placed}
        return stamp("LIVE" if parts["spot"]["ok"] or parts["futures"]["ok"] else "NO DATA", **parts)

    return await state.reuse("portfolio", build, fresh)


@app.get("/api/coinswitch-check")
async def coinswitch_check(request: Request):
    """What CoinSwitch answers to each request, in a form that is safe to send to someone who helps you."""
    state: Portfolio = request.app.state.portfolio
    try:
        client = state.connect()
        rows = await client.check()
    except CoinSwitchError as e:
        return {"version": VERSION, "rows": [], "message": e.message}
    return {"version": VERSION, "rows": rows, "pair": client._pair, "message": ""}


@app.post("/api/coinswitch-keys")
async def coinswitch_keys(request: Request, body: dict):
    """Try the keys first, then keep them on this computer or server. They are never sent back to the page."""
    api, secret = clean(str(body.get("api_key", ""))), clean(str(body.get("secret_key", "")))
    try:
        trial = CoinSwitchClient(api, secret, transport=request.app.state.portfolio.transport)
    except CoinSwitchError as e:
        raise ValueError(e.message) from None
    try:
        await trial.portfolio()
    except CoinSwitchError as e:
        if e.code == "refused":
            raise ValueError(e.message) from None           # anything else can be a passing problem, so the keys are kept
    finally:
        await trial.close()
    save_keys({"COINSWITCH_API_KEY": api, "COINSWITCH_SECRET_KEY": secret})
    return {"ok": True}


@app.get("/api/overall")
async def overall_result(request: Request, demo: bool = False):
    """Coins held, coins sold, open futures and closed futures in one rupee figure."""
    if demo:
        spot, futures = {"ok": True, **spot_report(sample.PORTFOLIO)}, {"ok": True, **futures_report(sample.WALLET, sample.POSITIONS)}
        sold, closed = {"ok": True, **sold_coins(sample.SPOT_CLOSED, sample.PORTFOLIO)}, {"ok": True, **closed_futures(sample.FILLS, True, futures["positions"])}
        return stamp("DEMO", ok=True, days=CLOSED_DAYS, **overall(spot, sold, futures, closed, sample.RATE), sold=sold, closed=closed)
    state: Portfolio = request.app.state.portfolio
    now = await portfolio(request)
    if "spot" not in now:
        return {**now, "ok": False}
    client = state.connect()

    async def sold():
        rows = await client.portfolio()
        return sold_coins(await client.spot_orders(False) + await client.spot_orders(True), rows)

    async def closed():
        if not now["futures"]["ok"]:
            raise CoinSwitchError(now["futures"]["code"], now["futures"]["message"])
        return closed_futures(*await state.fills(), now["futures"]["positions"])

    async def build():
        parts = {"sold": await attempt(sold()), "closed": await attempt(closed())}
        try:
            rate = await client.usdt_in_rupees()
        except (CoinSwitchError, AttributeError, TypeError):
            rate = None
        result = overall(now["spot"], parts["sold"], now["futures"], parts["closed"], rate)
        return stamp("LIVE" if result["total"] is not None else "NO DATA", ok=result["total"] is not None, days=CLOSED_DAYS, **result, **parts)

    return await state.reuse("overall", build)


# ---------- markets ----------

@app.exception_handler(SourceError)
async def source_problem(request: Request, e: SourceError):
    return JSONResponse({"code": e.code, "message": e.message}, 502)


@app.exception_handler(ValueError)
async def bad_value(request: Request, e: ValueError):
    return JSONResponse({"code": "bad_value", "message": str(e)}, 400)


def service(request: Request) -> Service:
    return request.app.state.service


def check(market: str, symbol: str, tf: str = "1h"):
    if market not in hours.NAMES or tf not in TIMEFRAMES or tf == "1W" or not 1 <= len(symbol) <= 40 or not all(c.isalnum() or c in " |._-&" for c in symbol):
        raise HTTPException(400, "Unknown market, symbol or timeframe.")


@app.get("/api/status")
async def status(request: Request):
    s, now = service(request), time.time()
    c = s.choices()
    return {"version": VERSION, "hosted": login.ONLINE, "platform": login.PLATFORM, "user": login.user() if login.ONLINE else "", "choices": {k: v for k, v in c.items() if not k.startswith("_")}, "timeframes": [t for t in TIMEFRAMES if t != "1W"], "rules": s.rules_id(), "problem": s.problem, "india": list(INDIA),
            "markets": {m: {**{k: v for k, v in hours.state(m, now).items() if k != "session"}, "ready": s.ready(m), "source": s.feed.adapter(m).name, "needs": KEYS.get(m, ()), "calendar_ok": hours.known_year(m, now)} for m in hours.NAMES},
            "keys": {n: bool(key(n)) for n in ("COINSWITCH_API_KEY", "UPSTOX_TOKEN", "ALPACA_KEY", "TELEGRAM_BOT_TOKEN", "ANTHROPIC_API_KEY")},
            "params": [{"name": k, "value": s.params()[k], "default": DEFAULTS[k], "min": LIMITS[k][0], "max": LIMITS[k][1], "label": LIMITS[k][2]} for k in DEFAULTS],
            "gaps": s.store.rows("SELECT * FROM gaps ORDER BY id DESC LIMIT 10")}


@app.get("/api/overview")
async def overview(request: Request):
    s = service(request)
    return {"rows": list(s.latest.values()), "active": [{**x, "parts": None} for x in s.open_signals()], "now": time.time()}


@app.get("/api/prices")
async def prices(request: Request):
    """Newest prices for the Home screen."""
    s, out = service(request), {}
    for market in hours.NAMES:
        symbols = [x for m, x in s.choices()["watch"] if m == market]
        if symbols and s.ready(market):
            try:
                out[market] = await s.feed.prices(market, symbols)
            except SourceError:
                pass
    return {"prices": out, "at": time.time()}


@app.get("/api/chart")
async def chart(request: Request, market: str, symbol: str, tf: str, demo: bool = False):
    check(market, symbol, tf)
    s = service(request)
    a = await s.analyse(market, symbol, tf, demo)
    a["signals"] = [] if demo else [x for x in s.store.signals(500) if (x["market"], x["symbol"], x["tf"]) == (market, symbol, tf)][:20]
    return a


@app.get("/api/tail")
async def tail(request: Request, market: str, symbol: str, tf: str, demo: bool = False):
    """Only the newest candles, for the moving price."""
    check(market, symbol, tf)
    s = service(request)
    closed, forming, asked = await s.feed.series(market, symbol, tf, demo)
    label, why = s.feed.label(market, tf, closed[-1][6], asked, demo)
    return {"closed": [c[:6] for c in closed[-2:]], "forming": forming[:6] if forming else None, "last_close": closed[-1][6], "label": label, "label_why": why, "asked": asked, "wait": s.feed.wait(market, demo)}


@app.get("/api/insight")
async def explain(request: Request, market: str, symbol: str, tf: str, demo: bool = False):
    check(market, symbol, tf)
    s = service(request)
    a = await s.analyse(market, symbol, tf, demo)
    memo = ("insight", market, symbol, tf, demo, a["decision"]["time"], s.choices()["ai"])
    if memo not in s.jobs:
        s.jobs[memo] = await insight.write(a, s.choices()["ai"] and not demo)
    return s.jobs[memo]


@app.get("/api/signals")
async def signals(request: Request):
    s = service(request)
    return {"signals": s.store.signals(300), "untouched": s.store.check_signals(), "gaps": s.store.rows("SELECT * FROM gaps ORDER BY id DESC LIMIT 20")}


# ---------- backtest ----------

@app.post("/api/backtest")
async def start_backtest(request: Request, body: dict):
    check(body["market"], body["symbol"], body["tf"])
    return {"name": service(request).start_backtest(body["market"], body["symbol"], body["tf"])}


@app.get("/api/backtest")
async def backtest_result(request: Request, market: str, symbol: str, tf: str):
    check(market, symbol, tf)
    s = service(request)
    name = f"{s.feed.adapter(market).name}|{market}|{symbol}|{tf}"
    job = {k: v for k, v in s.jobs.get(name, {"state": "none", "text": ""}).items() if k != "task"}
    last = s.store.rows("SELECT body FROM runs WHERE name=? ORDER BY id DESC LIMIT 1", name)
    return {"job": job, "result": json.loads(last[0]["body"]) if last else None, "rules": s.rules_id()}


# ---------- your own records ----------

@app.get("/api/size")
async def size(request: Request, market: str, symbol: str, side: int, entry: float, stop: float, account: float | None = None, risk_pct: float | None = None, leverage: float | None = None, target: float | None = None):
    check(market, symbol)
    if side not in (1, -1):
        raise ValueError("Side must be buy or sell.")
    return service(request).size(market, symbol, side, entry, stop, account, risk_pct, leverage, target)


@app.get("/api/paper")
async def paper(request: Request):
    s = service(request)
    rows = s.paper_rows()
    for r in rows:
        if r["status"] == "open" and r["body"].get("fill"):
            try:
                closed, forming, _ = await s.feed.series(r["body"]["market"], r["body"]["symbol"], "15m")
                r["price"] = (forming or closed[-1])[4]
            except SourceError:
                pass
    p = s.params()
    return {"trades": rows, "limits": {m: {"account": a, "today": s.today_loss(m), "limit": a * p["risk.daily_loss_pct"] / 100} for m, a in s.choices()["account"].items()}}


@app.post("/api/paper")
async def open_paper(request: Request, body: dict):
    check(body["market"], body["symbol"], body["tf"])
    plan = {k: float(body["plan"][k]) for k in ("entry", "stop", "t1", "t2")} | {"side": 1 if body["plan"]["side"] == 1 else -1}
    return {"id": await service(request).open_paper(body["market"], body["symbol"], body["tf"], plan, float(body["size"]), bool(body.get("market_entry")), str(body.get("note", ""))[:2000])}


@app.post("/api/paper/{number}/close")
async def close_paper(request: Request, number: int):
    await service(request).close_paper(number)
    return {"ok": True}


@app.post("/api/paper/{number}/lesson")
async def lesson(request: Request, number: int, body: dict):
    s = service(request)
    for row in s.paper_rows(f"id={number}"):
        row["body"]["lesson"] = str(body.get("text", ""))[:2000]
        s.store.run("UPDATE paper SET body=? WHERE id=?", json.dumps(row["body"]), number)
    return {"ok": True}


@app.get("/api/alerts")
async def alerts(request: Request):
    return service(request).store.rows("SELECT * FROM alerts ORDER BY id DESC LIMIT 100")


@app.post("/api/alerts")
async def add_alert(request: Request, body: dict):
    check(body["market"], body["symbol"])
    price = float(body["price"])
    if body["side"] not in ("above", "below") or not price > 0:
        raise ValueError("Choose above or below, and a price over zero.")
    return {"id": service(request).store.run("INSERT INTO alerts(market,symbol,side,price) VALUES(?,?,?,?)", body["market"], body["symbol"], body["side"], price)}


@app.post("/api/alerts/{number}/remove")
async def remove_alert(request: Request, number: int):
    service(request).store.run("DELETE FROM alerts WHERE id=?", number)
    return {"ok": True}


@app.get("/api/notices")
async def notices(request: Request, after: int = -1):
    store = service(request).store
    if after < 0:
        last = store.rows("SELECT MAX(id) AS id FROM notices")[0]["id"] or 0
        return {"last": last, "new": []}
    new = store.rows("SELECT * FROM notices WHERE id>? ORDER BY id LIMIT 20", after)
    return {"last": new[-1]["id"] if new else after, "new": new}


@app.get("/api/drawings")
async def drawings(request: Request, market: str, symbol: str):
    check(market, symbol)
    got = service(request).store.rows("SELECT body FROM drawings WHERE name=?", f"{market}|{symbol}")
    return json.loads(got[0]["body"]) if got else []


@app.post("/api/drawings")
async def keep_drawings(request: Request, body: dict):
    check(body["market"], body["symbol"])
    text = json.dumps(body["items"])
    if len(text) > 200_000:
        raise ValueError("Too many drawings on this symbol.")
    service(request).store.run("INSERT INTO drawings VALUES(?,?) ON CONFLICT(name) DO UPDATE SET body=excluded.body", f"{body['market']}|{body['symbol']}", text)
    return {"ok": True}


@app.post("/api/settings")
async def settings(request: Request, body: dict):
    s = service(request)
    now = s.choices()
    new = {}
    for name, value in body.items():
        if name == "params":
            for k, v in value.items():
                low, high, label = LIMITS[k] if k in LIMITS else (None, None, None)
                if label is None or not low <= float(v) <= high:
                    raise ValueError(f"{label or k} must be between {low} and {high}.")
            new[name] = {k: type(DEFAULTS[k])(float(v)) for k, v in value.items() if float(v) != DEFAULTS[k]}
        elif name == "crypto_source" and value in s.feed.crypto:
            new[name] = value
        elif name == "watch":
            for m, x in value:
                check(m, x)
            new[name] = [[m, x.strip().upper() if "|" not in x else x.strip()] for m, x in value][:40]
        elif name == "scan":
            new[name] = [t for t in TIMEFRAMES if t in value and t != "1W"]
        elif name in ("cost", "account"):
            if any(m not in hours.NAMES or not (0 <= float(v) <= 5 if name == "cost" else 0 < float(v) < 1e12) for m, v in value.items()):
                raise ValueError("Costs must be between 0 and 5 percent, and accounts above zero.")
            new[name] = {**now[name], **{m: float(v) for m, v in value.items()}}
        elif name in ("mmr", "leverage"):
            if not (0 < float(value) <= 20 if name == "mmr" else 1 <= float(value) <= 200):
                raise ValueError("That value is out of range.")
            new[name] = float(value)
        elif name in ("telegram", "ai"):
            new[name] = bool(value)
        else:
            raise ValueError(f"Unknown setting: {name}")
    for name, value in new.items():
        s.store.choose(name, value)
    if "crypto_source" in new and new["crypto_source"] != s.feed.crypto_source:
        s.feed.crypto_source = new["crypto_source"]
        s.latest = {k: v for k, v in s.latest.items() if k[0] != "crypto"}
    if {"params", "cost", "watch", "scan"} & set(new):
        s.latest = {}
    return {"ok": True}


@app.post("/api/telegram-test")
async def telegram_test(request: Request):
    problem = await service(request).telegram("Test message from your trading analysis app. Alerts are working.")
    if problem:
        raise ValueError(problem)
    return {"ok": True}
