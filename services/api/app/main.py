"""The web app and its API. It listens on this computer only. On a server, Caddy stands in front with HTTPS and a login is required."""
import asyncio
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import hours, insight, login
from .config import DEFAULTS, LIMITS, TIMEFRAMES, VERSION, key
from .lean import looser
from .service import KEYS, Service
from .sources import INDIA, SourceError

STATIC = Path(__file__).parent / "static"
WATCH = True                    # the background scan; tests switch it off


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.service = Service()
    app.state.door = login.Door(app.state.service.store)
    if WATCH:
        await app.state.service.feed.settle()
    task = asyncio.create_task(app.state.service.watch()) if WATCH else None
    yield
    if task:
        task.cancel()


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
    response.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' https://fapi.binance.com https://data-api.binance.vision; img-src 'self' data:; font-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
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
    return {"version": VERSION, "hosted": login.ONLINE, "platform": login.PLATFORM, "user": login.user() if login.ONLINE else "", "choices": {k: v for k, v in c.items() if not k.startswith("_")}, "timeframes": [t for t in TIMEFRAMES if t != "1W"], "rules": s.rules_id(), "forgot": not s.store.rows("SELECT 1 FROM settings WHERE name NOT LIKE '!_%' ESCAPE '!' LIMIT 1"), "problem": s.problem, "crypto_note": s.feed.note, "looser": looser(), "spot_instead": bool(s.feed.gone_spot), "help": any(t > time.time() for t in s.feed.web.paused.values()), "india": list(INDIA),
            "markets": {m: {**{k: v for k, v in hours.state(m, now).items() if k != "session"}, "ready": s.ready(m), "source": s.feed.adapter(m).name, "needs": KEYS.get(m, ()), "calendar_ok": hours.known_year(m, now)} for m in hours.NAMES},
            "keys": {n: bool(key(n)) for n in ("UPSTOX_TOKEN", "ALPACA_KEY", "TELEGRAM_BOT_TOKEN", "ANTHROPIC_API_KEY")},
            "params": [{"name": k, "value": s.params()[k], "default": DEFAULTS[k], "min": LIMITS[k][0], "max": LIMITS[k][1], "label": LIMITS[k][2]} for k in DEFAULTS],
            "gaps": s.store.rows("SELECT * FROM gaps ORDER BY id DESC LIMIT 10")}


@app.get("/api/relay")
async def relay(request: Request):
    """Public price addresses this server may not ask itself. The signed-in page fetches them."""
    return await service(request).feed.web.device.work()


@app.post("/api/relay")
async def relayed(request: Request, body: dict):
    text = body.get("text", "")
    if not isinstance(text, str) or len(text) > 3_000_000:
        raise ValueError("That answer is too large.")
    service(request).feed.web.device.answer(int(body["id"]), int(body["status"]), text)
    return {"ok": True}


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
    return {"closed": [c[:7] for c in closed[-2:]], "forming": forming[:7] if forming else None, "now": s.feed.web.now(), "last_close": closed[-1][6], "label": label, "label_why": why, "asked": asked, "wait": s.feed.wait(market, demo)}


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
    return json.loads(got[0]["body"]) if got else None          # None: never saved here, so the device may put its own copy back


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
        await s.feed.settle()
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
