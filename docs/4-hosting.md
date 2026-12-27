# Put it online

This gives the app a web address, so you can open it from your phone or any computer. Online it always asks for an ID and password. Choose one way:

| | A. Render, free | B. Your own small server |
|---|---|---|
| Cost | [₹0](https://render.com/docs/free) | From about [₹430 a month](https://www.techplained.com/cheapest-vps-india) |
| Opening it | [About a minute after 15 idle minutes](https://render.com/docs/free) | Straight away |
| Signals and Telegram alerts all day | No, it sleeps | Yes |
| Watchlist, paper trades, signal history | [Lost at every restart](https://render.com/docs/free) | Kept |
| Your own domain | Yes | Yes |

CoinSwitch's API licence is [for use in India](https://api-trading.coinswitch.co/resources/terms). Render has no Indian location that I know of, so a server in India fits those terms better.

# A. Render, from GitHub

1. Sign in at [render.com](https://render.com) with your GitHub account and allow it to see this repository.
2. Choose **New**, then **Blueprint**, and pick the repository. Render reads `render.yaml` and asks for four values:
   - `APP_USER` and `APP_PASSWORD`: the ID and password for opening the app. The password needs 12 characters or more.
   - `COINSWITCH_API_KEY` and `COINSWITCH_SECRET_KEY`: from CoinSwitch PRO, Profile, API Trading. If you want to add them later, type `later` for now and connect in the app.
3. Press **Apply**. After a few minutes the service page shows your link, such as `https://trading-analyst.onrender.com`.

These values live only in Render's private settings, under **Environment**. Change them there. Never write them in a file on GitHub.

**Your own domain:** in Render open the service, then Settings, Custom Domains, and add a name such as `trade.yourdomain.com`. Render shows a DNS record. Add exactly that record where your domain is managed. In Hostinger that is Domains, your domain, DNS / Nameservers. Then add `APP_DOMAIN` with the same name in Render's Environment. Both links work after that.

# B. Your own server

You need about 20 minutes and a server you rent, **in India** if you can.

**Shortcut for a new server:** write your domain in the `DOMAIN` line of `server/prepare.sh` and give that file to your hosting company as the post-install script (Hostinger offers this when a VPS is set up). The server then prepares itself and waits. After that, one command from your own computer installs the app, and the same command updates it later:

```bash
scp trading-analyst.zip root@YOUR_IP:/root/
```

The zip needs the ID and password set beforehand (`data/login.txt`), because this way asks no questions. Without that, follow the steps below.

## 1. Rent a server

Any company works if it offers **Ubuntu 24.04**, **1 GB of memory or more** and **a location in India**. Two examples, with prices from comparison sites in December 2026. Check the current price before you pay.

| Company | Location | About | Payment |
|---|---|---|---|
| [Hostinger KVM 1](https://www.hostinger.com/in/vps-hosting) | Mumbai | [₹599 a month plus tax on a 24-month plan, renews at ₹999](https://zoutons.com/news/hostinger-vps-price-india-2026) | Rupees |
| [DigitalOcean Basic, 1 GB](https://www.digitalocean.com/pricing/droplets) | Bangalore | [$6 a month](https://findstack.com/resources/best-vps-hosting-india) | International card or PayPal |

When you create it, choose **Ubuntu 24.04** without any extra panel, the Indian location, and a strong root password. Afterwards the company shows the server's **IP address**, such as 203.0.113.10. Use yours wherever `YOUR_IP` appears below.

## 2. Copy the app to the server

On your own computer, open a terminal in the folder where the zip file is (often Downloads). The same command works on Windows, Mac and Linux. It asks whether you trust the server (type `yes`) and then for the root password. Nothing shows while you type a password.

```bash
scp trading-analyst.zip root@YOUR_IP:
```

## 3. Install it

Connect to the server:

```bash
ssh root@YOUR_IP
```

Then run this on the server:

```bash
apt-get update && apt-get install -y unzip && unzip -o trading-analyst.zip && cd trading-analyst && bash server/install.sh
```

It asks two things:

1. **The web address.** Press Enter for a free one made from your server's IP. If you own a domain name, first add an A record for it (in Hostinger: Domains, your domain, DNS / Nameservers) that points to your server's IP. Use a name such as `trade.yourdomain.com`, so your main site stays as it is. Then type that name.
2. **An ID and password for the app.** It skips this if they were set beforehand. Use 12 characters or more. Several words work well. Do not reuse your CoinSwitch password.

At the end it prints your address, such as `https://203-0-113-10.sslip.io`. Open it on any device and sign in.

## 4. Add your keys

**CoinSwitch:** open the CoinSwitch screen on your new site, paste both keys and press Connect. They travel over HTTPS and stay on your server.

**Other keys:** on the server, open the key file:

```bash
nano /opt/trading-analyst/.env
```

Paste each key after its `=` sign. Press Ctrl+O, Enter, then Ctrl+X. Refresh the app. If your home copy already has the keys, you can send that file instead, from your own computer:

```bash
scp .env root@YOUR_IP:/opt/trading-analyst/.env
```

Then stop the copy on your computer. Two copies would send every alert twice and share CoinSwitch's request limits.

## 5. Put it on your phone

Open your address on the phone and sign in. In Chrome choose **Add to Home screen**. In Safari use Share, then **Add to Home Screen**. For alerts while the app is closed, set up Telegram: browser alerts only appear while the app is open.

## Keep it safe

- **What protects it:** HTTPS, an ID and password that lock for 15 minutes after five wrong tries, a firewall, automatic Ubuntu security updates, and a separate user that cannot change the app's code. The app cannot place orders and never shows your keys.
- **What you must protect:** your server's root password. Whoever has it can read the key file, and the CoinSwitch key may be able to trade. Use a long, unique one, and switch on two-step login at your hosting company.
- **If you ever suspect a break-in,** generate a new key pair in CoinSwitch PRO first. That cancels the old one.
- **The free address** depends on sslip.io, an outside service that turns the name into your IP. A domain name of your own is better in the long run.
- **For you only.** The price licences are personal, so do not share the login.

## Later

| To | Do this on the server |
|---|---|
| Update | Copy the new zip as in step 2 and run the step 3 command again. Keys, records and password stay |
| Change the ID or password | In the app: Settings, Sign-in |
| Reset a forgotten ID or password | `cd /opt/trading-analyst/services/api && runuser -u analyst -- .venv/bin/python -m app.login` |
| See why something fails | `journalctl -u trading-analyst -n 50` for the app, `journalctl -u caddy -n 50` for HTTPS |
| Back up | Copy `/opt/trading-analyst/data/app.db` |
| Change the web address | Edit it in `/etc/trading-analyst.env`, then run `bash server/install.sh` again |
| Switch it off | `systemctl disable --now trading-analyst` |

If crypto prices do not load, Binance futures may refuse your server's address. The chart then offers Binance's public spot prices instead.
