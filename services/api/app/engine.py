"""The one rule engine, used by the chart, the live signals and the backtest.

Rules: docs/3-signal-rules.md. It takes one closed candle at a time and never sees a later one,
so nothing it says can change afterwards. Short rules are the long rules with prices negated.
"""
from bisect import bisect_left, bisect_right, insort

T, O, H, L, C, V, X = range(7)          # candle: open time, open, high, low, close, volume, close time (seconds)
ZONE_CAP, LEVEL_CAP = 60, 200           # newest zones and levels kept in memory per kind
SETUP_NAMES = {"sweep": "Sweep reversal", "retest": "Break and retest", "pullback": "Trend pullback"}
WORD = {1: "up", 0: "sideways", -1: "down", None: "not enough history"}


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def view(c, d):
    """Open, high, low, close as a long trader sees them. For shorts the chart is turned upside down."""
    return (c[O], c[H], c[L], c[C]) if d == 1 else (-c[O], -c[L], -c[H], -c[C])


def span(z, d):
    return (z["lo"], z["hi"]) if d == 1 else (-z["hi"], -z["lo"])


class Engine:
    def __init__(self, params, has_volume=True, day_of=None, week_of=None, light=False):
        self.p, self.has_volume, self.light = params, has_volume, light
        self.day_of, self.week_of = day_of, week_of
        self.c, self.atr, self.fast, self.slow, self.rsi, self.hist, self.trend = [], [], [], [], [], [], []
        self.macd, self.macd_sig, self.rvol, self.atr_pct = [], [], [], []
        self._gain = self._loss = self._m1 = self._m2 = self._sig = 0.0
        self._atr_sorted, self._vol_sum = [], 0.0
        self.swings, self.events, self.sweeps, self.equals = [], [], [], []
        self.state, self._hi, self._lo = 0, None, None
        self.levels = {"H": [], "L": []}
        self.zones, self.blocks, self.gaps = [], {1: [], -1: []}, {1: [], -1: []}
        self.swept, self.touched = {1: None, -1: None}, {1: [], -1: []}
        self._periods = {}

    # ---------- one candle ----------

    def step(self, c):
        i = len(self.c)
        self.c.append(c)
        self._indicators(i, c)
        found = self._swings(i)
        if not self.light:
            self.touched = {d: self._touches(i, c, d) for d in (1, -1)}     # judged on zones known before this candle
            self._age_zones(i, c)
            self._liquidity(i, c, found)
        event = self._structure(i, c, found)
        if not self.light:
            if event:
                self._order_block(i, event)
            self._gap(i)
            self._support(i, c, found)
        self._trend(i)

    def _indicators(self, i, c):
        p, close = self.p, c[C]
        prev = self.c[i - 1][C] if i else close
        tr = c[H] - c[L] if not i else max(c[H] - c[L], abs(c[H] - prev), abs(c[L] - prev))
        n = p["atr.length"]
        a = tr if not i else (self.atr[-1] * (n - 1) + tr) / n
        self.atr.append(a)

        def ema(last, x, length):
            return x if not i else last + (x - last) * 2 / (length + 1)
        self.fast.append(ema(self.fast[-1] if i else 0, close, p["trend.ema_fast"]))
        self.slow.append(ema(self.slow[-1] if i else 0, close, p["trend.ema_slow"]))
        n, ch = p["momentum.rsi_length"], close - prev
        self._gain += (max(ch, 0) - self._gain) / n
        self._loss += (max(-ch, 0) - self._loss) / n
        total = self._gain + self._loss
        self.rsi.append(100 * self._gain / total if total else 50.0)
        self._m1, self._m2 = ema(self._m1, close, p["momentum.macd_fast"]), ema(self._m2, close, p["momentum.macd_slow"])
        line = self._m1 - self._m2
        self._sig = ema(self._sig, line, p["momentum.macd_signal"])
        self.macd.append(line)
        self.macd_sig.append(self._sig)
        self.hist.append(line - self._sig)
        n = p["volume.length"]
        self.rvol.append(c[V] / (self._vol_sum / n) if self.has_volume and i >= n and self._vol_sum > 0 else None)
        self._vol_sum += c[V] - (self.c[i - n][V] if i >= n else 0)
        window = self._atr_sorted
        insort(window, a)
        if len(window) > p["volatility.window"]:
            window.pop(bisect_left(window, self.atr[i - p["volatility.window"]]))
        self.atr_pct.append(100 * bisect_left(window, a) / (len(window) - 1) if len(window) > 1 else 50.0)

    def _swings(self, i):
        left, right, out = self.p["swing.left"], self.p["swing.right"], []
        s = i - right
        if s < left:
            return out
        cs, me = self.c, self.c[s]
        if all(me[H] > cs[j][H] for j in range(s - left, s)) and all(me[H] >= cs[j][H] for j in range(s + 1, i + 1)):
            out.append({"at": i, "i": s, "kind": "H", "price": me[H]})
        if all(me[L] < cs[j][L] for j in range(s - left, s)) and all(me[L] <= cs[j][L] for j in range(s + 1, i + 1)):
            out.append({"at": i, "i": s, "kind": "L", "price": me[L]})
        self.swings += out
        return out

    def _structure(self, i, c, found):
        for s in found:
            if s["kind"] == "H":
                self._hi = s
            else:
                self._lo = s
        buf, side, broken = self.p["structure.break_buffer_atr"] * self.atr[i], 0, None
        if self._hi and c[C] > self._hi["price"] + buf:
            side, broken, self._hi = 1, self._hi, None
        elif self._lo and c[C] < self._lo["price"] - buf:
            side, broken, self._lo = -1, self._lo, None
        for e in self.events[-40:]:                         # has price closed back through the broken level?
            if e["held"] and (c[C] - e["price"]) * e["side"] < 0:
                e["held"] = False
        if not side:
            return None
        event = {"at": i, "i": broken["i"], "kind": "CHoCH" if self.state == -side else "BOS", "side": side, "price": broken["price"], "held": True}
        self.state = side
        self.events.append(event)
        return event

    def _trend(self, i):
        p = self.p
        votes = (self.fast[i] > self.slow[i]) - (self.fast[i] < self.slow[i]) + self.state
        back = p["trend.slope_lookback"]
        if i >= back:
            rise, need = self.slow[i] - self.slow[i - back], p["trend.slope_min_atr"] * self.atr[i]
            votes += (rise > need) - (rise < -need)
        self.trend.append(1 if votes >= 2 else -1 if votes <= -2 else 0)

    # ---------- zones ----------

    def _touches(self, i, c, d):
        _, _, low, close = view(c, d)
        out = []
        for b in self.blocks[d]:
            lo, hi = span(b, d)
            if low <= hi and close >= lo:
                out.append(("order block", lo, hi, 1.0 if b["state"] == "fresh" else 0.6, b["state"]))
        for g in self.gaps[d]:
            lo, hi = span(g, d)
            if g["state"] == "open" and not g["session"] and low <= hi and close >= lo:
                out.append(("fair value gap", lo, hi, 0.5, "open"))
        for z in self.zones:
            if z["side"] == d and z["touches"] >= self.p["sr.min_touches"]:
                lo, hi = span(z, d)
                if low <= hi and close >= lo:
                    power = self.strength(z, i)
                    if power >= self.p["sr.min_strength"]:
                        out.append(("support" if d == 1 else "resistance", lo, hi, power / 100, f"strength {power:.0f}"))
        return out

    def _age_zones(self, i, c):
        for d in (1, -1):
            _, _, low, close = view(c, d)
            for b in self.blocks[d]:
                lo, hi = span(b, d)
                if close < lo:
                    b["state"] = "broken"
                elif low <= hi:
                    b["state"] = "tested"
            self.blocks[d] = [b for b in self.blocks[d] if b["state"] != "broken"]
            for g in self.gaps[d]:
                lo, hi = span(g, d)
                if low <= lo:
                    g["state"] = "filled"
                elif low < hi:
                    g["state"] = "part filled"
            self.gaps[d] = [g for g in self.gaps[d] if g["state"] != "filled"]

    def _order_block(self, b, event):
        p, d, a, cs = self.p, event["side"], self.atr[b], self.c
        close = view(cs[b], d)[3]
        lowest = view(cs[b], d)[2]
        for k in range(b - 1, max(-1, b - 1 - p["ob.lookback"]), -1):
            o, h, l, cl = view(cs[k], d)
            if cl < o and close - h >= p["ob.impulse_atr"] * a and lowest >= l and h - l <= p["ob.max_height_atr"] * a:
                self.blocks[d].append({"at": b, "i": k, "side": d, "lo": cs[k][L], "hi": cs[k][H], "state": "fresh"})
                del self.blocks[d][:-ZONE_CAP]
                return
            lowest = min(lowest, l)

    def _gap(self, i):
        if i < 2:
            return
        need = self.p["fvg.min_atr"] * self.atr[i]
        for d in (1, -1):
            first, mid, last = (view(self.c[j], d) for j in (i - 2, i - 1, i))
            size = last[2] - first[1]
            if size > 0 and size >= need and mid[3] > mid[0]:
                lo, hi = sorted((first[1] * d, last[2] * d))
                jump = any(self.c[j][T] > self.c[j - 1][X] + 1 for j in (i - 1, i))     # spans a market close
                self.gaps[d].append({"at": i, "i": i - 1, "side": d, "lo": lo, "hi": hi, "state": "open", "session": jump})
                del self.gaps[d][:-ZONE_CAP]

    def strength(self, z, i):
        p = self.p
        touches = 40 * min(z["touches"], 5) / 5
        recent = 30 * 0.5 ** ((i - z["last"]) / p["sr.half_life"])
        if z["vols"]:
            points = touches + recent + 30 * clamp((sum(z["vols"]) / len(z["vols"]) - 0.5) / 1.5)
        else:
            points = (touches + recent) / 0.7               # no volume in this market: the other two parts fill the scale
        return points * z["power"]

    def _support(self, i, c, found):
        p, a, close = self.p, self.atr[i], c[C]
        buf = p["sr.break_atr"] * a
        for z in self.zones:
            if (z["side"] == 1 and close < z["lo"] - buf) or (z["side"] == -1 and close > z["hi"] + buf):
                z["side"], z["breaks"], z["power"] = -z["side"], z["breaks"] + 1, z["power"] / 2
        self.zones = [z for z in self.zones if z["breaks"] < 3 and i - z["last"] <= p["sr.max_age"]]
        for s in found:
            price, best, vol = s["price"], None, self.rvol[s["i"]]
            for z in self.zones:
                gap = max(z["lo"] - price, price - z["hi"], 0)
                if gap <= p["sr.join_atr"] * a and max(z["hi"], price) - min(z["lo"], price) <= p["sr.max_width_atr"] * a and (best is None or gap < best[0]):
                    best = (gap, z)
            if best:
                z = best[1]
                z["lo"], z["hi"], z["touches"], z["last"] = min(z["lo"], price), max(z["hi"], price), z["touches"] + 1, s["i"]
            else:
                half = p["sr.seed_half_atr"] * a
                z = {"at": i, "i": s["i"], "lo": price - half, "hi": price + half, "touches": 1, "last": s["i"], "vols": [], "breaks": 0,
                     "power": 1.0, "side": 1 if close >= price else -1}
                self.zones.append(z)
            if vol is not None:
                z["vols"].append(vol)

    # ---------- liquidity ----------

    def _liquidity(self, i, c, found):
        p, a = self.p, self.atr[i]
        poke, back = p["liq.sweep_min_atr"] * a, p["liq.major_lookback"]
        prior = self.c[max(0, i - back):i]
        for kind, d in (("H", -1), ("L", 1)):               # sweeping lows is good for longs
            _, _, low, close = view(c, d)
            edge, keep = None, []
            for lv in self.levels[kind]:
                price = lv["price"] * d
                past = price - low
                if past > 0 and close <= price:
                    self._end_equal(lv, i, "taken")
                elif past > 0 and past >= poke:
                    if edge is None:
                        edge = min((view(x, d)[2] for x in prior), default=price)
                    major = price - edge < poke
                    self.sweeps.append({"at": i, "i": lv["i"], "kind": kind, "price": lv["price"], "major": major, "source": lv["source"]})
                    if major:
                        self.swept[d] = i
                    self._end_equal(lv, i, "swept")
                else:
                    keep.append(lv)
            self.levels[kind] = keep[-LEVEL_CAP:]
        for s in found:
            self._equal(i, s)
            self.levels[s["kind"]].append({"price": s["price"], "i": s["i"], "source": "swing"})
        for name, key_of in (("day", self.day_of), ("week", self.week_of)):
            if not key_of:
                continue
            key, now = key_of(c[T]), self._periods.get(name)
            if now and now[0] != key:                       # a new day or week: the finished one becomes two levels
                for kind, price, at in (("H", now[1], now[3]), ("L", now[2], now[4])):
                    if (kind == "H" and price > c[H]) or (kind == "L" and price < c[L]):
                        self.levels[kind].append({"price": price, "i": at, "source": f"previous {name}"})
            if not now or now[0] != key:
                self._periods[name] = [key, c[H], c[L], i, i]
            else:
                if c[H] > now[1]:
                    now[1], now[3] = c[H], i
                if c[L] < now[2]:
                    now[2], now[4] = c[L], i

    def _equal(self, i, s):
        p, near = self.p, self.p["liq.equal_atr"] * self.atr[i]
        d = 1 if s["kind"] == "H" else -1
        for q in reversed(self.swings[:-1]):
            gap = s["i"] - q["i"]
            if gap > p["liq.max_gap"]:
                return
            if q["kind"] != s["kind"] or q is s or gap < p["liq.min_gap"] or abs(q["price"] - s["price"]) > near:
                continue
            top = max(q["price"] * d, s["price"] * d)
            if all(view(x, d)[1] <= top for x in self.c[q["i"]:s["i"] + 1]):
                self.equals.append({"at": i, "i": q["i"], "i2": s["i"], "kind": s["kind"], "price": top * d, "state": "active"})
                return

    def _end_equal(self, lv, i, how):
        for e in self.equals[-30:]:
            if e["state"] == "active" and e["price"] == lv["price"]:
                e["state"] = how

    # ---------- setups, score, plan ----------

    def setups(self, d):
        """Every setup present on the candle that just closed, best-known first: [(name, level the stop goes behind)]"""
        p, i, a = self.p, len(self.c) - 1, self.atr[-1]
        o, h, l, cl = view(self.c[-1], d)
        if not (cl > o and cl - l >= (h - l) / 2):
            return []
        out = []
        if self.swept[d] == i:
            out.append(("sweep", l))
        for e in reversed(self.events[-40:]):
            if i - e["at"] > p["setup.retest_max_age"]:
                break
            price = e["price"] * d
            if e["side"] == d and i - e["at"] >= 2 and e["held"] and abs(l - price) <= p["setup.retest_atr"] * a and cl > price:
                out.append(("retest", price))
                break
        if self.trend[-1] == d:
            cleared = [t for t in self.touched[d] if cl > t[2]]
            if cleared:
                out.append(("pullback", max(cleared, key=lambda t: t[3])[1]))
        return out

    def plan(self, d, level):
        p, i, a = self.p, len(self.c) - 1, self.atr[-1]
        _, _, l, cl = view(self.c[-1], d)
        dist = max(cl - (min(level, l) - p["setup.stop_buffer_atr"] * a), p["setup.stop_min_atr"] * a, 1e-12)
        ahead = [lv["price"] * d for lv in self.levels["H" if d == 1 else "L"]]
        ahead += [span(b, d)[0] for b in self.blocks[-d]]
        ahead += [span(z, d)[0] for z in self.zones if z["side"] == -d and z["touches"] >= p["sr.min_touches"] and self.strength(z, i) >= p["sr.min_strength"]]
        ahead = sorted(x for x in ahead if x > cl)
        t1 = ahead[0] if ahead and ahead[0] <= cl + p["setup.far_target_r"] * dist else cl + p["setup.default_t1_r"] * dist
        t2 = next((x for x in ahead if x >= t1 + 0.5 * dist), t1 + dist)
        t2 = max(min(t2, cl + 5 * dist), t1)
        return {"side": d, "entry": cl * d, "entry_far": (cl - p["setup.entry_depth_atr"] * a) * d, "stop": (cl - dist) * d, "t1": t1 * d, "t2": t2 * d,
                "risk": dist, "rr": (t1 - cl) / dist, "rr2": (t2 - cl) / dist, "too_wide": dist > p["setup.stop_max_atr"] * a}

    def score(self, d, plan, higher, funding=None):
        """Points for one direction: [(part, points, most possible, why)]. It counts agreement. It is not a chance of winning."""
        p, i = self.p, len(self.c) - 1
        long = d == 1
        parts = []
        trends, shares = [self.trend[-1], *higher], (0.40, 0.35, 0.25)
        used = [(t, w) for t, w in zip(trends, shares) if t != "none"]
        good = sum(w * (0.5 if t is None else (t * d + 1) / 2) for t, w in used) / sum(w for _, w in used)
        parts.append(("Trend", good, p["weights.trend"], "This timeframe is " + WORD[trends[0]] + "; higher ones are " + " and ".join(WORD[t] for t, _ in used[1:]) if len(used) > 1 else "This timeframe is " + WORD[trends[0]]))
        e = self.events[-1] if self.events else None
        good = max(0.0, 1 - (i - e["at"]) / p["structure.max_age"]) if e and e["side"] == d else 0.0
        parts.append(("Structure", good, p["weights.structure"], f"Last break was {'upward' if e['side'] == 1 else 'downward'} ({e['kind']}), {i - e['at']} candles ago" if e else "No structure break yet"))
        zones = self.touched[d]
        good, why = 0.0, "No useful zone was touched"
        if zones:
            best = max(zones, key=lambda t: t[3])
            both = any(a[0] != b[0] and a[1] <= b[2] and b[1] <= a[2] for a in zones for b in zones)
            good, why = min(1.0, best[3] + 0.2 * both), f"Touched {best[0]} ({best[4]})" + (", with a second zone in the same place" if both else "")
        parts.append(("Zones", good, p["weights.zones"], why))
        recent = self.swept[d] is not None and i - self.swept[d] <= p["liq.sweep_max_age"]
        room = [lv["price"] * d for lv in self.levels["H" if long else "L"] if lv["price"] * d > plan["entry"] * d]
        clear = bool(room) and min(room) - plan["entry"] * d >= 1.5 * plan["risk"]
        names = ("Lows", "highs") if long else ("Highs", "lows")
        parts.append(("Liquidity", 0.7 * recent + 0.3 * clear, p["weights.liquidity"],
                      f"{names[0]} {'were' if recent else 'were not'} swept recently; untouched {names[1]} are {'far enough away to aim at' if clear else 'too near or missing'}"))
        o, _, _, cl = view(self.c[-1], d)
        if self.has_volume:
            rv = self.rvol[-1]
            good = clamp((rv - p["volume.rvol_low"]) / (p["volume.rvol_high"] - p["volume.rvol_low"])) if rv is not None and cl > o else 0.0
            parts.append(("Volume", good, p["weights.volume"], f"Volume was {rv:.1f}× normal" if rv is not None else "No volume average yet"))
        n = p["momentum.rsi_rise"]
        rsi = [x if long else 100 - x for x in (self.rsi[-1], self.rsi[-1 - n] if i >= n else self.rsi[-1])]
        a, b = rsi[1] < rsi[0] < p["momentum.rsi_cap"], i > 0 and (self.hist[-1] - self.hist[-2]) * d > 0
        parts.append(("Momentum", 0.5 * a + 0.5 * b, p["weights.momentum"], f"RSI {self.rsi[-1]:.0f} {'supports' if a else 'does not support'} it; MACD {'is improving' if b else 'is not improving'} for this direction"))
        q = self.atr_pct[-1]
        good = 1.0 if p["volatility.inner_low"] <= q <= p["volatility.inner_high"] else 0.5 if p["volatility.outer_low"] <= q <= p["volatility.outer_high"] else 0.0
        parts.append(("Volatility", good, p["weights.volatility"], f"Candle size is larger than {q:.0f}% of recent candles"))
        most = sum(w for _, _, w, _ in parts) or 1
        parts = [(name, 100 * good * w / most, 100 * w / most, why) for name, good, w, why in parts]
        total = sum(x[1] for x in parts)
        if funding is not None and funding == d:
            parts.append(("Funding", -p["crypto.funding_penalty"], 0, f"Funding shows crowded {'longs' if long else 'shorts'}"))
            total -= p["crypto.funding_penalty"]
        return clamp(total, 0, 100), parts

    def decide(self, higher, cost_side_pct, funding=None, outside=(), min_score=None, only_setups=False):
        """BUY, SELL or NO TRADE for the candle that just closed. `outside` holds failed checks about data and market hours."""
        p, i = self.p, len(self.c) - 1
        min_score = p["gate.min_score"] if min_score is None else min_score
        found = {d: self.setups(d) for d in (1, -1)}
        if only_setups and not (found[1] or found[-1]):
            return None
        both = {}
        for d in (1, -1):
            level = found[d][0][1] if found[d] else view(self.c[-1], d)[2]
            plan = self.plan(d, level)
            score, parts = self.score(d, plan, higher, funding)
            both[d] = (score, parts, plan)
        choices = [d for d in (1, -1) if found[d]] or [1, -1]
        d = max(choices, key=lambda x: both[x][0])
        score, parts, plan = both[d]
        cost = 2 * cost_side_pct / 100 * abs(plan["entry"])
        plan["cost_r"] = cost / plan["risk"]
        plan["rr_net"] = (plan["rr"] * plan["risk"] - cost) / (plan["risk"] + cost)
        name = found[d][0][0] if found[d] else None
        big = next((t for t in reversed(higher) if t not in (None, "none")), 0)
        fails = list(outside)

        def gate(bad, title, text):
            if bad:
                fails.append((title, text))
        gate(i + 1 < p["gate.warmup"], "Warm-up", f"Only {i + 1} closed candles. The rules need {p['gate.warmup']}.")
        gate(not name, "No setup", "None of the three setups happened on the last closed candle.")
        gate(score < min_score, "Weak", f"The better direction scores {score:.0f}. It needs {min_score:g}.")
        gate(score - both[-d][0] < p["gate.min_lead"], "Conflicting", f"Buy scores {both[1][0]:.0f} and sell scores {both[-1][0]:.0f}. The lead must be {p['gate.min_lead']:g}.")
        gate(big == -d and not (name == "sweep" and score >= p["gate.reversal_min_score"]), "Against the big trend", "The highest timeframe points the other way.")
        gate(plan["too_wide"], "Stop too far", f"The stop would be more than {p['setup.stop_max_atr']:g} average candles away.")
        gate(plan["rr"] < p["gate.min_rr"] or plan["rr_net"] < p["gate.min_rr_net"], "Not enough room", f"Target 1 is {plan['rr']:.2f}R away, or {plan['rr_net']:.2f}R after costs.")
        gate(plan["cost_r"] > p["gate.max_cost_r"], "Costs too high", f"Fees and slippage would take {plan['cost_r'] * 100:.0f}% of the money at risk.")
        gate(self.atr_pct[-1] > p["gate.max_atr_pct"], "Wild market", "Candles are among the largest of the recent past.")
        return {"side": d, "decision": "NO TRADE" if fails else "BUY" if d == 1 else "SELL", "setup": name, "setups": [s for s, _ in found[d]], "score": score, "scores": {"buy": both[1][0], "sell": both[-1][0]},
                "parts": parts, "plan": plan, "fails": fails, "i": i, "time": self.c[-1][X]}


# ---------- higher timeframes ----------

def trend_line(candles, params):
    """Trend of a higher timeframe at each of its closes: ([close times], [trend]). Fewer than 60 candles count as unknown."""
    e = Engine(params, light=True)
    for c in candles:
        e.step(c)
    return [c[X] for c in candles], [t if n >= 60 else None for n, t in enumerate(e.trend)]


def trend_at(line, close_time):
    """Only a higher candle that had already closed may be used."""
    if line is None:
        return "none"
    k = bisect_right(line[0], close_time)
    return line[1][k - 1] if k else None


# ---------- what happens after a signal ----------

class Trade:
    """Follows one plan candle by candle with careful fills. If a candle hits stop and target, the stop counts."""
    def __init__(self, plan, params, cost_side_pct, funding=(), filled_at=None):
        self.p, self.plan, self.d, self.cost = params, plan, plan["side"], cost_side_pct / 100
        self.entry, self.stop, self.t1, self.t2 = (plan[k] * self.d for k in ("entry", "stop", "t1", "t2"))
        self.risk, self.funding = self.entry - self.stop, funding
        self.status, self.fill, self.fill_time, self.age, self.held, self.left, self.gross, self.paid = "waiting", None, None, 0, 0, 1.0, 0.0, 0.0
        self.events, self.exit_time, self.half = [], None, False
        if filled_at is not None:
            self._open(self.entry, filled_at)

    def _open(self, price, when):
        self.status, self.fill, self.fill_time = "open", price, when
        self.paid += abs(price) * self.cost
        self.events.append((when, "filled", price * self.d))

    def _exit(self, price, share, when, why):
        share = min(share, self.left)
        self.gross += (price - self.fill) * share
        self.paid += abs(price) * self.cost * share
        self._fund(when, share)
        self.left -= share
        self.events.append((when, why, price * self.d))
        if self.left <= 1e-9:
            self.status, self.exit_time = "closed", when

    def _fund(self, when, share):
        """Funding paid by the part being closed, for every funding time it was held through."""
        if self.funding:
            a = bisect_right(self.funding, (self.fill_time, 9e9))
            b = bisect_right(self.funding, (when, 9e9))
            self.paid += sum(r for _, r in self.funding[a:b]) * abs(self.fill) * share * self.d

    @property
    def r(self):
        return (self.gross - self.paid) / self.risk

    def close_now(self, price, when):
        self._exit(price * self.d, 1.0, when, "closed by you")

    def step(self, c, against=False):
        """`against` is True when this candle brought a change of character against the trade."""
        if self.status in ("closed", "expired", "cancelled"):
            return
        o, h, l, cl = view(c, self.d)
        end = c[X]
        market_fill = False
        if self.status == "waiting":
            self.age += 1
            if self.stop < o <= self.entry:
                self._open(o, c[T])
                market_fill = True
            elif o > self.entry > l:
                self._open(self.entry, c[T])
            if self.status == "waiting":
                if cl < self.stop or o <= self.stop or against:
                    self.status = "cancelled"
                    self.events.append((end, "cancelled before entry", cl * self.d))
                elif self.age >= self.p["setup.valid_candles"]:
                    self.status = "expired"
                    self.events.append((end, "not filled", cl * self.d))
                return
            if l <= self.stop:
                return self._exit(self.stop, 1.0, end, "stop")
            if not market_fill:                             # the high may have come before the fill, so targets wait
                return
        self.held += 1
        stop = self.fill if self.half else self.stop
        if o <= stop and not market_fill:
            return self._exit(o, 1.0, end, "stop at entry" if self.half else "stop")
        if l <= stop:
            return self._exit(stop, 1.0, end, "stop at entry" if self.half else "stop")
        if not self.half and h >= self.t1:
            self._exit(self.t1, self.p["setup.t1_share"], end, "target 1")
            self.half = True
        if self.status == "open" and self.half and h >= self.t2:
            return self._exit(self.t2, 1.0, end, "target 2")
        if self.status == "open" and self.held >= self.p["setup.time_stop"]:
            self._exit(cl, 1.0, end, "time limit")
