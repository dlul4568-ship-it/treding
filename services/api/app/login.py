"""Sign-in for the online version, with an ID and a password.

On your own computer there is no login, because only that computer can reach the app. Online, a web address is set, and then
nothing but the sign-in page is answered without a valid session. Two ways to run online:

- Your own server (server/install.sh): APP_DOMAIN is set and the login is kept in data/login.txt as a scrypt hash.
  Set or change it on the server:  python -m app.login
- A platform such as Render: it sets RENDER, PORT and RENDER_EXTERNAL_HOSTNAME, and the login comes from its private
  settings APP_USER and APP_PASSWORD. APP_DOMAIN can add your own domain.
"""
import getpass
import hashlib
import hmac
import os
import re
import secrets
import sys
import time
from collections import defaultdict

from .config import ROOT


def _setting(name: str) -> str:
    return os.environ.get(name, "").strip()


PLATFORM = bool(_setting("RENDER"))
DOMAINS = [d for d in (re.sub(r"^https?://|/.*$", "", x.strip().lower()) for x in (*_setting("APP_DOMAIN").split(","), _setting("RENDER_EXTERNAL_HOSTNAME"))) if d]
DOMAIN = DOMAINS[0] if DOMAINS else ""
ONLINE = PLATFORM or bool(DOMAIN)       # online always means a login, even if the address is unknown
FILE = ROOT / "data" / "login.txt"
COOKIE = "__Host-session"               # browsers accept this name only over HTTPS and only from this exact site
DAYS = 30
SHORTEST = 12
WINDOW = 15 * 60                        # how long a wrong try counts
TRIES = 20 if PLATFORM else 5           # behind a platform every visitor seems to have one address, so all tries are counted together


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=2 ** 26)


def wrong_with(user: str, password: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9._@-]{3,40}", user):
        return "The ID needs 3 to 40 letters, digits or . _ @ - and no spaces."
    if len(password) < SHORTEST:
        return f"The password needs at least {SHORTEST} characters. Several words together work well."
    return ""


def set_login(user: str, password: str) -> None:
    problem = wrong_with(user, password)
    if problem:
        raise ValueError(problem)
    salt = secrets.token_bytes(16)
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="ascii") as f:
        f.write(f"{user}${salt.hex()}${_hash(password, salt).hex()}")


def _known() -> tuple[str, bytes, bytes] | None:
    if PLATFORM:
        user, password = _setting("APP_USER"), os.environ.get("APP_PASSWORD", "")
        return None if wrong_with(user, password) else (user, _SALT, _hash(password, _SALT))
    try:
        user, salt, known = FILE.read_text(encoding="ascii").strip().split("$")
        return user, bytes.fromhex(salt), bytes.fromhex(known)
    except (OSError, ValueError):
        return None


_SALT = secrets.token_bytes(16)


def user() -> str:
    known = _known()
    return known[0] if known else ""


def not_ready() -> str:
    """Why the app must not go online yet, or nothing."""
    if not ONLINE or _known():
        return ""
    if PLATFORM:
        return "Set APP_USER and APP_PASSWORD in the platform's environment settings first. " + wrong_with(_setting("APP_USER"), os.environ.get("APP_PASSWORD", ""))
    return "Set an ID and password first: python -m app.login"


def is_right(name: str, password: str) -> bool:
    """Both parts are always checked, so the time taken does not tell which one was wrong. Capitals in the ID do not matter."""
    known = _known()
    if not known:
        return False
    same_name = hmac.compare_digest(name.strip().casefold().encode(), known[0].casefold().encode())
    same_password = hmac.compare_digest(_hash(password[:1000], known[1]), known[2])
    return same_name and same_password


class Door:
    """Sessions are random. Only their fingerprint is stored, so a copy of the database cannot be used to sign in."""
    def __init__(self, store):
        self.store, self.wrong = store, defaultdict(list)

    @staticmethod
    def _print(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    @staticmethod
    def _who(address: str) -> str:
        return "everyone" if PLATFORM else address

    def blocked(self, address: str) -> bool:
        who, now = self._who(address), time.time()
        self.wrong[who] = [t for t in self.wrong[who] if now - t < WINDOW]
        return len(self.wrong[who]) >= TRIES

    def failed(self, address: str) -> None:
        if len(self.wrong) > 10_000:
            self.wrong.clear()
        self.wrong[self._who(address)].append(time.time())

    def open(self, address: str) -> str:
        self.wrong.pop(self._who(address), None)
        token = secrets.token_urlsafe(32)
        self.store.run("DELETE FROM sessions WHERE until<?", time.time())
        self.store.run("INSERT INTO sessions VALUES(?,?)", self._print(token), time.time() + DAYS * 86400)
        return token

    def knows(self, token: str | None) -> bool:
        return bool(token) and bool(self.store.rows("SELECT 1 FROM sessions WHERE name=? AND until>?", self._print(token), time.time()))

    def close(self, token: str | None = None) -> None:
        """One session, or all of them."""
        if token:
            self.store.run("DELETE FROM sessions WHERE name=?", self._print(token))
        else:
            self.store.run("DELETE FROM sessions")


if __name__ == "__main__":
    name = input("Choose an ID for signing in: ").strip()
    first = getpass.getpass(f"Choose a password ({SHORTEST} characters or more, nothing shows while you type): ")
    if first != getpass.getpass("Type it again: "):
        sys.exit("The two did not match. Nothing was changed.")
    try:
        set_login(name, first)
    except ValueError as e:
        sys.exit(str(e))
    print("ID and password saved.")
