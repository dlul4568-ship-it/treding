"""The engine, backtest, storage, data sources, explanations and web API."""
import asyncio
import importlib.util
import json
import random
import sqlite3
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import backtest, hours, insight, main, patterns, risk, sources
from app.config import DEFAULTS, DEFAULTS as P, ROOT
from app.engine import Engine, Trade, trend_at, trend_line
from app.feed import Feed
from app.service import Service
from app.sources import SourceError
from app.store import Store

spec = importlib.util.spec_from_file_location("check_spec", ROOT / "tools/check_spec.py")
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)
H = 3600


def walk(n, seed, step=H, size=0.006, start=0, price=100.0):
    r, out = random.Random(seed), []
    for k in range(n):
        o, price = price, price * (1 + r.gauss(0, size))
        out.append((start + k * step, o, max(o, price) * (1 + abs(r.gauss(0, size / 2))), min(o, price) * (1 - abs(r.gauss(0, size / 2))), price, r.uniform(50, 200), start + (k + 1) * step))
    return out


# ---- the engine ----

def test_engine_equals_the_reference_rules():
    for seed in range(12):
        cs = walk(400, seed, size=0.01)
        full, e, blocks, gaps = ref.analyse([c[1:5] for c in cs]), Engine(P), [], []
        for n, c in enumerate(cs):
            e.step(c)
            word = {1: "up", -1: "down"}
            blocks += [(b["at"], b["i"], word[d], b["lo"], b["hi"]) for d in (1, -1) for b in e.blocks[d] if b["at"] == n]
            gaps += [(g["at"], word[d], g["lo"], g["hi"]) for d in (1, -1) for g in e.gaps[d] if g["at"] == n]
        assert [(s["at"], s["i"], s["kind"], s["price"]) for s in e.swings] == full["swings"]
        assert [(v["at"], v["kind"].upper(), word[v["side"]], v["price"]) for v in e.events] == full["structure"]
        assert blocks == full["order_blocks"] and gaps == full["fvgs"]
        assert sorted((s["at"], "sweep" if s["major"] else "minor", s["kind"], s["price"]) for s in e.sweeps) == sorted(x for x in full["sweeps"] if x[1] != "taken")


def test_decisions_never_repaint():
    """The decision at candle n must be the same whether or not later candles exist."""
    cs, higher = walk(700, 3), trend_line(walk(200, 4, 4 * H), P)
    e, seen = Engine(P), []
    for c in cs:
        e.step(c)
        seen.append(json.dumps(e.decide([trend_at(higher, c[6]), None], 0.07)))
    for n in range(300, 700, 23):
        again = Engine(P)
        for c in cs[:n]:
            again.step(c)
        assert json.dumps(again.decide([trend_at(higher, cs[n - 1][6]), None], 0.07)) == seen[n - 1]


def test_short_rules_mirror_long_rules():
    cs = walk(600, 8)
    flipped = [(c[0], 300 - c[1], 300 - c[3], 300 - c[2], 300 - c[4], c[5], c[6]) for c in cs]
    a, b = Engine(P), Engine(P)
    for x, y in zip(cs, flipped):
        a.step(x), b.step(y)
        assert [n for n, _ in a.setups(1)] == [n for n, _ in b.setups(-1)]
        assert a.trend[-1] == -b.trend[-1]


def test_higher_timeframe_uses_only_closed_candles():
    line = ([100, 200, 300], [None, 1, -1])
    assert [trend_at(line, t) for t in (99, 199, 200, 299, 300)] == [None, None, 1, 1, -1]


# ---- fills ----

PLAN = {"side": 1, "entry": 100.0, "entry_far": 99.0, "stop": 98.0, "t1": 104.0, "t2": 106.0}


def bar(o, h, lo, c, t=0):
    return (t, o, h, lo, c, 1, t + 1)


def run(bars, plan=PLAN, cost=0.0, funding=()):
    t = Trade(plan, P, cost, funding)
    for k, b in enumerate(bars):
        t.step(bar(*b, t=k))
    return t


def test_entry_must_trade_through_not_touch():
    assert run([(101, 102, 100, 101)] * 3).status == "expired"
    assert run([(101, 102, 99.9, 101)]).status == "open"


def test_stop_counts_when_both_are_hit():
    t = run([(100, 100.5, 99.5, 100), (100, 110, 97, 105)])
    assert (t.status, t.events[-1][1], t.r) == ("closed", "stop", -1.0)


def test_gap_past_the_stop_fills_at_the_worse_price():
    assert run([(100, 100.5, 99.5, 100), (95, 96, 94, 95)]).r == -2.5


def test_no_target_on_the_candle_that_fills_a_limit():
    assert [e[1] for e in run([(101, 107, 99, 105)]).events] == ["filled"]


def test_half_at_target_one_then_stop_at_entry():
    t = run([(100, 101, 99.5, 100), (100, 104, 99.5, 103), (103, 103, 99, 99.5)])
    assert [e[1] for e in t.events] == ["filled", "target 1", "stop at entry"] and t.r == 1.0


def test_costs_and_funding_are_paid():
    bars = [(100, 101, 99.5, 100), (100, 107, 99.5, 106)]
    free, paid = run(bars), run(bars, cost=0.1, funding=[(0.5, 0.001), (1.5, 0.001)])
    assert free.r == 2.5 and paid.r == pytest.approx(2.5 - (0.1 + 0.105) / 2 - 0.2 / 2)     # both fees, then two funding payments of 0.1% on 100
    short = {**PLAN, "side": -1, "stop": 102.0, "t1": 96.0, "t2": 94.0}
    assert run([(100, 101, 99.5, 100), (100, 100.5, 93, 94)], short, funding=[(0.5, 0.001)]).r > 2.5      # a short receives positive funding


# ---- honesty of the backtest ----

def full_report(cs, **more):
    return backtest.report("crypto", "X", "1h", cs, [[], []], {**P, **more}, 0.07, [], True, [60, 15])


def test_random_prices_show_no_edge():
    trades = 0
    for seed in range(4):
        r = full_report(walk(6000, seed, size=0.012), **{"gate.min_score": 50, "backtest.min_trades_edge": 30})
        trades += sum(p["trades"] for p in r["parts"].values())
        assert not r["edge"]
    assert trades > 80


def test_parts_do_not_overlap_and_test_is_last():
    cs = walk(5000, 5, size=0.012)
    r = full_report(cs, **{"gate.min_score": 50})
    a, b, c = (r["parts"][k] for k in ("training", "validation", "test"))
    gap = P["backtest.embargo"] * H
    assert a["to"] + gap <= b["from"] + H and b["to"] + gap <= c["from"] + H and c["to"] == cs[-1][6]
    assert all(r["parts"][t["part"]]["from"] <= t["at"] <= r["parts"][t["part"]]["to"] + H for t in r["trades"])


def test_stats_by_hand():
    s = backtest.stats([{"r": r, "exit": k} for k, r in enumerate((2, -1, -1, 1))])
    assert (s["win_rate"], s["profit_factor"], s["average_r"], s["average_win"], s["average_loss"]) == (50, 1.5, 0.25, 1.5, -1)
    assert s["drawdown"] == pytest.approx(100 * (1 - 0.99 ** 2)) and backtest.stats([]) == {"trades": 0}


# ---- risk ----

def test_risk_matches_the_documented_example():
    x = risk.plan("crypto", "BTCUSDT", 1, 100_000, 98_500, 10_000, 1, 0.07, 25, 0.4)
    assert x["size"] == 0.061 and round(x["loss"], 2) == 99.98 and round(x["liquidation"], 2) == 96385.54 and not x["warnings"]
    assert "DANGER" in risk.plan("crypto", "BTCUSDT", 1, 100_000, 98_500, 10_000, 1, 0.07, 75, 0.4)["warnings"][-1]
    assert "DANGER" in risk.plan("crypto", "BTCUSDT", -1, 100_000, 101_500, 10_000, 1, 0.07, 75, 0.4)["warnings"][-1]
    with pytest.raises(ValueError):
        risk.plan("crypto", "BTCUSDT", 1, 100, 101, 1000, 1, 0.07)


# ---- records ----

def test_signals_cannot_be_changed_and_tampering_shows(tmp_path):
    s = Store(tmp_path / "d" / "a.db")
    assert s.add_signal("one", {"side": 1}) and s.add_signal("two", {"side": -1})
    assert s.add_signal("one", {"side": -1}) is None and s.check_signals()
    for sql in ("UPDATE signals SET body='{}'", "DELETE FROM signals"):
        with pytest.raises(sqlite3.DatabaseError, match="cannot be changed"):
            s.run(sql)
    s.db.execute("DROP TRIGGER no_UPDATE_signals")
    s.run("UPDATE signals SET body='{\"side\": 9}' WHERE id=1")
    assert not s.check_signals()


# ---- data sources, checked against the formats in their documentation ----

def fetch(adapter_name, tf, replies, symbol="BTCUSDT", start=0.0):
    seen = []

    def reply(request):
        seen.append(request)
        assert request.method == "GET"
        return replies(request)
    web = sources.Web(httpx.MockTransport(reply))
    feed = Feed(web=web)
    a = {**feed.crypto, **feed.others}[adapter_name]
    return asyncio.run(a.candles(symbol, tf, start)), seen


def test_binance_pages_until_the_end():
    rows = [[k * H * 1000, "10", "12", "9", "11", "5", k * H * 1000 + H * 1000 - 1, "0", 1, "0", "0", "0"] for k in range(1600)]

    def reply(r):
        assert r.url.host == "fapi.binance.com" and r.url.path == "/fapi/v1/klines"
        first = int(r.url.params["startTime"])
        return httpx.Response(200, json=[x for x in rows if x[0] >= first][:int(r.url.params["limit"])])
    got, seen = fetch("binance", "1h", reply)
    assert len(got) == 1600 and len(seen) == 2 and got[0] == (0, 10, 12, 9, 11, 5, H)


def test_live_update_is_a_small_request():
    rows = [[int(time.time()) // H * H * 1000, "10", "12", "9", "11", "5", 0, "0", 1, "0", "0", "0"]]
    _, seen = fetch("binance", "1h", lambda r: httpx.Response(200, json=rows), start=time.time() - 2 * H)
    assert len(seen) == 1 and int(seen[0].url.params["limit"]) <= 6


def test_wrong_computer_clock_does_not_freeze_the_price():
    """This computer thinks it is 3 hours later than it is. The newest candle must still count as forming."""
    from email.utils import formatdate
    real = time.time() - 3 * H
    first = int(real // H) * H
    rows = [[(first - k * H) * 1000, "10", "12", "9", "11", "5", 0, "0", 1, "0", "0", "0"] for k in (2, 1, 0)]
    web = sources.Web(httpx.MockTransport(lambda r: httpx.Response(200, json=rows, headers={"date": formatdate(real, usegmt=True)})))
    closed, forming, _ = asyncio.run(Feed(web=web).series("crypto", "BTCUSDT", "1h"))
    assert forming and forming[0] == first and closed[-1][0] == first - H


def test_blocked_source_is_an_error_not_demo_data():
    with pytest.raises(sources.SourceError) as e:
        fetch("binance", "1h", lambda r: httpx.Response(451, json={}))
    assert e.value.code == "waiting"


def test_upstox_india(monkeypatch):
    monkeypatch.setenv("UPSTOX_TOKEN", "t")
    day = [["2026-12-24T15:15:00+05:30", 11, 12, 10, 11.5, 700, 0], ["2026-12-24T09:15:00+05:30", 10, 11, 9, 11, 900, 0]]      # newest first

    def reply(r):
        assert r.headers["authorization"] == "Bearer t" and "NSE_EQ%7CINE002A01018" in r.url.raw_path.decode()
        return httpx.Response(200, json={"data": {"candles": [] if "intraday" in r.url.path else day}})
    got, _ = fetch("india", "1h", reply, "RELIANCE", time.time() - 5 * 86400)
    assert [c[4] for c in got] == [11, 11.5]
    assert got[0][6] - got[0][0] == H and got[1][6] - got[1][0] == 900           # the last candle ends when the market closes
    assert not Feed().others["india"].has_volume("NIFTY 50")


def test_alpaca_keeps_the_regular_session_and_starts_at_the_open(monkeypatch):
    monkeypatch.setenv("ALPACA_KEY", "k"), monkeypatch.setenv("ALPACA_SECRET", "s")
    times = ["13:30", "14:00", "14:30", "15:00", "15:30", "16:00", "20:30", "21:00"]          # New York opens at 14:30 UTC in winter
    bars = [{"t": f"2026-12-22T{t}:00Z", "o": 10, "h": 12 + k, "l": 9, "c": 11, "v": 100} for k, t in enumerate(times)]
    got, seen = fetch("us", "1h", lambda r: httpx.Response(200, json={"bars": bars, "next_page_token": None}), "SPY")
    assert [round((c[6] - c[0]) / 60) for c in got] == [60, 60, 30] and got[0][2] == 15 and got[0][5] == 200
    assert seen[0].url.params["feed"] == "sip"


def test_bad_candles_are_dropped():
    good = (0, 10, 12, 9, 11, 5, 1)
    assert sources.tidy([good, good, (1, 10, 9, 12, 11, 5, 2), (2, float("nan"), 1, 1, 1, 1, 3), (3, 0, 0, 0, 0, 0, 4)]) == [good]


def test_market_hours():
    from datetime import date
    assert hours.session("india", date(2027, 1, 26)) is None and hours.session("us", date(2027, 11, 27)) is None
    a, b = hours.session("us", date(2027, 11, 26))
    assert b - a == 3.5 * H                                                      # early close
    assert backtest.edge_of_session("india", "15m", hours.session("india", date(2026, 12, 28))[0] + 600, P)
    assert not hours.state("us", hours.session("us", date(2026, 12, 28))[0] - 60)["open"]


# ---- the whole service, on made-up candles served as if by an exchange ----

class Fixed(sources.Demo):
    """Stands in for a live exchange."""
    name = "Test exchange"

    def __init__(self, seed, shift=0):
        self.seed, self.shift = seed, shift

    async def candles(self, symbol, tf, start):
        step = sources.TIMEFRAMES[tf]
        now = time.time() - self.shift
        first = int(now // step) - 1200
        return [c for c in walk(1201, self.seed + step, step, 0.012, first * step) if c[0] >= start]


def service(tmp_path, seed=1):
    s = Service(Store(tmp_path / "d" / "a.db"))
    s.feed.crypto["binance"] = Fixed(seed)
    s.feed.start_for = lambda market, tf, now, **k: now - 1300 * sources.TIMEFRAMES[tf]
    return s


def test_live_signal_is_logged_once_and_only_on_time(tmp_path):
    async def go():
        s = service(tmp_path)
        a = await s.analyse("crypto", "BTCUSDT", "4h")
        a["decision"] |= {"decision": "BUY", "side": 1, "setup": "sweep", "time": time.time() - 30}
        late = {**a, "decision": {**a["decision"], "time": time.time() - 2 * H}}
        for wrong in (late, {**a, "label": "DEMO"}, {**a, "label": "STALE"}, {**a, "decision": {**a["decision"], "decision": "NO TRADE"}}):
            await s.log(wrong)
        assert s.store.signals() == []
        await s.log(a), await s.log(a)
        assert len(s.store.signals()) == 1 and len(s.store.rows("SELECT * FROM notices")) == 1
    asyncio.run(go())


def test_signal_results_are_followed_and_block_a_second_signal(tmp_path):
    """The logged result must equal the backtest's own way of following the same plan."""
    async def go():
        s = service(tmp_path)
        a = await s.analyse("crypto", "BTCUSDT", "4h")
        closed, _, _ = await s.feed.series("crypto", "BTCUSDT", "4h")
        n = len(closed) - 80
        c = closed[n]
        plan = {"side": 1, "entry": c[4], "entry_far": c[4] * 0.99, "stop": c[4] * 0.97, "t1": c[4] * 1.04, "t2": c[4] * 1.06}
        body = {"market": "crypto", "symbol": "BTCUSDT", "tf": "4h", "source": a["source"], "side": 1, "decision": "BUY", "plan": plan, "time": c[6], "cost": 0.07, "changed_settings": {}}
        s.store.add_signal("x", body)
        assert len(s.open_signals("crypto", "BTCUSDT", "4h")) == 1
        await s.follow(), await s.follow()                       # twice: events must not repeat
        e = Engine(P)
        for x in closed:
            e.step(x)
        turns = {(v["at"], v["side"]) for v in e.events if v["kind"] == "CHoCH"}
        t = Trade(plan, P, 0.07)
        for j in range(n + 1, len(closed)):
            t.step(closed[j], (j, -1) in turns)
        got = s.store.signals()[0]
        assert [x["event"] for x in got["events"]] == [x[1] for x in t.events] and got["done"] and s.open_signals() == []
        assert t.status != "closed" or got["r"] == pytest.approx(t.r)
    asyncio.run(go())


def test_gap_in_candles_means_no_trade(tmp_path):
    async def go():
        s = service(tmp_path)
        real = s.feed.crypto["binance"].candles

        async def holes(*a):
            got = await real(*a)
            return got[:-10] + got[-8:]
        s.feed.crypto["binance"].candles = holes
        return (await s.analyse("crypto", "BTCUSDT", "4h"))["decision"]
    d = asyncio.run(go())
    assert d["decision"] == "NO TRADE" and ("Stale data", "Candles are missing in the last 50.") in d["fails"]


# ---- explanations ----

def test_explanation_uses_only_known_numbers(tmp_path):
    a = asyncio.run(service(tmp_path).analyse("crypto", "BTCUSDT", "4h"))
    f = insight.facts_from(a)
    text = insight.by_rules(f)
    assert set(text) == set(insight.FIELDS) and insight.numbers_ok(text, f)
    assert not insight.numbers_ok({**text, "trend": "Price will reach 123,456.78"}, f)
    assert asyncio.run(insight.write({**a, "source": "Binance futures"}, True))["author"] == "Written by the rule engine"


# ---- the web API ----

@pytest.fixture
def web(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "Service", lambda: service(tmp_path))
    monkeypatch.setattr(main, "WATCH", False)
    with TestClient(main.app, base_url="http://127.0.0.1") as w:
        yield w


def test_other_websites_cannot_send_anything(web):
    assert web.post("/api/settings", json={"ai": False}).status_code == 403
    assert web.post("/api/settings", json={"ai": False}, headers={"X-App": "1"}).status_code == 200


def test_settings_are_checked(web):
    def save(x):
        return web.post("/api/settings", json=x, headers={"X-App": "1"}).status_code
    assert save({"params": {"gate.min_score": 200}}) == 400 and save({"nonsense": 1}) == 400 and save({"cost": {"crypto": 50}}) == 400
    assert save({"params": {"gate.min_score": 70, "swing.left": 4}}) == 200
    changed = {p["name"]: p["value"] for p in web.get("/api/status").json()["params"] if p["value"] != p["default"]}
    assert changed == {"gate.min_score": 70, "swing.left": 4}


def test_status_never_contains_a_key(web, monkeypatch):
    monkeypatch.setenv("UPSTOX_TOKEN", "very-secret-token")
    r = web.get("/api/status")
    assert r.json()["keys"]["UPSTOX_TOKEN"] is True and "very-secret-token" not in r.text


def test_chart_answers_and_labels_demo(web):
    a = web.get("/api/chart?market=india&symbol=NIFTY 50&tf=1h&demo=true").json()
    assert a["label"] == "DEMO" and a["signals"] == [] and a["similar"] is None and len(a["candles"]) > 900
    assert web.get("/api/chart?market=moon&symbol=X&tf=1h").status_code == 400
    assert web.get("/api/chart?market=india&symbol=NIFTY 50&tf=1h").json()["code"] == "no_key"       # never demo data in its place


# ---- closing times and devices that remember ----

def test_every_candle_says_when_it_closes(web):
    a = web.get("/api/chart?market=india&symbol=NIFTY 50&tf=1h&demo=true").json()
    t = web.get("/api/tail?market=india&symbol=NIFTY 50&tf=1h&demo=true").json()
    assert all(len(c) == 7 and 0 < c[6] - c[0] <= 3600 for c in a["candles"] + t["closed"])
    assert abs(a["now"] - time.time()) < 5 and abs(t["now"] - time.time()) < 5
    if t["forming"]:
        assert t["forming"][0] <= t["now"] < t["forming"][6] + 5


def test_a_device_can_tell_that_the_server_forgot(web):
    app = {"X-App": "1"}
    assert web.get("/api/status").json()["forgot"] is True
    web.post("/api/settings", json={"leverage": 7}, headers=app)
    assert web.get("/api/status").json()["forgot"] is False
    q = "/api/drawings?market=crypto&symbol=BTCUSDT"
    assert web.get(q).json() is None                                     # never saved: the device may put its copy back
    web.post("/api/drawings", json={"market": "crypto", "symbol": "BTCUSDT", "items": []}, headers=app)
    assert web.get(q).json() == []                                       # deleted on purpose: nothing comes back


# ---- chart patterns ----

SHAPES = {  # turning points, 8 candles apart. The last leg stays short, so the newest point is only just confirmed
    "double-top": [100, 160, 130, 160, 140], "double-bottom": [160, 100, 130, 100, 120], "head-shoulders": [90, 140, 115, 165, 115, 140, 125], "inverse-shoulders": [170, 120, 145, 95, 145, 120, 135],
    "ascending": [100, 160, 115, 160, 130, 150], "descending": [160, 100, 145, 100, 130, 110], "symmetrical": [90, 170, 105, 155, 120, 140], "rising-wedge": [90, 140, 115, 152, 135, 148], "falling-wedge": [170, 120, 145, 108, 125, 112],
    "rising-channel": [90, 140, 110, 160, 130, 150], "falling-channel": [170, 120, 150, 100, 130, 110], "range": [100, 150, 100, 150, 100, 130], "broadening": [130, 145, 115, 160, 100, 130],
    "bull-flag": [60, 160, 146, 157, 142, 153], "bear-flag": [190, 90, 104, 93, 108, 97]}


def drawn(points, start=None):
    """Candles that walk from point to point, after a calm start that sets the ATR."""
    level, cs = points[0], []
    path = [level + (0.5 if n % 2 else -0.5) for n in range(40)]
    for a, b in zip(points, points[1:]):
        path += [a + (b - a) * k / 8 for k in range(1, 9)]
    for n, (o, c) in enumerate(zip(path, path[1:])):
        cs.append((n * 60.0, o, max(o, c) + 0.2, min(o, c) - 0.2, c, 1.0, n * 60.0 + 60))
    return cs


@pytest.mark.parametrize("key", SHAPES)
def test_every_shape_gets_its_own_name(key):
    cs = drawn(SHAPES[key])
    got = patterns.find(cs, [4.0] * len(cs), DEFAULTS)
    assert got and got["key"] == key and got["name"] == patterns.NAMES[key][0]


def test_lines_that_move_apart_are_not_a_channel():
    cs = drawn([90, 140, 110, 185, 125, 150])
    assert patterns.find(cs, [4.0] * len(cs), DEFAULTS)["key"] == "broadening"


def test_a_pattern_is_confirmed_broken_and_ended_by_closes_only():
    find = lambda points: patterns.find(cs := drawn(points), [4.0] * len(cs), DEFAULTS)
    assert find([100, 160, 130, 160, 140])["state"] == "forming" and find([100, 160, 130, 160, 125])["state"] == "confirmed"
    ended = find([100, 160, 130, 160, 95])                               # fell further than the pattern is high
    assert not ended or ended["key"] != "double-top"
    assert find([100, 150, 100, 150, 100, 156])["state"] == "broke up"
    assert patterns.find(drawn([100, 101]), [4.0] * 60, DEFAULTS) is None


def test_peaks_and_dips_never_move():
    import random
    rnd, v, cs = random.Random(5), 100.0, []
    for n in range(900):
        o, v = v, v + rnd.gauss(0, 1)
        cs.append((n * 60.0, o, max(o, v) + rnd.random(), min(o, v) - rnd.random(), v, 1.0, n * 60.0 + 60))
    full = patterns.pivots(cs, [2.0] * 900, 2.5)
    assert len(full) > 20 and all(a["kind"] != b["kind"] and a["i"] < b["i"] for a, b in zip(full, full[1:]))
    for n in range(50, 900, 37):
        assert patterns.pivots(cs[:n], [2.0] * n, 2.5) == [p for p in full if p["at"] < n]


def paused_web(code=418, **device):
    """A server whose address Binance refuses, and what the owner's device gets for the same addresses."""
    seen = []

    def reply(r):
        seen.append(r.url.host)
        return httpx.Response(code, json={"code": -1003, "msg": f"IP banned until {int((time.time() + 3600) * 1000)}."})
    return sources.Web(httpx.MockTransport(reply)), seen


async def helper(web, answers, asked):
    while True:
        for job in await web.device.work(1):
            asked.append(job["url"])
            web.device.answer(job["id"], *next(v for k, v in answers.items() if k in job["url"]))


ROWS = json.dumps([[int((time.time() // H - 3 + n) * H * 1000), "1", "3", "0.5", "2", "10"] for n in range(4)])


@pytest.mark.parametrize("futures,source", [((200, ROWS), "Binance futures"), ((0, ""), "Binance spot"), ((451, "{}"), "Binance spot")])
def test_prices_come_through_the_device_when_the_server_is_refused(futures, source):
    async def go():
        web, seen = paused_web()
        feed, asked = Feed(web=web), []
        with pytest.raises(SourceError) as e:                            # nobody has the page open yet
            await feed.series("crypto", "BTCUSDT", "1h")
        assert e.value.code == "waiting" and seen == ["fapi.binance.com"]
        task = asyncio.create_task(helper(web, {"fapi.binance.com": futures, "data-api": (200, ROWS)}, asked))
        await asyncio.sleep(0.05)
        closed, forming, _ = await feed.series("crypto", "BTCUSDT", "1h")
        task.cancel()
        assert len(closed) == 3 and forming and feed.adapter("crypto").name == source and "through your phone" in feed.note
        assert seen.count("fapi.binance.com") == 1                       # a pause is respected: the server itself does not ask again
        assert all(u.startswith(("https://fapi.binance.com/", "https://data-api.binance.vision/")) for u in asked)
    asyncio.run(go())


def test_a_server_that_is_not_refused_never_needs_the_device():
    async def go():
        web = sources.Web(httpx.MockTransport(lambda r: httpx.Response(200, text=ROWS)))
        feed = Feed(web=web)
        assert (await feed.series("crypto", "BTCUSDT", "1h"))[0] and not web.paused and not feed.note and web.device.count == 0
    asyncio.run(go())


def test_the_page_can_only_answer_a_question_that_was_asked(web):
    app = {"X-App": "1"}
    assert web.post("/api/relay", json={"id": 99, "status": 200, "text": "[]"}, headers=app).status_code == 200      # nothing waits for it, so nothing happens
    assert web.post("/api/relay", json={"id": 1, "status": 200, "text": "x" * 3_000_001}, headers=app).status_code == 400
    assert web.post("/api/relay", json={"id": 1, "status": 200, "text": ""}).status_code == 403


def test_a_source_that_changes_in_the_middle_is_never_mixed(tmp_path):
    async def go():
        s = service(tmp_path)
        futures, asked = s.feed.crypto["binance"], []
        real = futures.candles

        async def candles(symbol, tf, start):
            asked.append(tf)
            if len(asked) > 1:
                raise SourceError("blocked", "no")
            return await real(symbol, tf, start)
        spot = s.feed.crypto["binance-spot"]
        futures.candles, spot.candles = candles, real
        a = await s.analyse("crypto", "BTCUSDT", "1h")
        return a["source"], spot.name, len(asked)
    source, spot, asked = asyncio.run(go())
    assert source == spot and asked == 2


# ---- the lean ----

def test_the_lean_is_the_better_side_with_its_measured_past():
    from app.lean import PAST, lean
    x = lean({"buy": 51, "sell": 28}, "crypto", "15m")
    row = PAST["tf"]["15m"]
    assert (x["side"], x["kind"]) == (1, "clear") and x["past"]["right"] == row["leans"]["buy clear"]["right"] and x["past"]["n"] > 1000
    assert lean({"buy": 20, "sell": 60}, "crypto", "1h")["side"] == -1 and lean({"buy": 20, "sell": 60}, "crypto", "1h")["past"]["usual"] == round(100 - PAST["tf"]["1h"]["usual_up"], 1)
    assert lean({"buy": 40, "sell": 41}, "crypto", "1h") == {"side": 0, "kind": None, "past": None}
    assert lean({"buy": 60, "sell": 20}, "india", "1h")["past"] is None                      # never borrowed from another market
    for tf, r in PAST["tf"].items():                                                        # "it helped" needs even the low end to beat the costs
        for name, c in r["leans"].items():
            side, kind = name.split()
            lead = {"slight": 5, "clear": 15, "strong": 40}[kind]
            got = lean({"buy": 50 + lead * (side == "buy"), "sell": 50 + lead * (side == "sell")}, "crypto", tf)["past"]
            assert got["helped"] == (c["move"] - c["give"] > PAST["cost"] and c["right"] > 50)


def test_a_lean_is_never_logged_as_a_signal(tmp_path):
    async def go():
        s = service(tmp_path)
        a = await s.analyse("crypto", "BTCUSDT", "4h")
        a["decision"] |= {"decision": "NO TRADE", "lean": {"side": 1, "kind": "strong", "past": None}, "time": time.time() - 30}
        await s.log(a)
        return s.store.signals(10)
    assert asyncio.run(go()) == []
