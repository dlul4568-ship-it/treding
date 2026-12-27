"""The strategy tester and the record that survives restarts."""
import asyncio
import json
import random
import time
import types

import pytest

from app import insight, strategy
from app.config import DEFAULTS as P
from app.engine import C, H, L
from app.store import Store, fingerprint

HOUR = 3600.0


def walk(n, seed, drift=0.0, size=1.0, start=1000.0):
    rnd, v, out = random.Random(seed), start, []
    for k in range(n):
        o, steps = v, [rnd.gauss(drift, size / 2) for _ in range(4)]
        path = [o]
        for s in steps:
            path.append(path[-1] + s)
        v = path[-1]
        out.append((k * HOUR, o, max(path), min(path), v, 100 * rnd.uniform(0.4, 2.5), (k + 1) * HOUR))
    return out


def plan(**x):
    return strategy.tidy({"rules": {"candle": True}, **x})


def test_a_plan_is_checked_and_nothing_is_guessed():
    p = strategy.tidy({"rules": {"breakout": "55", "trend": 1}})
    assert p == {"rules": {"breakout": 55.0, "trend": True}, "side": "both", "trail": False, "stop": 2.0, "target": 2.0, "limit": 50, "recent": 3}
    for bad in ({}, {"rules": {}}, {"rules": {"magic": 1}}, {"rules": {"breakout": 9999}}, {"rules": {"trend": 1}, "side": "up"}, {"rules": {"trend": 1}, "stop": 0}, {"rules": {"trend": 1}, "stop": float("nan")}):
        with pytest.raises(ValueError):
            strategy.tidy(bad)


def test_no_rule_sees_the_future():
    """Cutting off the later candles must not change a single earlier answer."""
    cs, higher = walk(1100, 3), None
    full = strategy.study(cs, higher, P)
    for cut in (420, 650, 901):
        part = strategy.study(cs[:cut], higher, P)
        for key, (_, _, value, _, _) in strategy.RULES.items():
            for d in (1, -1):
                a, b = strategy._rule(key, value, full, d), strategy._rule(key, value, part, d)
                assert [bool(x) for x in a[:cut]] == [bool(x) for x in b], (key, d, cut)


def test_breakout_is_the_highest_high_before_this_candle():
    cs = walk(400, 9)
    s = {"candles": cs, "seen": {}}
    for d in (1, -1):
        slow = [i >= 20 and (cs[i][C] > max(c[H] for c in cs[i - 20:i]) if d == 1 else cs[i][C] < min(c[L] for c in cs[i - 20:i])) for i in range(400)]
        assert strategy._rule("breakout", 20, s, d) == slow and any(slow)


def test_a_state_that_stays_true_gives_one_entry():
    cs = [(k * HOUR, 10, 11, 9, 10, 1, (k + 1) * HOUR) for k in range(30)]
    s = {"candles": cs, "seen": {}, "trend": [0] * 5 + [1] * 10 + [0] * 5 + [1] * 10}
    assert strategy.entries(strategy.tidy({"rules": {"trend": 1}}), s, 1, 2) == [5, 20]


def bars(*rows):
    return {"candles": [(k * HOUR, *r, 1, (k + 1) * HOUR) for k, r in enumerate(rows)], "atr": [5.0] * len(rows)}


def test_trades_by_hand():
    go = lambda s, d=1, cost=0, funding=(), **x: strategy.trade(plan(**{"stop": 2, "target": 2, **x}), s, 0, d, cost, funding)       # entry 100, stop 90, target 120
    first = (100, 101, 99, 100)
    assert go(bars(first, (100, 121, 95, 118), first))["r"] == 2 and go(bars(first, (100, 121, 95, 118), first))["why"] == "target"
    assert go(bars(first, (100, 125, 89, 110), first))["r"] == -1                                          # both in one candle: the stop counts
    x = go(bars(first, (100, 105, 95, 100), (80, 85, 70, 75), first))
    assert x["r"] == -2 and x["why"] == "gap past the stop"                                                # filled at the worse price
    assert go(bars(first, (100, 105, 95, 104), (104, 106, 100, 105), first), limit=2)["r"] == 0.5          # time limit, at the close
    x = go(bars(first, (100, 116, 99, 115), (115, 116, 104, 106), first), trail=True, target=0)
    assert x["why"] == "trailing stop" and x["price"] == 105                                               # 115 - 10, known only after that close
    assert go(bars(first, (100, 105, 79, 81), first), d=-1)["r"] == 2                                      # selling is the mirror image
    assert go(bars(first, (100, 121, 95, 118), first), cost=0.1)["r"] == pytest.approx(2 - (100 + 120) * 0.001 / 10)
    assert go(bars(first, (100, 121, 95, 118), first), funding=[(HOUR * 1.5, 0.01)])["r"] == pytest.approx(2 - 0.1)
    assert go(bars(first, (100, 105, 95, 100))) == "open"                                                  # not finished: never counted


def test_random_prices_give_no_profit():
    """On a coin-toss market the test must show about zero before costs. Anything else would be a mistake in the test."""
    rs, chance = [], []
    for seed in range(6):
        s = strategy.study(walk(2500, 100 + seed), None, P)
        for idea in ({"rules": {"breakout": 20}}, {"rules": {"sweep": 1}}, {"rules": {"macd": 1}, "trail": True, "target": 0}):
            rs += [t["r"] for t in strategy.replay(strategy.tidy(idea), s, P, 0, [])]
        chance += strategy.luck(plan(), s, P, 0, [])
    assert len(rs) > 1500 and abs(sum(rs) / len(rs)) < 0.08 and abs(sum(chance) / len(chance)) < 0.08


def test_the_locked_part_is_kept_apart():
    s = strategy.study(walk(2500, 4), None, P)
    r = strategy.report(plan(), {"AAA": (s, []), "BBB": (strategy.study(walk(2500, 5), None, P), [])}, P, 0.07, "1h", 3)
    border = 300 + int(2200 * 0.8)
    assert all((t["at"] / HOUR - 1 >= border) == (t["part"] == "test") and (t["part"] == "test" or t["exit"] / HOUR <= border) for t in r["trades"])
    assert sum(r["parts"][k]["trades"] for k in ("build", "test")) == len(r["trades"]) > 100 and [x["locked"] for x in r["spans"]] == [False] * 4 + [True] * 2
    alone = strategy.report(plan(), {"AAA": (s, [])}, P, 0.07, "1h", 1)["parts"]["test"]
    many = strategy.report(plan(), {"AAA": (s, [])}, P, 0.07, "1h", 40)["parts"]["test"]
    assert many["r_low"] < alone["r_low"] and json.dumps(r)                                                # more ideas tried: a stricter check


# ---- the record ----

def signal(k, side=1):
    t = int(time.time()) - 90000 + k * 3600
    return f"Binance futures|crypto|BTCUSDT|1h|{t}|{side}", {"source": "Binance futures", "market": "crypto", "symbol": "BTCUSDT", "tf": "1h", "time": t, "side": side, "decision": "BUY" if side == 1 else "SELL", "plan": {"entry": 1}, "setup": "sweep", "score": 70}


def test_a_device_puts_the_record_back_after_a_restart(tmp_path):
    a = Store(tmp_path / "a" / "x.db")
    one = a.add_signal(*signal(1))
    a.add_signal(*signal(2, -1))
    a.run("INSERT INTO signal_events(signal,at,event,price,r) VALUES(?,?,?,?,?)", one, time.time(), "stop", 90.0, -1.02), a.run("INSERT INTO gaps(begin,finish) VALUES(?,?)", 1000.0, 2000.0)
    copy = json.loads(json.dumps(a.record()))
    b = Store(tmp_path / "b" / "x.db")                                    # the server after a restart, with one newer signal already
    b.add_signal(*signal(3))
    assert b.put_back(copy) == 2 and b.put_back(copy) == 0 and b.check_signals()
    got = b.signals()
    assert [s["time"] for s in got] == sorted((s["time"] for s in got), reverse=True) and got[-1]["r"] == -1.02 and got[-1]["done"] and len(b.record()["gaps"]) == 1
    assert {s["name"] for s in b.record()["signals"]} == {signal(k, d)[0] for k, d in ((1, 1), (2, -1), (3, 1))}


def test_a_changed_copy_is_refused_and_rows_here_never_change(tmp_path):
    a = Store(tmp_path / "a" / "x.db")
    a.add_signal(*signal(1))
    good = a.record()["signals"][0]
    body = json.loads(good["body"])
    seal = lambda s: {**s, "seal": fingerprint("record", s["name"], s["at"], s["body"])}
    bad = [{**good, "body": json.dumps({**body, "score": 99}, sort_keys=True)}, seal({**good, "body": json.dumps({**body, "side": -1})}), seal({**good, "at": time.time() + 9999}), seal({**good, "at": body["time"] - 5}), seal({**good, "name": "x"})]
    b = Store(tmp_path / "b" / "x.db")
    assert b.put_back({"signals": bad, "events": [{"name": good["name"], "at": 1, "event": "stop", "price": 1, "r": 9}], "gaps": [{"begin": 5, "finish": 4}]}) == 0
    assert b.signals() == [] and b.record()["gaps"] == []
    a.put_back({"signals": [seal({**good, "body": json.dumps({**body, "score": 1})})]})
    assert a.signals()[0]["score"] == 70 and a.check_signals()


# ---- words into rules ----

def test_claude_gets_only_the_words_and_the_rules(monkeypatch):
    import anthropic
    sent, answer = [], {"rules": [{"key": "rsi_turn", "value": 30}, {"key": "higher", "value": None}], "side": "buy", "stop": 2, "target": 3, "trail": False, "limit": 40, "recent": 3, "left_out": "News cannot be used."}

    class Fake:
        def __init__(self, **k):
            self.beta = types.SimpleNamespace(messages=self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def create(self, **k):
            sent.append(k)
            return types.SimpleNamespace(stop_reason="end_turn", content=[types.SimpleNamespace(type="text", text=json.dumps(answer))])
    monkeypatch.setattr(anthropic, "AsyncAnthropic", Fake)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False), monkeypatch.setattr(insight, "key", lambda n: "")
    with pytest.raises(ValueError):
        asyncio.run(insight.plan_from_words("buy when RSI turns up"))
    monkeypatch.setattr(insight, "key", lambda n: "secret-key")
    got = asyncio.run(insight.plan_from_words("buy when RSI turns up in an up trend"))
    assert got["plan"]["rules"] == {"rsi_turn": 30.0, "higher": True} and got["plan"]["side"] == "buy" and got["left_out"] == "News cannot be used."
    assert sent[0]["messages"] == [{"role": "user", "content": "buy when RSI turns up in an up trend"}] and "secret-key" not in json.dumps(sent, default=str)
    answer["stop"] = 500                                                  # outside the form: refused, not bent into shape
    with pytest.raises(ValueError):
        asyncio.run(insight.plan_from_words("buy when RSI turns up in an up trend"))


def test_a_refusal_is_explained_without_the_key(monkeypatch):
    e = types.SimpleNamespace(body={"error": {"message": "This key sk-ant-usr-abc123 needs a workspace."}})
    assert insight.reason(e) == "This key (key) needs a workspace." and insight.reason(types.SimpleNamespace(body=None)) == ""
    monkeypatch.setattr(insight, "key", lambda n: {"ANTHROPIC_API_KEY": "k", "ANTHROPIC_WORKSPACE_ID": "wrkspc_1"}.get(n, ""))
    assert insight.account(5)["default_headers"] == {"anthropic-workspace-id": "wrkspc_1"}
    monkeypatch.setattr(insight, "key", lambda n: {"ANTHROPIC_API_KEY": "k"}.get(n, ""))
    assert "default_headers" not in insight.account(5)
