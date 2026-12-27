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
            ev = events.get(r["id"], [])
            out.append({"id": r["id"], "name": r["name"], "logged_at": r["at"], **json.loads(r["body"]), "events": ev, "done": any(e["event"] in DONE for e in ev),
                        "r": next((e["r"] for e in reversed(ev) if e["event"] in DONE), None)})
        return out

    def notice(self, title, text, link=""):
        return self.run("INSERT INTO notices(at,title,text,link) VALUES(?,?,?,?)", time.time(), title, text, link)


DONE = {"stop", "stop at entry", "target 2", "time limit", "not filled", "cancelled before entry"}
