#!/usr/bin/env python3
"""Phase 1 checks. Standard library only.   Run:  python3 tools/check_spec.py -v

1. Docs and settings agree.
2. The worked examples in the docs are arithmetically right.
3. The chart rules are exact: small reference versions give the expected answer on
   hand-drawn candles.
4. The rules do not repaint: replaying candle by candle equals one full run.
The production engine (Phase 3) must reproduce these same results.
"""
import json, math, random, re, unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = json.loads((ROOT / "config/rules.default.json").read_text())
COSTS = json.loads((ROOT / "config/costs.default.json").read_text())
MARKETS = json.loads((ROOT / "config/markets.json").read_text())
DOC = (ROOT / "docs/3-signal-rules.md").read_text()
P = {f"{g}.{k}": v["value"] for g, items in RULES["params"].items() for k, v in items.items()}

# ---- reference rules. A candle is (open, high, low, close) ----------------------------

def atr(c, n=P["atr.length"]):
    out, prev = [], None
    for i, (_, h, l, _c) in enumerate(c):
        tr = h - l if i == 0 else max(h - l, abs(h - c[i-1][3]), abs(l - c[i-1][3]))
        prev = tr if prev is None else (prev * (n - 1) + tr) / n
        out.append(prev)
    return out

def swings(c, left=P["swing.left"], right=P["swing.right"]):
    """[(confirmed_at, formed_at, 'H'|'L', price)] in the order they become known."""
    out = []
    for s in range(left, len(c) - right):
        a, b = range(s - left, s), range(s + 1, s + right + 1)
        if all(c[s][1] > c[j][1] for j in a) and all(c[s][1] >= c[j][1] for j in b):
            out.append((s + right, s, "H", c[s][1]))
        if all(c[s][2] < c[j][2] for j in a) and all(c[s][2] <= c[j][2] for j in b):
            out.append((s + right, s, "L", c[s][2]))
    return out

def structure(c, a, sw):
    """[(confirmed_at, 'BOS'|'CHOCH', 'up'|'down', broken price)]"""
    out, state, hi, lo, k = [], None, None, None, 0
    for i, (_, _, _, close) in enumerate(c):
        while k < len(sw) and sw[k][0] <= i:
            if sw[k][2] == "H": hi = sw[k][3]
            else: lo = sw[k][3]
            k += 1
        buf = P["structure.break_buffer_atr"] * a[i]
        if hi is not None and close > hi + buf:
            out.append((i, "CHOCH" if state == "down" else "BOS", "up", hi)); state, hi = "up", None
        elif lo is not None and close < lo - buf:
            out.append((i, "CHOCH" if state == "up" else "BOS", "down", lo)); state, lo = "down", None
    return out

def order_blocks(c, a, events):
    out = []
    for b, _, side, _ in events:
        for k in range(b - 1, max(-1, b - 1 - P["ob.lookback"]), -1):
            o, h, l, cl = c[k]
            if side == "up":
                ok = cl < o and c[b][3] - h >= P["ob.impulse_atr"] * a[b] and min(x[2] for x in c[k+1:b+1]) >= l
            else:
                ok = cl > o and l - c[b][3] >= P["ob.impulse_atr"] * a[b] and max(x[1] for x in c[k+1:b+1]) <= h
            if ok and h - l <= P["ob.max_height_atr"] * a[b]:
                out.append((b, k, side, l, h)); break
    return out

def fvgs(c, a):
    out = []
    for i in range(2, len(c)):
        need, mid = P["fvg.min_atr"] * a[i], c[i-1]
        if c[i][2] - c[i-2][1] >= need and c[i][2] > c[i-2][1] and mid[3] > mid[0]:
            out.append((i, "up", c[i-2][1], c[i][2]))
        if c[i-2][2] - c[i][1] >= need and c[i-2][2] > c[i][1] and mid[3] < mid[0]:
            out.append((i, "down", c[i][1], c[i-2][2]))
    return out

def sweeps(c, a, sw):
    """Each level ends once: 'sweep', 'taken' or 'minor' (poked, but not the extreme of the last
    major_lookback candles, so never scored). Levels become usable the candle after confirmation."""
    back = P["liq.major_lookback"]
    out, live, k = [], [], 0
    for i, (_, h, l, close) in enumerate(c):
        keep = []
        for kind, price in live:
            past = h - price if kind == "H" else price - l
            taken = close >= price if kind == "H" else close <= price
            if past > 0 and taken: out.append((i, "taken", kind, price))
            elif past > 0 and past >= P["liq.sweep_min_atr"] * a[i]:
                prior = c[max(0, i - back):i]
                beyond = max(x[1] for x in prior) - price if kind == "H" else price - min(x[2] for x in prior)
                out.append((i, "sweep" if beyond < P["liq.sweep_min_atr"] * a[i] else "minor", kind, price))
            else: keep.append((kind, price))
        live = keep
        while k < len(sw) and sw[k][0] <= i:
            live.append((sw[k][2], sw[k][3])); k += 1
    return out

def analyse(c):
    a = atr(c); sw = swings(c); st = structure(c, a, sw)
    return {"swings": sw, "structure": st, "order_blocks": order_blocks(c, a, st), "fvgs": fvgs(c, a), "sweeps": sweeps(c, a, sw)}

# ---- risk arithmetic ------------------------------------------------------------------

def position_size(account, risk_pct, entry, stop, cost_side_pct, step):
    per_unit = abs(entry - stop) + (entry + stop) * cost_side_pct / 100
    size = math.floor(account * risk_pct / 100 / per_unit / step + 1e-9) * step
    return size, per_unit, size * per_unit

def liquidation(entry, lev, mmr, long=True):
    return entry * (1 - 1/lev) / (1 - mmr) if long else entry * (1 + 1/lev) / (1 + mmr)

def from_closes(closes, wick=0.2):
    out, prev = [], closes[0]
    for x in closes:
        out.append((prev, max(prev, x) + wick, min(prev, x) - wick, x)); prev = x
    return out

# ---------------------------------------------------------------------------------------

class DocsMatchSettings(unittest.TestCase):
    def test_every_quoted_default_matches(self):
        quoted = re.findall(r"`([a-z]+\.[a-z0-9_]+)`(?:\s*=\s*(-?\d+(?:\.\d+)?))?", DOC)
        bad = [(k, v, P.get(k)) for k, v in quoted if k not in P or (v and float(v) != float(P[k]))]
        self.assertEqual(bad, [])

    def test_every_setting_is_explained(self):
        self.assertEqual([k for k in P if f"`{k}`" not in DOC], [])

    def test_settings_are_consistent(self):
        for g, items in RULES["params"].items():
            for k, v in items.items():
                self.assertTrue(v["min"] <= v["value"] <= v["max"] and v["label"], f"{g}.{k}")
        self.assertEqual(sum(v for k, v in P.items() if k.startswith("weights.")), 100)
        self.assertEqual(P["backtest.train_pct"] + P["backtest.validate_pct"] + P["backtest.test_pct"], 100)

    def test_holidays_are_weekdays(self):
        for m in ("NSE_BSE", "US"):
            for d in MARKETS[m]["holidays"]["2027"]:
                self.assertLess(date.fromisoformat(d).weekday(), 5, f"{m} {d}")


class WorkedExamples(unittest.TestCase):
    side = COSTS["crypto_perp"]["taker_pct"] + COSTS["crypto_perp"]["slippage_pct"]

    def test_position_size(self):
        size, per_unit, loss = position_size(10_000, P["risk.risk_pct"], 100_000, 98_500, self.side, 0.001)
        self.assertAlmostEqual(size, 0.061); self.assertAlmostEqual(per_unit, 1638.95, 2); self.assertAlmostEqual(loss, 99.98, 2)

    def test_liquidation_warning(self):
        self.assertAlmostEqual(liquidation(100_000, 25, .004), 96_385.54, 2)
        self.assertAlmostEqual(liquidation(100_000, 75, .004), 99_062.92, 2)
        self.assertLess(liquidation(100_000, 25, .004), 98_500)      # stop is reached first
        self.assertGreater(liquidation(100_000, 75, .004), 98_500)   # liquidated first: warn
        self.assertGreater(liquidation(100_000, 25, .004, long=False), 100_000)

    def test_cost_gate_minimum_stop(self):
        self.assertAlmostEqual(2 * self.side, 0.14)
        self.assertAlmostEqual(2 * self.side / P["gate.max_cost_r"], 0.70)


class RulesAreExact(unittest.TestCase):
    def test_swing_and_equal_neighbours(self):
        c = [(1, h, 0, 1) for h in (1, 2, 3, 5, 5, 3, 2, 1)]
        highs = [s for s in swings(c) if s[2] == "H"]
        self.assertEqual(highs, [(6, 3, "H", 5)])                    # one swing, known 3 candles later

    def test_bos_then_choch(self):
        up = [10, 11, 12, 13, 12, 11, 10.5, 11.5, 12.5, 14, 15, 16, 15, 14, 13, 12, 11, 10, 9]
        ev = analyse(from_closes(up))["structure"]
        self.assertEqual([(e[1], e[2]) for e in ev][:2], [("BOS", "up"), ("CHOCH", "down")])

    def test_wick_is_not_a_break(self):
        c = from_closes([10, 11, 12, 13, 12, 11, 10.5, 11.5])
        c.append((11.5, 20, 11.4, 12))                               # huge wick, close below the swing
        r = analyse(c)
        self.assertEqual(r["structure"], [])
        self.assertEqual([(s[1], s[2]) for s in r["sweeps"]], [("sweep", "H")])

    def test_only_major_levels_count_as_swept(self):
        c = from_closes([20, 19, 14, 10, 10.5, 11, 12, 13, 12, 11, 10.5, 11.5])  # 13 is a swing, but 20 is higher
        c.append((11.5, 14, 11.4, 12))
        self.assertEqual([s[1:3] for s in analyse(c)["sweeps"]], [("minor", "H")])

    def test_order_block_is_last_down_candle_before_break(self):
        c = from_closes([10, 11, 12, 13, 12, 11, 10.5, 10.2, 12, 14, 16])
        obs = analyse(c)["order_blocks"]
        self.assertEqual([(o[1], o[2]) for o in obs], [(7, "up")])

    def test_fair_value_gap(self):
        c = [(10, 10.5, 9.5, 10)] * 5 + [(10, 13, 10, 13), (13, 14, 12, 13.5)]
        self.assertEqual(fvgs(c, atr(c)), [(6, "up", 10.5, 12)])


class NoRepaint(unittest.TestCase):
    def test_replay_equals_full_run(self):
        """What was known at candle n must be identical whether or not later candles exist."""
        found = dict.fromkeys(("swings", "structure", "order_blocks", "fvgs", "sweeps"), 0)
        for seed in range(20):
            r, x, c = random.Random(seed), 100.0, []
            for _ in range(400):
                o = x + r.gauss(0, .1); x = max(1, o + r.gauss(0, 1))
                c.append((o, max(o, x) + abs(r.gauss(0, .4)), min(o, x) - abs(r.gauss(0, .4)), x))
            full = analyse(c)
            for k in found: found[k] += len(full[k])
            for n in range(20, 400, 7):
                part = analyse(c[:n])
                for k in full:
                    self.assertEqual(part[k], [e for e in full[k] if e[0] < n], f"{k} changed, seed {seed}, candle {n}")
        self.assertTrue(all(v > 100 for v in found.values()), found) # the test must exercise every rule


if __name__ == "__main__":
    unittest.main()
