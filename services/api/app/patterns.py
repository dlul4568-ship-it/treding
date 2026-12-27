"""Names the shape price is making now: double top, triangle, channel, flag and so on.

Closed candles only. A peak or dip counts once price has turned back far enough, so it never moves afterwards.
The name describes the newest candles and can change with the next one. It is never part of a score or a signal.
"""
from .engine import C, H, L

NAMES = {  # key: (name, usual direction, lesson)
    "double-top": ("Double top", -1, "double"), "double-bottom": ("Double bottom", 1, "double"),
    "head-shoulders": ("Head and shoulders", -1, "shoulders"), "inverse-shoulders": ("Inverse head and shoulders", 1, "shoulders"),
    "bull-pennant": ("Bullish pennant", 1, "flag"), "bear-pennant": ("Bearish pennant", -1, "flag"),
    "bull-flag": ("Bull flag", 1, "flag"), "bear-flag": ("Bear flag", -1, "flag"),
    "ascending": ("Ascending triangle", 1, "triangle"), "descending": ("Descending triangle", -1, "triangle"), "symmetrical": ("Symmetrical triangle", 0, "triangle"),
    "rising-wedge": ("Rising wedge", -1, "wedge"), "falling-wedge": ("Falling wedge", 1, "wedge"),
    "rising-channel": ("Rising channel", 0, "channel"), "falling-channel": ("Falling channel", 0, "channel"),
    "range": ("Range", 0, "channel"), "broadening": ("Broadening", 0, "channel"),
}


def pivots(cs, atr, need):
    """Peaks and dips that take turns. Each is fixed at candle `at`, the first close that is `need` ATR away from it."""
    out, way, hi, lo = [], 0, 0, 0
    for i, c in enumerate(cs):
        if way >= 0 and c[H] >= cs[hi][H]:
            hi = i
        if way <= 0 and c[L] <= cs[lo][L]:
            lo = i
        if way >= 0 and hi < i and cs[hi][H] - c[C] >= need * atr[i]:
            out.append({"i": hi, "at": i, "kind": "H", "price": cs[hi][H]})
            way, lo = -1, min(range(hi + 1, i + 1), key=lambda j: (cs[j][L], -j))
        elif way <= 0 and lo < i and c[C] - cs[lo][L] >= need * atr[i]:
            out.append({"i": lo, "at": i, "kind": "L", "price": cs[lo][L]})
            way, hi = 1, max(range(lo + 1, i + 1), key=lambda j: (cs[j][H], j))
    return out


def through(a, b):
    slope = (b["price"] - a["price"]) / (b["i"] - a["i"])
    return lambda x: a["price"] + slope * (x - a["i"])


def _reversal(d, ps, n, close, a, p):
    """Tops when d is 1. Bottoms are the same rules upside down."""
    ps = [{**x, "price": x["price"] * d, "top": (x["kind"] == "H") == (d == 1)} for x in ps]
    close, eq, tall, off = close * d, p["pattern.equal_atr"] * a, p["pattern.min_height_atr"] * a, p["pattern.break_atr"] * a
    if not ps[-1]["top"]:
        return None

    def answer(key, line, first, top, height):
        now = line(n)
        if close > top + off or close < now - height:       # the idea failed, or the move is already done
            return None
        return {"key": key, "state": "confirmed" if close < now - off else "forming", "from": first, "confirm": now * d, "cancel": top * d, "height": height, "pole": None,
                "lines": [(first, n, line(first) * d, now * d), *([(x["i"], y["i"], x["price"] * d, y["price"] * d) for x, y in zip(tops, tops[1:])])]}
    if len(ps) >= 5:
        s1, l1, head, l2, s2 = ps[-5:]
        side, neck = p["pattern.shoulder_atr"] * a, through(l1, l2)
        if head["price"] >= max(s1["price"], s2["price"]) + eq and abs(s1["price"] - s2["price"]) <= side and abs(l1["price"] - l2["price"]) <= side and head["price"] - neck(head["i"]) >= tall and min(s1["price"], s2["price"]) > max(l1["price"], l2["price"]) + eq:
            tops = [s1, head, s2]
            got = answer("head-shoulders" if d == 1 else "inverse-shoulders", neck, s1["i"], head["price"], head["price"] - neck(head["i"]))
            if got:
                return got
    if len(ps) >= 4:
        l0, t1, low, t2 = ps[-4:]
        top = max(t1["price"], t2["price"])
        if abs(t1["price"] - t2["price"]) <= eq and top - low["price"] >= tall and t1["price"] - l0["price"] >= tall and l0["price"] < low["price"] - eq:      # it must come after a rise, otherwise it is a range
            tops = [t1, t2]
            return answer("double-top" if d == 1 else "double-bottom", lambda x: low["price"], t1["i"], top, top - low["price"])
    return None


def _lines(ps, cs, n, a, p):
    """The last two peaks and the last two dips give an upper and a lower line. Their slopes give the name."""
    last = ps[-4:]
    hs, ls = [x for x in last if x["kind"] == "H"], [x for x in last if x["kind"] == "L"]
    up, dn, first, end = through(*hs), through(*ls), last[0]["i"], last[-1]["i"]
    close, off, flat = cs[n][C], p["pattern.break_atr"] * a, p["pattern.flat_atr"] * a
    wide, narrow = up(first) - dn(first), up(end) - dn(end)
    if min(wide, narrow) <= 0 or max(wide, narrow) < p["pattern.min_height_atr"] * a or up(n) <= dn(n):
        return None
    if any(cs[j][C] > up(j) + a or cs[j][C] < dn(j) - a for j in range(first, end + 1)):
        return None                                         # price did not stay between the lines
    u, v = up(end) - up(first), dn(end) - dn(first)
    u, v = (u > flat) - (u < -flat), (v > flat) - (v < -flat)
    shape = "wedge" if narrow <= 0.75 * wide else "channel" if narrow <= wide / 0.75 else ""        # closer together, side by side, or apart
    key = {(0, 0): "range", (0, 1): "ascending", (-1, 0): "descending", (-1, 1): "symmetrical", (1, 1): shape and f"rising-{shape}", (-1, -1): shape and f"falling-{shape}"}.get((u, v)) or "broadening"
    mast = None
    if len(ps) >= 5:
        base, tip = ps[-5], last[0]
        pole, d = abs(tip["price"] - base["price"]), 1 if tip["kind"] == "H" else -1
        if pole >= p["pattern.pole_atr"] * a and tip["i"] - base["i"] <= 30 and max(wide, narrow) <= 0.5 * pole and all((tip["price"] - x["price"]) * d <= 0.5 * pole for x in last):
            kind = "pennant" if (u, v) == (-1, 1) else "flag" if (u, v) in ((0, 0), (-d, -d), (-d, 0), (0, -d)) else ""        # a small triangle, or a small channel
            if kind:
                key, mast = f"{'bull' if d == 1 else 'bear'}-{kind}", pole
    if close > up(n) + max(wide, narrow) or close < dn(n) - max(wide, narrow):
        return None                                         # price has already moved the full height away
    state = "broke up" if close > up(n) + off else "broke down" if close < dn(n) - off else "forming"
    return {"key": key, "state": state, "from": first, "above": up(n), "below": dn(n), "height": max(wide, narrow), "pole": mast, "lines": [(first, n, up(first), up(n)), (first, n, dn(first), dn(n))]}


def find(cs, atr, p):
    """The pattern at the last closed candle, or None when there is no clear one."""
    return shape(pivots(cs, atr, p["pattern.swing_atr"])[-6:], cs, len(cs) - 1, atr[len(cs) - 1], p)


def shape(ps, cs, n, a, p):
    """The same at candle n, from the turns known by then."""
    if len(ps) < 4:
        return None
    lines = _lines(ps, cs, n, a, p)
    flag = lines if lines and lines["pole"] else None
    for got in (flag, _reversal(1, ps, n, cs[n][C], a, p), _reversal(-1, ps, n, cs[n][C], a, p), lines):
        if got and n - got["from"] <= p["pattern.max_age"]:
            name, side, lesson = NAMES[got["key"]]
            return {**got, "name": name, "side": side, "lesson": lesson}
    return None
