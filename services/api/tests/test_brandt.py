"""The Brandt-inspired strategy: exact, never repainting, and honest about costs."""
import asyncio
import json
import time

import httpx
import pytest

from app import brandt, patterns, sources
from app.config import DEFAULTS as P
from app.feed import Feed
from app.service import Service
from app.store import Store
from test_strategy import walk as prices

HOUR = 3600.0


def test_no_break_is_changed_by_later_candles():
    cs = prices(2200, 21)
    full = brandt.walk(cs, [None, None], P, 0.07)["breaks"]
    assert len(full) > 15
    for cut in (700, 1333, 1900):
        assert brandt.walk(cs[:cut], [None, None], P, 0.07)["breaks"] == [s for s in full if s["i"] < cut]


def test_random_prices_give_no_profit():
    rs, luck, settings = [], [], brandt.tidy({"min_score": 50})
    for seed in range(14):
        cs = prices(3000, 300 + seed)
        found = brandt.walk(cs, [None, None], P, 0)
        rs += [t["r"] for t in brandt.trades(found, cs, settings, 0, [])]
        luck += brandt.chance(found, cs, 0, [], P, 100)
    assert len(rs) > 120 and abs(sum(rs) / len(rs)) < 0.2 and abs(sum(luck) / len(luck)) < 0.1


def bars(*rows):
    return [(k * HOUR, *r, 1, (k + 1) * HOUR) for k, r in enumerate(rows)]


PLAN = {"side": 1, "entry": 100, "stop": 90, "t1": 120, "t2": 130, "t3": 140}


def test_a_trade_by_hand():
    go = lambda *rows, plan=PLAN, cost=0, funding=(): brandt.follow(plan, bars(*rows), 0, cost, funding)
    x = go((100, 121, 99, 119), (119, 131, 118, 129), (129, 141, 128, 140))
    assert x["done"] and x["r"] == pytest.approx(0.5 * 2 + 0.25 * 3 + 0.25 * 4) and [e[1] for e in x["events"]] == ["filled", "target 1", "target 2", "target 3"]
    x = go((100, 121, 99, 119), (119, 120, 95, 97))
    assert x["why"] == "stop at entry" and x["r"] == pytest.approx(1.0)                      # half at 2R, the rest at the entry
    assert go((100, 125, 89, 110))["r"] == -1                                               # both in one candle: the stop counts
    assert go((100, 105, 95, 100), (80, 85, 70, 75))["r"] == -2                             # opened past the stop: the worse price
    assert go((125, 126, 120, 125)) is None and go((85, 90, 80, 88)) is None                # the open jumped too far
    assert not go((100, 105, 95, 100))["done"]
    short = {"side": -1, "entry": 100, "stop": 110, "t1": 80, "t2": 70, "t3": 60}
    assert go((100, 101, 79, 81), (81, 82, 59, 60), plan=short)["r"] == pytest.approx(0.5 * 2 + 0.25 * 3 + 0.25 * 4)
    assert go((100, 125, 89, 110), cost=0.1)["r"] == pytest.approx(-1 - 190 * 0.001 / 10)
    assert go((100, 125, 89, 110), funding=[(HOUR / 2, 0.01)])["r"] == pytest.approx(-1.1)


def test_every_setup_has_a_sound_plan():
    seen = 0
    for seed in range(6):
        cs = prices(2500, 40 + seed)
        for s in brandt.walk(cs, [None, None], P, 0.002)["breaks"]:
            p, d = s["plan"], s["side"]
            assert (p["entry"] - p["stop"]) * d > 0 and p["t1"] * d < p["t2"] * d < p["t3"] * d and 0 <= s["score"] <= 100
            assert s["score"] == pytest.approx(sum(x[1] for x in s["parts"])) and sum(x[2] for x in s["parts"]) == 100 and all(-1e-9 <= x[1] <= x[2] + 1e-9 for x in s["parts"])
            assert (cs[s["i"]][4] - s["edge"]) * d > 0                                       # a close past the boundary, never only a wick
            ok = not brandt.verdict(s, brandt.tidy({"min_score": 50}))         # made-up prices rarely reach the usual 65
            seen += ok
            assert not ok or (p["rr"] >= brandt.MIN_RR and s["score"] >= 50)
    assert seen > 5


def test_pennants_and_a_failed_flag():
    from test_app import drawn
    find = lambda points: patterns.find(cs := drawn(points), [4.0] * len(cs), P)
    assert find([60, 160, 135, 155, 141, 152])["key"] == "bull-pennant" and find([190, 90, 115, 95, 109, 98])["key"] == "bear-pennant"
    assert find([60, 160, 146, 157, 142, 153])["key"] == "bull-flag" and find([60, 160, 146, 157, 142, 153])["pole"] == pytest.approx(100, abs=2)


def test_size_comes_from_the_stop_and_danger_is_said():
    s = brandt.tidy({"account": 10000, "risk": 0.5, "leverage": 5})
    plan = {"side": 1, "entry": 100.0, "stop": 95.0, "t1": 110.0, "t2": 115.0, "t3": 120.0}
    x = brandt.position(plan, s, 10000, 0.07, 0.0001)
    assert x["loss"] == 50 and x["size"] * (5 + 195 * 0.0007) == pytest.approx(50) and x["liquidation"] == pytest.approx(80 / 0.995) and not x["warnings"]
    assert x["funding_day"] == pytest.approx(x["value"] * 0.0003)
    y = brandt.position(plan, {**s, "leverage": 20}, 10000, 0.07)
    assert "DANGER" not in " ".join(x["warnings"]) and any("DANGER" in w or "very close" in w for w in y["warnings"]) and y["size"] == x["size"]      # more leverage never means more size
    assert any("whole futures account" in w for w in brandt.position(plan, {**s, "margin": "cross"}, 10000, 0.07)["warnings"])
    z = brandt.position({"side": -1, "entry": 100.0, "stop": 108.0, "t1": 80.0, "t2": 75.0, "t3": 70.0}, {**s, "leverage": 20}, 10000, 0.07)
    assert "DANGER" in z["warnings"][0] and z["safe_leverage"] <= 10


def test_settings_are_checked():
    assert brandt.tidy({})["risk"] == 0.5 and brandt.tidy({"filters": {"rsi": 1, "x": 1}})["filters"]["rsi"] is True
    for bad in ({"risk": 50}, {"leverage": 7}, {"margin": "x"}, {"min_score": 10}, {"magic": 1}):
        with pytest.raises(ValueError):
            brandt.tidy(bad)


def test_filters_only_refuse():
    cs = prices(2500, 41)
    for s in brandt.walk(cs, [None, None], P, 0.07)["breaks"]:
        plain, strict = brandt.verdict(s, brandt.tidy({})), brandt.verdict(s, brandt.tidy({"filters": {k: True for k in brandt.FILTERS}}))
        assert len(strict) == len(plain) + sum(not ok for ok in s["filters"].values())


def test_the_journal_writes_once_follows_and_survives(tmp_path, monkeypatch):
    async def go():
        s = Service(Store(tmp_path / "a" / "x.db"))
        cs = prices(900, 7, start=1000)
        shift = time.time() - cs[-1][6] - 20
        cs = [(c[0] + shift, *c[1:6], c[6] + shift) for c in cs]
        found = brandt.walk(cs[:-3], [None, None], P, 0.07)
        n = len(cs) - 4
        plan = {"side": 1, "entry": cs[n][4], "stop": cs[n][4] - 500, "t1": cs[n][4] + 1000, "t2": cs[n][4] + 1500, "t3": cs[n][4] + 2000, "zone": cs[n][4], "risk": 500}
        real = found["breaks"][-1]
        found["breaks"].append({**real, "i": n, "side": 1, "score": 90, "fails": [], "plan": plan})
        live = [(c[0] + 3 * HOUR, *c[1:6], c[6] + 3 * HOUR) for c in cs[:-3]]

        async def classic(symbol, tf):
            return found, live, None
        s.classic_found = classic
        for _ in range(3):
            await s.log_classic("BTCUSDT", "1h")
        rows = s.store.signals(10)
        assert len(rows) == 1 and rows[0]["decision"] == "BUY" and rows[0]["name"].endswith("|1|brandt") and s.open_signals() == []       # the app's own rules do not see it
        after = [(live[-1][6] + k * HOUR, plan["entry"], plan["entry"] + 50, plan["entry"] - (600 if k == 2 else 50), plan["entry"], 1, live[-1][6] + (k + 1) * HOUR) for k in range(3)]

        async def later(*a):
            return after, set()

        async def none(*a):
            return []
        s._candles_after, s.feed.funding = later, none
        await s.follow_classic(), await s.follow_classic()
        got = s.store.signals(10)[0]
        assert got["done"] and got["r"] < -1 and [e["event"] for e in got["events"]] == ["filled", "stop"]
        book = s.journal()
        assert book["trades"] == 1 and book["streak"] == 1 and book["equity"] < book["start"]
        assert s.classic_guards({**brandt.tidy({}), "losses": 1}, book)[0][0] == "Losing streak"
        other = Store(tmp_path / "b" / "x.db")
        assert other.put_back(json.loads(json.dumps(s.store.record()))) == 1 and other.signals()[0]["r"] == got["r"] and other.check_signals()
    asyncio.run(go())


def test_bybit_as_documented():
    seen = []

    def reply(r):
        q = dict(r.url.params)
        seen.append(r.url.path)
        assert r.url.host == "api.bybit.com" and q["category"] == "linear"
        if r.url.path.endswith("/kline"):
            first, last = int(q["start"]), int(q["end"])
            times = [t for t in range((first + 3599999) // 3600000 * 3600000, last + 1, 3600000)][:1000]
            return httpx.Response(200, json={"retCode": 0, "result": {"list": [[str(t), "10", "12", "9", "11", "5", "55"] for t in reversed(times)]}})
        if r.url.path.endswith("/funding/history"):
            return httpx.Response(200, json={"retCode": 0, "result": {"list": [{"fundingRate": "0.0001", "fundingRateTimestamp": "1700000000000"}]}})
        return httpx.Response(200, json={"retCode": 0, "result": {"list": [{"openInterest": "110", "timestamp": "2"}, {"openInterest": "100", "timestamp": "1"}]}})
    a = Feed("bybit", web=sources.Web(httpx.MockTransport(reply))).adapter("crypto")

    async def go():
        cs = await a.candles("BTCUSDT", "1h", time.time() - 1500 * HOUR)
        return cs, await a.funding("BTCUSDT", 0), await a.open_interest("BTCUSDT")
    cs, funding, oi = asyncio.run(go())
    assert 1499 <= len(cs) <= 1501 and all(y[0] - x[0] == HOUR for x, y in zip(cs, cs[1:])) and funding == [(1700000000.0, 0.0001)] and oi["now"] == 110 and oi["before"] == 100
