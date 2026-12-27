#!/bin/bash
# Run once on a new Ubuntu server, for example as Hostinger's post-install script. It holds no passwords or keys.
# Afterwards, copying trading-analyst.zip to /root installs the app without questions. Copying a newer zip updates it.
# Change this line for another address:
DOMAIN="${APP_DOMAIN:-example.com}"
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
for _ in $(seq 1 30); do                    # a brand new server is often still busy with its own first updates
  apt-get update -qq && apt-get install -y -qq python3-venv unzip curl caddy ufw unattended-upgrades > /dev/null && break
  sleep 10
done
command -v unzip > /dev/null && command -v caddy > /dev/null

cat > /usr/local/sbin/analyst-install <<EOF
#!/bin/bash
# Started by systemd when /root/trading-analyst.zip appears.
set -euo pipefail
cd /root
size=-1
for _ in \$(seq 1 120); do                  # wait until the copy has finished: complete, and no longer growing
  now=\$(stat -c %s trading-analyst.zip)
  [ "\$now" = "\$size" ] && unzip -tq trading-analyst.zip > /dev/null 2>&1 && ready=1 && break
  size=\$now
  sleep 2
done
if [ -z "\${ready:-}" ]; then mv trading-analyst.zip trading-analyst.broken.zip; echo "The file did not arrive complete. Copy it again."; exit 1; fi
unzip -qo trading-analyst.zip
rm trading-analyst.zip
cd trading-analyst
APP_DOMAIN=$DOMAIN bash server/install.sh < /dev/null
EOF
chmod 700 /usr/local/sbin/analyst-install

cat > /etc/systemd/system/analyst-install.service <<'EOF'
[Unit]
Description=Install or update Trading Analyst from /root/trading-analyst.zip
After=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/analyst-install
EOF
cat > /etc/systemd/system/analyst-install.path <<'EOF'
[Unit]
Description=Wait for /root/trading-analyst.zip
[Path]
PathExists=/root/trading-analyst.zip
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now --quiet analyst-install.path
echo "READY for $DOMAIN: copy trading-analyst.zip to /root"
