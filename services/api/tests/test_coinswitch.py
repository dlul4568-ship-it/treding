import asyncio
import json
import re
from decimal import Decimal as D
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization as s
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi.testclient import TestClient

from app import coinswitch as cs, config, main
from app.portfolio import closed_futures, futures_report, orders_report, overall, sold_coins, spot_report
from app.service import Service
from app.store import Store

ROOT = Path(__file__).resolve().parents[3]
KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
SECRET = bytes(range(32)).hex()
API = KEY.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw).hex()

# Copied from CoinSwitch's documentation.
DOC_PORTFOLIO = [
    {"currency": "ETH", "blocked_balance_order": "0.0019", "main_balance": "0.00008393", "buy_average_price": 110882.72063601, "invested_value": 220.40483679829757,
     "invested_value_excluding_fee": 219.98355595139932, "current_value": 324.10075659, "sell_rate": 163363, "buy_rate": 164531, "is_average_price_available": True, "name": "Ethereum", "is_delisted_coin": False},
    {"name": "Indian Rupee", "currency": "INR", "main_balance": 802.33, "blocked_balance_order": 0, "invested_value": 308.9, "current_value": 654.95}]
DOC_POSITION = {"symbol": "DOGEUSDT", "position_side": "LONG", "leverage": "25", "position_size": "65", "position_value": "25.09455", "position_margin": "34.052117186199",
                "avg_entry_price": "0.38607", "mark_price": "0.38231", "last_price": "0.38135", "unrealised_pnl": "0.3068", "liquidation_price": "0.129122150942", "status": "OPEN"}
DOC_WALLET = {"base_asset_balances": [{"base_asset": "USDT", "balances": {"total_balance": "60960.82599588", "total_available_balance": "60910.77418715"}}],
              "asset": [{"symbol": "DOGEUSDT", "position_margin": "50.04959675"}, {"symbol": "ADAUSDT", "position_margin": "0"}]}
FILL = {"trade_id": "t1", "symbol": "BTCUSDT", "side": "BUY", "price": "100", "quantity": "2", "quote_quantity": "200", "fee": "0.2", "fee_asset": "USDT", "realised_pnl": "0", "created_at": 1}
DOC_SPOT_ORDER = {"order_id": "56013d06", "symbol": "SHIB/INR", "price": 0.000638, "average_price": 0.000957, "orig_qty": 187400, "executed_qty": 0, "status": "OPEN", "side": "SELL", "exchange": "coinswitchx",
                  "order_source": "API_TRADING", "created_time": 1687173658000, "updated_time": 1687173705000}
DOC_FUTURES_ORDER = {"order_id": "01936c09", "exchange": "EXCHANGE_2", "symbol": "BTCUSDT", "side": "BUY", "status": "RAISED", "order_type": "LIMIT", "quantity": "160", "exec_quantity": "0", "price": "80000",
                     "avg_execution_price": "0", "execution_fee": "0.1051", "realised_pnl": "0", "reduce_only": False, "created_at": 1732684383674, "updated_at": 1732684383674}
NO_ORDERS = {cs.SPOT_ORDERS: (200, {"data": {"orders": []}}), cs.FUTURES_OPEN_ORDERS: (200, {"data": {"orders": [], "cursor": 0}})}


class Fake:
    """Stands in for CoinSwitch, and checks every signature the way their docs describe."""
    def __init__(self, replies):
        self.replies, self.seen = replies, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.raw_path.decode()
        self.seen.append((request.method, path))
        if path == cs.TIME:
            return httpx.Response(200, json={"serverTime": 1_800_000_000_000})
        h = request.headers
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(h["X-AUTH-APIKEY"])).verify(
            bytes.fromhex(h["X-AUTH-SIGNATURE"]), (request.method + path + h["X-AUTH-EPOCH"]).encode())
        assert abs(int(h["X-AUTH-EPOCH"]) - 1_800_000_000_000) < 5000          # CoinSwitch's clock is used, not ours
        if request.method != "GET":                                             # the one list that needs a POST, and nothing that could describe an order
            assert (request.method, path) == ("POST", cs.FUTURES_OPEN_ORDERS)
            assert set(json.loads(request.content)) <= {"exchange", "limit", "from_time", "to_time"}
        reply = self.replies[path.partition("?")[0]]
        status, body = reply(request) if callable(reply) else reply
        return httpx.Response(status, json=body)


def client(replies):
    fake = Fake(replies)
    return cs.CoinSwitchClient(API, SECRET, transport=httpx.MockTransport(fake)), fake


# ---- it cannot trade ----

def test_client_refuses_anything_not_on_the_read_list():
    c, fake = client({})
    for path in ("/trade/api/v2/order", "/trade/api/v2/futures/order", "/trade/api/v2/futures/leverage", "/trade/api/v2/futures/cancel_all", cs.FUTURES_OPEN_ORDERS):
        with pytest.raises(PermissionError):
            asyncio.run(c._get(path))
        with pytest.raises(PermissionError):
            asyncio.run(c._ask("DELETE", path, None, None))
        if path != cs.FUTURES_OPEN_ORDERS:
            with pytest.raises(PermissionError):
                asyncio.run(c._ask("POST", path, None, {"exchange": "EXCHANGE_2"}))
    for path in cs.READ_PATHS:
        with pytest.raises(PermissionError):
            asyncio.run(c._ask("POST", path, None, {"exchange": "EXCHANGE_2"}))
    with pytest.raises(PermissionError):
        asyncio.run(c._list_open_futures_orders({"exchange": "EXCHANGE_2", "side": "BUY", "quantity": "1"}))
    assert fake.seen == []


SEND = """if (!path.startsWith("/api/")) throw new Error("Not allowed");
  return answer(await fetch(path, { method: "POST", """
ORDER_LISTS = ['SPOT_ORDERS = "/trade/api/v2/orders"', 'FUTURES_OPEN_ORDERS = "/trade/api/v2/futures/orders/open"', 'self._ask("POST", FUTURES_OPEN_ORDERS, None, body)',
               'method == "POST" and path == FUTURES_OPEN_ORDERS and set(body) <= LIST_FIELDS', "self._http.post(FUTURES_OPEN_ORDERS, json=body, headers=headers)"]
ORDER_PATH = r"""/(order|orders|cancel_all|leverage|add_margin|transfer|batch)\b|["'](POST|PUT|PATCH|DELETE)["']"""
PY_WRITES = re.compile(ORDER_PATH + r"|\.(post|put|patch|delete|request|send|stream)\(")
JS_WRITES = re.compile(ORDER_PATH + r"|\bmethod\s*:|XMLHttpRequest|WebSocket|sendBeacon|<form", re.I)      # fetch() without a method is always a GET


def order_code(name: str, text: str) -> list[str]:
    """Allowed: this app's own web routes, the one helper that sends to them, and CoinSwitch's two order lists."""
    text = text.replace("@app.post(", "").replace(SEND, "")
    if name == "login.html":                    # the sign-in form has no address of its own: login.js sends it through the helper
        assert text.count("<form") == 1
        text = text.replace('<form id="form">', "")
    if name == "coinswitch.py":
        for line in ORDER_LISTS:
            assert text.count(line) == 1, line
            text = text.replace(line, "")
    return [m.group() for m in (PY_WRITES if name.endswith(".py") else JS_WRITES).finditer(text)]


def test_no_order_code_exists_in_the_project():
    files = [f for d in ("services/api/app", "tools") for f in (ROOT / d).rglob("*") if f.suffix in {".py", ".js", ".html"}] + [ROOT / "start.py"]
    assert len(files) >= 20 and sum(SEND in f.read_text() for f in files) == 1
    assert {f.name: found for f in files if (found := order_code(f.name, f.read_text()))} == {}


@pytest.mark.parametrize("name,text", [
    ("x.py", 'await http.post(url)'), ("x.py", 'http.request("GET", u)'), ("x.py", 'P = "/trade/api/v2/order"'), ("x.py", 'P = "/trade/api/v2/futures/orders/open"'),
    ("x.js", 'fetch(u, { method: "POST" })'), ("x.js", "fetch('/trade/api/v2/order')"), ("x.js", "new XMLHttpRequest()"), ("x.py", 'self.http.post("https://coinswitch.co")'), ("x.html", '<form action="/x">')])
def test_the_order_check_catches_real_order_code(name, text):
    assert order_code(name, text)


# ---- keys ----

def test_keys_are_checked_and_never_shown():
    for api, secret in (("zz", SECRET), (API, "short"), (API, SECRET[:-1])):
        with pytest.raises(cs.CoinSwitchError) as e:
            cs.CoinSwitchClient(api, secret)
        assert e.value.code == "bad_keys" and secret not in str(e.value)
    c, _ = client({})
    assert SECRET not in repr(c) and API not in repr(c) and c._pair


def test_copying_mistakes_are_forgiven():
    for api, secret in ((f" {API}\n", f'"{SECRET}"'), (API.upper(), "0x" + SECRET), (API[:30] + "\n" + API[30:], SECRET + API)):       # some tools give the secret with the public key behind it
        c = cs.CoinSwitchClient(api, secret, transport=httpx.MockTransport(Fake({cs.PORTFOLIO: (200, {"data": []})})))
        assert c._pair and asyncio.run(c.portfolio()) == []


def test_a_pair_that_looks_wrong_is_still_tried_and_then_explained():
    other = "ab" * 32
    c = cs.CoinSwitchClient(other, SECRET, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"serverTime": 1}) if r.url.path == cs.TIME else httpx.Response(401, json={"message": "Invalid Access"})))
    with pytest.raises(cs.CoinSwitchError) as e:
        asyncio.run(c.portfolio())
    assert e.value.code == "refused" and "Invalid Access" in e.value.message and "one pair" in e.value.message


@pytest.mark.parametrize("name,encoding", [(".env", "utf-8"), (".env", "utf-8-sig"), (".env.txt", "utf-8"), (".env", "utf-16")])
def test_keys_are_found_however_notepad_saved_them(monkeypatch, tmp_path, name, encoding):
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(config, "SAVED_KEYS", tmp_path / "none.env")
    monkeypatch.delenv("COINSWITCH_API_KEY", raising=False)
    (tmp_path / name).write_text('# note\r\nOTHER=\r\n COINSWITCH_API_KEY = "abc" \r\n', encoding=encoding)
    assert config.key("COINSWITCH_API_KEY") == "abc" and config.key("OTHER") == ""


# ---- profit and loss ----

def test_spot_matches_coinswitch_example():
    r = spot_report(DOC_PORTFOLIO)
    eth = r["holdings"][0]
    assert eth["quantity"] == D("0.00198393") and abs(eth["quantity"] * D(163363) - eth["value"]) < D("0.01")
    assert round(r["pnl"], 2) == D("103.70") and round(r["pnl_pct"], 2) == D("47.05") and round(eth["buy_fees"], 2) == D("0.42")
    assert r["cash"] == D("802.33") and len(r["holdings"]) == 1        # rupees are never counted as profit


def test_missing_cost_or_price_is_not_reported_as_profit_or_loss():
    eth = DOC_PORTFOLIO[0]
    r = spot_report([eth, {**eth, "currency": "OLD", "is_average_price_available": False}, {**eth, "currency": "FREE", "invested_value": 0}, {**eth, "currency": "NOPRICE", "current_value": 0}])
    assert sorted(r["left_out"]) == ["FREE", "NOPRICE", "OLD"] and round(r["pnl"], 2) == D("103.70")
    assert spot_report([])["pnl"] is None


def test_futures_long_and_short():
    short = {**DOC_POSITION, "position_side": "SHORT", "unrealised_pnl": "0.2444"}
    r = futures_report(DOC_WALLET, [short])
    assert r["pnl"] == D("0.24440") and r["positions"][0]["reported_pnl"] is None
    assert r["wallet_total"] == D("60960.82599588")


def test_wrong_sign_from_coinswitch_is_flagged():
    """Their own documented example shows a losing long with a positive result."""
    p = futures_report(DOC_WALLET, [DOC_POSITION])["positions"][0]
    assert p["pnl"] == D("-0.24440") and p["reported_pnl"] == D("0.3068")


def test_position_mid_update_is_not_a_loss():
    r = futures_report(DOC_WALLET, [{**DOC_POSITION, "mark_price": "0", "unrealised_pnl": "0"}])
    assert r["pnl"] is None and r["updating"] == ["DOGEUSDT"]


def test_unlisted_position_is_not_reported_as_none_open():
    wallet = {"base_asset_balances": [{"base_asset": "USDT", "balances": {"total_position_margin": "56.8"}}], "asset": []}
    r = futures_report(wallet, [])
    assert r["missing"] and r["pnl"] is None
    assert futures_report({}, [])["pnl"] == 0 and not futures_report({}, [])["missing"]


def fill(symbol, side, price, quantity, fee="0", reported="0"):
    return {**FILL, "symbol": symbol, "side": side, "price": str(price), "quantity": str(quantity), "quote_quantity": str(D(str(price)) * D(str(quantity))), "fee": fee, "realised_pnl": reported}


def test_closed_futures_from_fills():
    held = [{"symbol": "SOLUSDT", "side": "SHORT", "size": D(1), "entry": D(100)}]
    r = closed_futures([fill("BTCUSDT", "BUY", 100, 2, "0.1"), fill("BTCUSDT", "SELL", 95, 2, "0.1", "-10"),                 # a loss, long
                        fill("SOLUSDT", "SELL", 100, 3, "0.3"), fill("SOLUSDT", "BUY", 90, 2, "0.2", "20"),                 # a short, partly closed, one still open
                        fill("ETHUSDT", "SELL", 50, 1, "0.05", "7")], True, held)                                           # opened before the period
    by = {x["symbol"]: x for x in r["symbols"]}
    assert (by["BTCUSDT"]["pnl"], by["SOLUSDT"]["pnl"], by["ETHUSDT"]["pnl"]) == (D("-10.2"), D("19.5"), D("6.95"))
    assert r["approximate"] == ["ETHUSDT"] and r["pnl"] == D("16.25") and r["fees"] == D("0.75")
    assert closed_futures([fill("BTCUSDT", "BUY", 1, 1), fill("BTCUSDT", "SELL", 2, 1)], False, [])["approximate"] == ["BTCUSDT"]


def order(symbol, side, price, quantity):
    return {"symbol": symbol, "side": side, "average_price": price, "executed_qty": quantity}


def test_sold_coins_count_only_when_the_history_is_complete():
    rows = [{"currency": "ETH", "main_balance": "0.4", "blocked_balance_order": "0.1", "invested_value_excluding_fee": 50}, {"currency": "SOL", "main_balance": "5", "invested_value_excluding_fee": 10}]
    r = sold_coins([order("XRP/INR", "BUY", 10, 100), order("XRP/INR", "SELL", 8, 100),              # all sold, a loss of 200
                    order("ETH/INR", "BUY", 100, 1), order("ETH/INR", "SELL", 130, 0.5),             # half sold: 65 received, those coins cost 50
                    order("SOL/INR", "SELL", 9, 2),                                                  # its buys are missing
                    order("ADA/USDT", "BUY", 1, 5), order("ADA/USDT", "SELL", 2, 5),                 # traded in dollars, not rupees
                    order("BTC/INR", "BUY", 5, 1), order("DOGE/INR", "SELL", 5, 0)], rows)
    assert {c["currency"]: c["pnl"] for c in r["coins"]} == {"XRP": D(-200), "ETH": D(15)}
    assert r["pnl"] == D(-185) and r["left_out"] == ["ADA", "SOL"]


def test_overall_adds_in_rupees_and_names_what_is_missing():
    ok = {"ok": True}
    parts = ({**ok, "pnl": D(100)}, {**ok, "pnl": D(-30)}, {**ok, "pnl": D(2)}, {**ok, "pnl": D(-1)})
    assert overall(*parts, "90")["total"] == D(160) and overall(*parts, "90")["missing"] == []
    no_rate = overall(*parts, None)
    assert no_rate["total"] == D(70) and no_rate["missing"] == ["open", "closed"]
    assert overall({"ok": False}, parts[1], {**ok, "pnl": None}, {"ok": False}, "90")["missing"] == ["held", "open", "closed"]
    assert overall({"ok": False}, {"ok": False}, {"ok": False}, {"ok": False}, "90")["total"] is None


def test_open_orders_from_the_documented_examples():
    a, b = orders_report([DOC_SPOT_ORDER], [DOC_FUTURES_ORDER])
    assert (a["kind"], a["side"], a["quantity"], a["filled"], a["currency"]) == ("futures", "BUY", D(160), D(0), "USDT") and a["value"] == D(12_800_000)
    assert (b["kind"], b["side"], b["price"], b["currency"]) == ("coins", "SELL", D("0.000638"), "INR")
    assert orders_report([], [{**DOC_FUTURES_ORDER, "price": "0"}])[0]["value"] is None


# ---- talking to CoinSwitch ----

def test_every_position_shows_even_when_the_wallet_names_no_symbol():
    """The fault that hid real positions: the wallet named nothing, so nothing was asked for."""
    c, fake = client({cs.FUTURES_WALLET: (200, {"data": {"base_asset_balances": [], "asset": []}}), cs.FUTURES_POSITIONS: (200, {"data": [DOC_POSITION, {**DOC_POSITION, "symbol": "BTCUSDT"}]})})
    wallet, positions = asyncio.run(c.futures())
    assert [p["symbol"] for p in positions] == ["DOGEUSDT", "BTCUSDT"]
    assert [p for _, p in fake.seen] == [cs.TIME, cs.FUTURES_WALLET, cs.FUTURES_POSITIONS + "?exchange=EXCHANGE_2"]


def by_symbol_only(request):
    symbol = request.url.params.get("symbol")
    return (200, {"data": [{**DOC_POSITION, "symbol": symbol}] if symbol == "DOGEUSDT" else []}) if symbol else (422, {"message": "Input symbol is missing"})


def test_positions_are_asked_one_by_one_when_a_symbol_is_required():
    c, fake = client({cs.FUTURES_WALLET: (200, {"data": DOC_WALLET}), cs.FUTURES_POSITIONS: by_symbol_only})
    assert [p["symbol"] for p in asyncio.run(c.futures({"btcusdt"}))[1]] == ["DOGEUSDT"]
    before = len(fake.seen)
    asyncio.run(c.futures())
    assert "symbol" in fake.seen[before + 1][1]                                 # it remembers, and does not ask the refused way again


def test_position_missing_from_the_full_list_is_still_found():
    c, _ = client({cs.FUTURES_WALLET: (200, {"data": DOC_WALLET}), cs.FUTURES_POSITIONS: lambda r: by_symbol_only(r) if "symbol" in r.url.params else (200, {"data": []})})
    assert len(asyncio.run(c.futures())[1]) == 1


def test_position_is_found_through_trades_when_only_the_margin_total_is_known():
    wallet = {"base_asset_balances": [{"base_asset": "USDT", "balances": {"total_position_margin": "5"}}], "asset": None}
    c, _ = client({cs.FUTURES_WALLET: (200, {"data": wallet}), cs.FUTURES_FILLS: (200, {"data": [{**FILL, "symbol": "DOGEUSDT"}]}), cs.FUTURES_POSITIONS: lambda r: by_symbol_only(r) if "symbol" in r.url.params else (200, {"data": None})})
    assert len(asyncio.run(c.futures())[1]) == 1


@pytest.mark.parametrize("data,count", [(None, 0), ([], 0), ({}, 0), ([{"symbol": "A"}], 1), ({"orders": None, "cursor": 0}, 0), ({"orders": [{"symbol": "A"}]}, 1), ({"cursor": 5}, 0),
                                        ({"EXCHANGE_2": [{"symbol": "A"}, {"symbol": "B"}]}, 2), ({"BTC": {"currency": "BTC"}, "INR": {"currency": "INR"}}, 2), ({"data": {"orders": [{"symbol": "A"}]}}, 1), ({"symbol": "A", "size": 1}, 1)])
def test_lists_are_read_in_every_layout(data, count):
    assert len(cs.listed(data, "orders")) == count


def test_an_unknown_layout_is_an_error_not_an_empty_account():
    with pytest.raises(cs.CoinSwitchError):
        cs.listed({"summary": {"x": 1}, "total": 5}, "orders")
    with pytest.raises(cs.CoinSwitchError):
        cs.listed("text")


def test_other_field_names_and_unreadable_positions():
    other = {"symbol": "btcusdt", "side": "Sell", "size": "2", "entry_price": "100", "mark_price": "90", "unrealized_pnl": "20", "leverage": "5"}
    r = futures_report({}, [other, {"symbol": "ETHUSDT", "position_side": "LONG", "position_size": "abc"}, {**DOC_POSITION, "position_size": "0"}])
    assert [(p["symbol"], p["side"], p["pnl"]) for p in r["positions"]] == [("BTCUSDT", "SHORT", D(20))] and r["unread"] == ["ETHUSDT"]


def test_waiting_for_the_limit_is_said_not_silent():
    c, fake = client({cs.PORTFOLIO: (200, {"data": []})})

    async def go():
        for _ in range(cs.CALLS_PER_MINUTE):
            await c.portfolio()
        with pytest.raises(cs.CoinSwitchError) as e:
            await asyncio.wait_for(c.portfolio(), 1)
        assert e.value.code == "too_many" and "seconds" in e.value.message
    asyncio.run(go())


def test_open_futures_orders_cover_four_weeks_and_follow_pages():
    windows = []

    def reply(request):
        q = json.loads(request.content)
        windows.append((q["from_time"], q["to_time"]))
        assert q["to_time"] - q["from_time"] <= 7 * cs.DAY_MS and q["limit"] <= 50
        first = len(windows) == 1
        return 200, {"data": {"orders": [{**DOC_FUTURES_ORDER, "order_id": f"o{len(windows)}-{k}"} for k in range(50 if first else 1)], "cursor": q["to_time"] - 5}}
    c, fake = client({cs.FUTURES_OPEN_ORDERS: reply})
    got = asyncio.run(c.futures_orders())
    assert len(windows) == 5 and len(got) == 54 and windows[1][1] == windows[0][1] - 5
    assert windows[0][1] - windows[-1][0] == 28 * cs.DAY_MS


def test_position_is_found_through_an_open_order():
    c, fake = client({cs.FUTURES_WALLET: (200, {"data": {"base_asset_balances": [], "asset": []}}), cs.FUTURES_POSITIONS: (200, {"data": [DOC_POSITION]})})
    assert len(asyncio.run(c.futures({"dogeusdt"}))[1]) == 1


def test_fills_paging_loses_and_repeats_nothing():
    now = 1_800_000_000_000
    # 700 fills over 10 days, several sharing a millisecond, so pages and 7-day windows both matter
    fills = [{**FILL, "trade_id": f"t{i}", "created_at": now - 1 - (i // 3) * 3_700_000} for i in range(700)]
    def reply(request):
        q = {k: v for k, v in request.url.params.items()}
        a, b = int(q["from_time"]), int(q["to_time"])
        assert b - a <= 7 * cs.DAY_MS
        return 200, {"data": [f for f in fills if a <= f["created_at"] < b][:int(q["limit"])]}
    c, _ = client({cs.FUTURES_FILLS: reply})
    got, complete = asyncio.run(c.futures_fills(12, now_ms=now))
    assert complete and len(got) == 700 and len({f["trade_id"] for f in got}) == 700


@pytest.mark.parametrize("status,code", [(401, "refused"), (429, "too_many"), (500, "coinswitch_error")])
def test_errors_are_named(status, code):
    c, _ = client({cs.PORTFOLIO: (status, {"message": "x"})})
    with pytest.raises(cs.CoinSwitchError) as e:
        asyncio.run(c.portfolio())
    assert e.value.code == code


# ---- the local service ----

@pytest.fixture
def web(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(config, "SAVED_KEYS", tmp_path / "data" / "keys.env")
    monkeypatch.setattr(main, "Service", lambda: Service(Store(tmp_path / "data" / "app.db")))
    monkeypatch.setattr(main, "WATCH", False)
    monkeypatch.delenv("COINSWITCH_API_KEY", raising=False); monkeypatch.delenv("COINSWITCH_SECRET_KEY", raising=False)
    with TestClient(main.app, base_url="http://127.0.0.1") as w:
        w.env = tmp_path / ".env"
        yield w


def connect(web, replies):
    web.env.write_text(f"COINSWITCH_API_KEY={API}\nCOINSWITCH_SECRET_KEY='{SECRET}'\n")
    fake = Fake(replies)
    main.app.state.portfolio.transport = httpx.MockTransport(fake)
    return fake


def test_no_keys_never_falls_back_to_demo(web):
    r = web.get("/api/portfolio").json()
    assert r["label"] == "NOT CONNECTED" and "spot" not in r
    assert web.get("/api/portfolio?demo=1").json()["label"] == "DEMO"


def test_live_answer_has_no_keys_and_is_reused(web):
    fake = connect(web, {cs.PORTFOLIO: (200, {"data": DOC_PORTFOLIO}), cs.FUTURES_WALLET: (200, {"data": DOC_WALLET}), cs.FUTURES_POSITIONS: (200, {"data": [DOC_POSITION]}),
                         cs.SPOT_ORDERS: (200, {"data": {"orders": [DOC_SPOT_ORDER]}}), cs.FUTURES_OPEN_ORDERS: (200, {"data": {"orders": [DOC_FUTURES_ORDER]}})})
    r = web.get("/api/portfolio"); calls = len(fake.seen); web.get("/api/portfolio")
    assert len(r.json()["orders"]["list"]) == 2
    assert r.json()["label"] == "LIVE" and len(fake.seen) == calls
    assert SECRET not in r.text and API not in r.text
    assert {(m, p) for m, p in fake.seen if m != "GET"} == {("POST", cs.FUTURES_OPEN_ORDERS)}


def test_overall_through_the_service(web):
    """Half the ETH was sold, one futures trade was closed, and the documented position is still open."""
    replies = {**NO_ORDERS, cs.PORTFOLIO: (200, {"data": DOC_PORTFOLIO}), cs.FUTURES_WALLET: (200, {"data": DOC_WALLET}), cs.FUTURES_POSITIONS: (200, {"data": [DOC_POSITION]}),
               cs.TICKER: (200, {"data": {"USDT/INR": {"symbol": "USDT/INR", "lastPrice": "90"}}}), cs.FUTURES_FILLS: (200, {"data": [fill("DOGEUSDT", "BUY", "0.38607", 65, "0.01")]})}
    connect(web, replies)
    r = web.get("/api/overall").json()
    assert r["label"] == "LIVE" and r["missing"] == [] and r["rate"] == 90
    assert r["parts"]["open"] == pytest.approx(-0.2444 * 90) and r["parts"]["closed"] == pytest.approx(-0.01 * 90)
    assert r["total"] == pytest.approx(sum(r["parts"].values()))


def test_overall_says_when_futures_cannot_be_read(web):
    connect(web, {**NO_ORDERS, cs.PORTFOLIO: (200, {"data": DOC_PORTFOLIO}), cs.FUTURES_WALLET: (500, {}), cs.TICKER: (500, {})})
    r = web.get("/api/overall").json()
    assert r["missing"] == ["open", "closed"] and round(r["total"], 2) == 103.70


def test_futures_orders_failing_still_shows_coin_orders(web):
    connect(web, {cs.PORTFOLIO: (200, {"data": DOC_PORTFOLIO}), cs.FUTURES_WALLET: (200, {"data": DOC_WALLET}), cs.FUTURES_POSITIONS: (200, {"data": []}),
                  cs.SPOT_ORDERS: (200, {"data": {"orders": [DOC_SPOT_ORDER]}}), cs.FUTURES_OPEN_ORDERS: (500, {})})
    r = web.get("/api/portfolio").json()["orders"]
    assert r["ok"] and len(r["list"]) == 1 and "futures orders could not be read" in r["problem"]


def test_one_part_failing_does_not_hide_the_other(web):
    connect(web, {cs.PORTFOLIO: (200, {"data": DOC_PORTFOLIO}), cs.FUTURES_WALLET: (500, {}), **NO_ORDERS})
    r = web.get("/api/portfolio").json()
    assert r["spot"]["ok"] and not r["futures"]["ok"] and "pnl" not in r["futures"]


def test_unexpected_answers_become_errors_not_numbers(web):
    connect(web, {cs.PORTFOLIO: (200, {"data": [{**DOC_PORTFOLIO[0], "current_value": "abc"}]}), cs.FUTURES_WALLET: (200, {"data": ["?"]}), **NO_ORDERS})
    r = web.get("/api/portfolio").json()
    assert r["label"] == "NO DATA" and r["spot"]["code"] == r["futures"]["code"] == "unexpected"


def test_other_websites_cannot_read_it(web):
    assert web.get("/api/portfolio", headers={"Host": "evil.example"}).status_code == 400
    assert "access-control-allow-origin" not in web.get("/", headers={"Origin": "https://evil.example"}).headers


def test_futures_refused_does_not_break_the_rest(web):
    """The fault that could blank the page: one refusal closed the connection the other parts were using."""
    refused = (401, {"message": "Futures is not enabled"})
    connect(web, {cs.PORTFOLIO: (200, {"data": DOC_PORTFOLIO}), cs.SPOT_ORDERS: (200, {"data": {"orders": [DOC_SPOT_ORDER]}}), cs.FUTURES_WALLET: refused, cs.FUTURES_POSITIONS: refused,
                  cs.FUTURES_OPEN_ORDERS: refused, cs.FUTURES_FILLS: refused, cs.TICKER: (200, {"data": {"coinswitchx": {"symbol": "USDT/INR", "lastPrice": "97.23"}}})})
    for _ in range(3):
        r = web.get("/api/portfolio?fresh=true").json()
        assert r["label"] == "LIVE" and r["spot"]["ok"] and len(r["orders"]["list"]) == 1 and "Futures is not enabled" in r["futures"]["message"]
        o = web.get("/api/overall").json()
        assert o["ok"] and o["missing"] == ["open", "closed"] and o["rate"] == 97.23


def test_failures_do_not_use_up_the_request_limit(web):
    fake = connect(web, {**NO_ORDERS, cs.PORTFOLIO: (500, {}), cs.FUTURES_WALLET: (500, {})})
    for _ in range(10):
        web.get("/api/portfolio")
    assert sum(p.startswith(cs.PORTFOLIO) for _, p in fake.seen) == 1


def test_connecting_in_the_app(web):
    fake = Fake({**NO_ORDERS, cs.PORTFOLIO: (200, {"data": DOC_PORTFOLIO}), cs.FUTURES_WALLET: (200, {"data": DOC_WALLET}), cs.FUTURES_POSITIONS: (200, {"data": [DOC_POSITION]})})
    main.app.state.portfolio.transport = httpx.MockTransport(fake)
    assert web.get("/api/portfolio").json()["label"] == "NOT CONNECTED"
    bad = web.post("/api/coinswitch-keys", json={"api_key": API, "secret_key": "12"}, headers={"X-App": "1"})
    assert bad.status_code == 400 and not config.SAVED_KEYS.exists()
    r = web.post("/api/coinswitch-keys", json={"api_key": f" {API} ", "secret_key": SECRET}, headers={"X-App": "1"})
    assert r.json() == {"ok": True} and config.SAVED_KEYS.stat().st_mode & 0o077 == 0
    got = web.get("/api/portfolio")                                             # works at once, without a restart
    assert got.json()["label"] == "LIVE" and len(got.json()["futures"]["positions"]) == 1 and SECRET not in got.text


def test_keys_typed_into_the_app_beat_older_platform_settings(web, monkeypatch):
    monkeypatch.setenv("COINSWITCH_API_KEY", "later")
    assert config.key("COINSWITCH_API_KEY") == ""                               # a placeholder is not a key
    monkeypatch.setenv("COINSWITCH_API_KEY", "old")
    assert config.key("COINSWITCH_API_KEY") == "old"
    config.save_keys({"COINSWITCH_API_KEY": "new"})
    assert config.key("COINSWITCH_API_KEY") == "new"
    monkeypatch.setattr(config, "STARTED", config.SAVED_KEYS.stat().st_mtime + 10)      # after a restart the settings count again
    assert config.key("COINSWITCH_API_KEY") == "old"


def test_refused_keys_are_not_kept(web):
    main.app.state.portfolio.transport = httpx.MockTransport(Fake({cs.PORTFOLIO: (401, {"message": "Expired. Please generate new Keys"})}))
    r = web.post("/api/coinswitch-keys", json={"api_key": API, "secret_key": SECRET}, headers={"X-App": "1"})
    assert r.status_code == 400 and "Expired" in r.json()["message"] and not config.SAVED_KEYS.exists()


def test_the_report_holds_no_private_figures(web):
    connect(web, {cs.PORTFOLIO: (200, {"data": DOC_PORTFOLIO}), cs.SPOT_ORDERS: (200, {"data": {"orders": [DOC_SPOT_ORDER]}}), cs.FUTURES_WALLET: (200, {"data": DOC_WALLET}), cs.FUTURES_POSITIONS: (422, {"message": "Input symbol is missing"}),
                  cs.FUTURES_OPEN_ORDERS: (200, {"data": {"orders": [DOC_FUTURES_ORDER]}}), cs.FUTURES_FILLS: (200, {"data": [FILL]}), cs.TICKER: (200, {"data": {"USDT/INR": {"lastPrice": "90"}}})})
    r = web.get("/api/coinswitch-check")
    rows = {x["name"]: x for x in r.json()["rows"]}
    assert rows["Coins you hold"]["count"] == 2 and rows["Futures positions"]["status"] == 422 and rows["Futures positions"]["said"] == "Input symbol is missing"
    assert "main_balance" in r.text
    for private in (API, SECRET, "110882", "802.33", "ETH", "Ethereum", "DOGE", "60960", "56013d06", "80000", "USDT/INR"):
        assert private not in r.text, private
