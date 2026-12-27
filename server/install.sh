#!/bin/bash
# Put Trading Analyst on an Ubuntu server, with HTTPS and a login.
# Run it from the unzipped folder:  bash server/install.sh
# Run it again with a newer version to update. Your keys, records and password stay.
set -euo pipefail

APP=/opt/trading-analyst
API=$APP/services/api
SETTINGS=/etc/trading-analyst.env
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

say() { printf '\n%s\n' "$*"; }
stop() { say "STOPPED: $*"; exit 1; }

[ "$(id -u)" = 0 ] || stop "Run this as root. On most servers: sudo bash server/install.sh"
. /etc/os-release
[ "$ID" = ubuntu ] && [ "${VERSION_ID%%.*}" -ge 24 ] || stop "This needs Ubuntu 24.04 or newer. This server has $PRETTY_NAME."
[ -f "$HERE/services/api/requirements.txt" ] || stop "Run this from the unzipped trading-analyst folder."

# ---- the web address ----
export DEBIAN_FRONTEND=noninteractive
command -v curl > /dev/null || { apt-get update -qq && apt-get install -y -qq curl > /dev/null; }
if [ -f "$SETTINGS" ]; then
  DOMAIN=$(sed -n 's/^APP_DOMAIN=//p' "$SETTINGS")
  say "Updating the app at https://$DOMAIN"
elif [ -n "${APP_DOMAIN:-}" ]; then
  DOMAIN=$APP_DOMAIN                      # set beforehand, so nothing is asked
  say "Installing the app for https://$DOMAIN"
else
  IP=$(curl -4 -fsS --max-time 10 https://api.ipify.org || hostname -I | awk '{print $1}')
  FREE="${IP//./-}.sslip.io"
  say "Your server's address is $IP."
  echo "If you own a domain name that already points to it, type it now, such as trade.example.com."
  read -r -p "Or press Enter to use the free address $FREE: " DOMAIN
  DOMAIN=$(printf '%s' "${DOMAIN:-$FREE}" | tr 'A-Z' 'a-z')
  [[ "$DOMAIN" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]] || stop "\"$DOMAIN\" is not a valid domain name. Type it without https:// or slashes."
fi

# ---- programs from Ubuntu itself ----
say "Installing what the server needs. This takes a few minutes."
apt-get update -qq
apt-get install -y -qq python3-venv caddy ufw unattended-upgrades curl > /dev/null
if [ "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -lt 1500000 ] && [ -z "$(swapon --noheadings 2>/dev/null)" ] && [ ! -e /swapfile ]; then
  fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap -q /swapfile && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab || echo "No swap space was added. The app can run without it."
fi

# ---- the app: its own user, code it cannot change, one folder it can write to ----
id analyst > /dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin analyst
mkdir -p "$APP"
if [ "$HERE" != "$APP" ]; then
  for part in config docs services tools server start.py README.md .env.example; do cp -r "$HERE/$part" "$APP/"; done
fi
[ -f "$APP/.env" ] || cp "$APP/.env.example" "$APP/.env"
mkdir -p "$APP/data"
chown -R root:analyst "$APP"
chmod -R u=rwX,g=rX,o= "$APP"
chown -R analyst:analyst "$APP/data"
[ -x "$API/.venv/bin/python" ] || python3 -m venv "$API/.venv"
"$API/.venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$API/requirements.txt"
chgrp -R analyst "$API/.venv"
chmod -R g=rX,o= "$API/.venv"

[ -f "$SETTINGS" ] || printf 'APP_DOMAIN=%s\nTZ=Asia/Kolkata\nPYTHONDONTWRITEBYTECODE=1\n' "$DOMAIN" > "$SETTINGS"

if [ ! -f "$APP/data/login.txt" ] && [ -f "$HERE/data/login.txt" ]; then
  install -o analyst -g analyst -m 600 "$HERE/data/login.txt" "$APP/data/login.txt"      # an ID and password set beforehand
  say "Your sign-in ID and password are already set."
fi
if [ ! -f "$APP/data/login.txt" ]; then
  say "Choose the ID and password you will use to open the app from anywhere."
  until (cd "$API" && runuser -u analyst -- env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m app.login); do echo "Try again."; done
fi

# ---- start with the server, restart after a crash ----
cat > /etc/systemd/system/trading-analyst.service <<EOF
[Unit]
Description=Trading Analyst
After=network-online.target
Wants=network-online.target

[Service]
User=analyst
WorkingDirectory=$API
EnvironmentFile=$SETTINGS
ExecStart=$API/.venv/bin/python -m app
Restart=always
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ReadWritePaths=$APP/data
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX

[Install]
WantedBy=multi-user.target
EOF

# ---- HTTPS ----
if [ -f /etc/caddy/Caddyfile ] && ! grep -q '^# trading-analyst' /etc/caddy/Caddyfile; then cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before; fi
cat > /etc/caddy/Caddyfile <<EOF
# trading-analyst
$DOMAIN {
	encode gzip
	reverse_proxy 127.0.0.1:8000
}
EOF
if [[ "$DOMAIN" =~ ^[a-z0-9-]+\.[a-z]+$ ]]; then       # a bare domain: send www visitors to it
  printf 'www.%s {\n\tredir https://%s{uri} permanent\n}\n' "$DOMAIN" "$DOMAIN" >> /etc/caddy/Caddyfile
fi

# ---- firewall: only the way you log in to the server, and the website ----
for port in $(sshd -T 2>/dev/null | awk '/^port /{print $2}' | sort -u) 22; do ufw allow "$port/tcp" > /dev/null; done
ufw allow 80/tcp > /dev/null
ufw allow 443/tcp > /dev/null
ufw --force enable > /dev/null

systemctl daemon-reload
systemctl enable --quiet trading-analyst caddy
systemctl restart trading-analyst
systemctl reload-or-restart caddy

for _ in $(seq 1 30); do curl -fsS -o /dev/null http://127.0.0.1:8000/ 2>/dev/null && break; sleep 1; done
curl -fsS -o /dev/null http://127.0.0.1:8000/ || { journalctl -u trading-analyst -n 20 --no-pager; stop "The app did not start. The lines above say why."; }

say "The app is running. Waiting for its security certificate…"
for _ in $(seq 1 20); do curl -fsS -o /dev/null --max-time 5 "https://$DOMAIN/" 2>/dev/null && { OK=1; break; }; sleep 3; done
if [ "${OK:-}" = 1 ]; then
  say "DONE. Open https://$DOMAIN on any device and sign in."
else
  say "The app runs, but https://$DOMAIN does not answer yet."
  echo "If you used your own domain, check that it points to this server. Also check that your hosting company's firewall allows ports 80 and 443. It can take a few minutes. To see why: journalctl -u caddy -n 30"
fi
echo "Your keys go in $APP/.env"
