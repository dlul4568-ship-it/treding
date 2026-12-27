"""One small database file on this computer: data/app.db. Signals and their results can be added but never changed."""
import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

from .config import CHOICES, DEFAULTS, RETIRED, ROOT
from .hours import NAMES

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals(id INTEGER PRIMARY KEY, name TEXT UNIQUE, at REAL, body TEXT, prev TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS signal_events(id INTEGER PRIMARY KEY, signal INTEGER, at REAL, event TEXT, price REAL, r REAL, UNIQUE(signal, event));
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, name TEXT, at REAL, body TEXT);
CREATE TABLE IF NOT EXISTS run_trades(run INTEGER, market TEXT, symbol TEXT, tf TEXT, setup TEXT, side INTEGER, score REAL, part TEXT, at REAL, r REAL);
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, market TEXT, symbol TEXT, side TEXT, price REAL, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY, at REAL, title TEXT, text TEXT, link TEXT);
CREATE TABLE IF NOT EXISTS drawings(name TEXT PRIMARY KEY, body TEXT);
CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, body TEXT);
CREATE TABLE IF NOT EXISTS sessions(name TEXT PRIMARY KEY, until REAL);
CREATE TABLE IF NOT EXISTS gaps(id INTEGER PRIMARY KEY, begin REAL, finish REAL);
"""
for _table in ("signals", "signal_events", "runs", "run_trades"):
    for _verb in "UPDATE DELETE".split():
        SCHEMA += f"CREATE TRIGGER IF NOT EXISTS no_{_verb}_{_table} BEFORE {_verb} ON {_table} BEGIN SELECT RAISE(ABORT, 'records cannot be changed'); END;\n"


def fingerprint(prev, name, at, body):
    return hashlib.sha256("|".join((prev, name, repr(at), body)).encode()).hexdigest()


class Store:
    def __init__(self, path: Path = ROOT / "data" / "app.db"):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.executescript(SCHEMA)

    def rows(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def run(self, sql, *args):
        with self.lock:
            return self.db.execute(sql, args).lastrowid

    # settings
    def choices(self) -> dict:
        saved = {r["name"]: json.loads(r["body"]) for r in self.rows("SELECT * FROM settings")}
        c = {**CHOICES, "params": {}, **{k: v for k, v in saved.items() if k not in RETIRED}}
        c["watch"] = [w for w in c["watch"] if w[0] in NAMES] or CHOICES["watch"]        # an older database may hold removed markets
        c["cost"] = {m: v for m, v in c["cost"].items() if m in NAMES}
        c["params"] = {k: v for k, v in c["params"].items() if k in DEFAULTS}
        return c

    def choose(self, name, value):
        self.run("INSERT INTO settings VALUES(?,?) ON CONFLICT(name) DO UPDATE SET body=excluded.body", name, json.dumps(value))

    # signals
    def add_signal(self, name: str, body: dict) -> int | None:
        text, at = json.dumps(body, sort_keys=True), time.time()
        with self.lock:
            if self.rows("SELECT 1 FROM signals WHERE name=?", name):
                return None
            last = self.rows("SELECT hash FROM signals ORDER BY id DESC LIMIT 1")
            prev = last[0]["hash"] if last else "start"
            return self.run("INSERT INTO signals(name,at,body,prev,hash) VALUES(?,?,?,?,?)", name, at, text, prev, fingerprint(prev, name, at, text))

    # The server on free hosting forgets its file at a restart. Every device keeps a copy of the record and hands back what is missing.
    def record(self) -> dict:
        """The whole record in plain rows. The seal shows if a copy was damaged."""
        names = {r["id"]: r["name"] for r in self.rows("SELECT id, name FROM signals")}
        return {"signals": [{"name": r["name"], "at": r["at"], "body": r["body"], "seal": fingerprint("record", r["name"], r["at"], r["body"])} for r in self.rows("SELECT name, at, body FROM signals ORDER BY id")],
                "events": [{"name": names[e["signal"]], "at": e["at"], "event": e["event"], "price": e["price"], "r": e["r"]} for e in self.rows("SELECT * FROM signal_events ORDER BY id") if e["signal"] in names],
                "gaps": [{"begin": g["begin"], "finish": g["finish"]} for g in self.rows("SELECT begin, finish FROM gaps ORDER BY id")]}

    def put_back(self, copy: dict) -> int:
        """Adds missing signals, results and pauses from a device's copy. It never changes a row that is here, and refuses rows that do not fit."""
        added, now = 0, time.time()
        with self.lock:
            for s in sorted(copy.get("signals", [])[:2000], key=lambda s: float(s["at"])):
                name, at, text = str(s["name"]), float(s["at"]), str(s["body"])
                if s.get("seal") != fingerprint("record", name, at, text) or not 0 < at <= now + 60 or len(text) > 60_000 or self.rows("SELECT 1 FROM signals WHERE name=?", name):
                    continue
                b = json.loads(text)
                parts = name.split("|")
                if parts[6:] not in ([], ["brandt"]) or (parts[6:] == ["brandt"]) != (b.get("setup") == "brandt") or [b.get("source"), b.get("market"), b.get("symbol"), b.get("tf"), str(int(b.get("time", 0))), str(b.get("side"))] != parts[:6] or b.get("decision") not in ("BUY", "SELL") or not isinstance(b.get("plan"), dict) or at < b["time"]:
                    continue
                last = self.rows("SELECT hash FROM signals ORDER BY id DESC LIMIT 1")
                prev = last[0]["hash"] if last else "start"
                self.run("INSERT INTO signals(name,at,body,prev,hash) VALUES(?,?,?,?,?)", name, at, text, prev, fingerprint(prev, name, at, text))
                added += 1
            ids = {r["name"]: r["id"] for r in self.rows("SELECT id, name FROM signals")}
            for e in copy.get("events", [])[:10000]:
                if e["name"] in ids and e["event"] in EVENTS:
                    number = [None if e[k] is None else float(e[k]) for k in ("at", "price", "r")]
                    self.run("INSERT OR IGNORE INTO signal_events(signal,at,event,price,r) VALUES(?,?,?,?,?)", ids[e["name"]], number[0], e["event"], number[1], number[2])
            have = {(round(g["begin"]), round(g["finish"])) for g in self.rows("SELECT begin, finish FROM gaps")}
            for g in copy.get("gaps", [])[-200:]:
                key = (round(float(g["begin"])), round(float(g["finish"])))
                if key not in have and 0 < key[0] < key[1] <= now + 60:
                    self.run("INSERT INTO gaps(begin,finish) VALUES(?,?)", float(g["begin"]), float(g["finish"]))
                    have.add(key)
        return added

    def check_signals(self) -> bool:
        """Every record carries a fingerprint of the one before it, so tampering with the file shows."""
        prev = "start"
        for r in self.rows("SELECT * FROM signals ORDER BY id"):
            if r["prev"] != prev or r["hash"] != fingerprint(prev, r["name"], r["at"], r["body"]):
                return False
            prev = r["hash"]
        return True

    def signals(self, limit=200):
        out = []
        events = {}
        for e in self.rows("SELECT * FROM signal_events ORDER BY at, id"):
            events.setdefault(e["signal"], []).append(e)
        for r in self.rows("SELECT * FROM signals ORDER BY id DESC LIMIT ?", limit):
            ev, body = events.get(r["id"], []), json.loads(r["body"])
            final = DONE - {"target 2"} | {"target 3"} if body.get("setup") == "brandt" else DONE
            out.append({"id": r["id"], "name": r["name"], "logged_at": r["at"], **body, "events": ev, "done": any(e["event"] in final for e in ev),
                        "r": next((e["r"] for e in reversed(ev) if e["event"] in final), None)})
        return sorted(out, key=lambda s: -s.get("time", s["logged_at"]))

    def notice(self, title, text, link=""):
        return self.run("INSERT INTO notices(at,title,text,link) VALUES(?,?,?,?)", time.time(), title, text, link)


EVENTS = {"filled", "target 1", "target 3", "stop", "stop at entry", "target 2", "time limit", "not filled", "cancelled before entry"}
DONE = {"stop", "stop at entry", "target 2", "time limit", "not filled", "cancelled before entry"}
