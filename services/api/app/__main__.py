import os
import sys

import uvicorn

from . import login

if __name__ == "__main__":
    if login.not_ready():
        sys.exit(login.not_ready())
    print(f"Serving https://{login.DOMAIN}" if login.ONLINE else "Open http://127.0.0.1:8000 in your browser. Press Ctrl+C to stop.", flush=True)
    if login.PLATFORM:          # the platform adds HTTPS and is the only way in
        uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", 10000)), log_level="warning")
    else:                       # only this computer, or Caddy on the same server
        uvicorn.run("app.main:app", host="127.0.0.1", port=8000, log_level="warning", proxy_headers=login.ONLINE, forwarded_allow_ips="127.0.0.1")
