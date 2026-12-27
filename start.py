"""Install (first time only), start the app and open it in your browser.

Windows:       py start.py
Mac or Linux:  python3 start.py
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API = ROOT / "services" / "api"
VENV = API / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
NEEDS = API / "requirements.txt"
DONE = VENV / "installed.txt"        # a copy of requirements.txt, written only after a full install
PORT = 8000
URL = "http://127.0.0.1:%d" % PORT


def stop(message):
    print("\n" + message)
    if os.name == "nt" and sys.stdin and sys.stdin.isatty():
        input("Press Enter to close.")      # keeps the window open after a double-click
    sys.exit(1)


def answering():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def install():
    if PYTHON.exists() and DONE.exists() and DONE.read_text() == NEEDS.read_text():
        return
    print("First start: installing what the app needs. This takes a minute or two and needs internet.")
    if subprocess.call([sys.executable, "-m", "venv", str(VENV)]) != 0:
        stop("Python could not prepare its folder. On Ubuntu or Debian, run: sudo apt install python3-venv")
    if subprocess.call([str(PYTHON), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", str(NEEDS)]) != 0:
        stop("The install did not finish. Check your internet connection, then run this again.")
    DONE.write_text(NEEDS.read_text())


def key_file():
    env = ROOT / ".env"
    if env.exists():                # a key file from an older version: add the names it does not have yet
        text = env.read_text(encoding="utf-8-sig")
        have = {line.partition("=")[0].strip() for line in text.splitlines()}
        names = [line for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines() if line.endswith("=") and line[:-1] not in have]
        if names:
            with open(str(env), "a", encoding="utf-8") as f:
                f.write(("" if text.endswith("\n") or not text else "\n") + "\n".join(names) + "\n")
    else:
        shutil.copyfile(str(ROOT / ".env.example"), str(env))
        if os.name != "nt":
            env.chmod(0o600)        # only you can read it


def open_when_ready():
    for _ in range(60):
        if answering():
            webbrowser.open(URL)
            return
        time.sleep(0.5)


def main():
    if sys.version_info < (3, 11):
        stop("This needs Python 3.11 or newer. You have %d.%d. Get it from https://www.python.org/downloads/" % sys.version_info[:2])
    if answering():
        stop("Something is already running at %s. If it is this app, just open that address. If not, close that program first." % URL)
    install()
    key_file()
    threading.Thread(target=open_when_ready, daemon=True).start()
    try:
        code = subprocess.call([str(PYTHON), "-m", "app"], cwd=str(API))
    except KeyboardInterrupt:
        print("\nStopped.")
        return
    if code:
        stop("The app stopped because of the problem shown above.")


if __name__ == "__main__":
    main()
