# Trading Analyst

Chart analysis, signals, backtests and simple lessons in one app, on your own computer or your own server.

**It never places orders and does not promise profit.** On past BTC, ETH and SOL prices the default signal rules showed **no edge after costs** (details below). Use it to learn and analyse, not as a reason to trade real money.

## Install and start

1. **Install Python** 3.11 or newer from [python.org](https://www.python.org/downloads/). On Windows, if the installer offers "Add python.exe to PATH", tick it.
2. **Unzip the project**, then open a terminal in the `trading-analyst` folder (the one with `start.py` in it). Windows 11: open the folder, right-click an empty area and choose Open in Terminal. Mac: right-click the folder and choose New Terminal at Folder.
3. **Start it.** The first start also installs what it needs, which takes a minute or two.

Windows (if `py` is not found, use `python start.py`):

```powershell
py start.py
```

Mac or Linux:

```bash
python3 start.py
```

Your browser opens http://127.0.0.1:8000. Crypto charts work straight away. To stop, press Ctrl+C in the terminal.

**Keep it running** if you want signals and alerts. It cannot watch the market while it is stopped or while the computer sleeps, and it never adds missed signals later.

**Want it on your phone and anywhere else?** Follow [docs/4-hosting.md](docs/4-hosting.md) to put it online, free on Render or on your own server, behind an ID and password.

## Add your accounts (all optional)

Crypto needs no key. Keys for other services go in the file named `.env`. The first start makes it. Open it from a second terminal in the same folder. Windows:

```powershell
notepad .env
```

Mac:

```bash
open -e .env
```

Paste each key after its `=` sign, save, and refresh the page. No restart is needed. Never paste keys into a chat or any other website.

| For | What to do | Names in `.env` |
|---|---|---|
| **Indian markets** | Create the free read-only [Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/) in Upstox (needs an Upstox account) | `UPSTOX_TOKEN` |
| **US markets**, 15 minutes old | Create a free key pair in [Alpaca](https://alpaca.markets) | `ALPACA_KEY`, `ALPACA_SECRET` |
| **Telegram alerts** | In Telegram, message @BotFather, send `/newbot` and copy the token. Send your new bot any message, then get your chat ID, for example from @userinfobot. Then switch alerts on in Settings | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` |
| **AI wording** | Optional and paid. The app explains charts without it | `ANTHROPIC_API_KEY` |

**Updating from an older version:** stop the app, then unzip the new version over the old folder and choose to replace the files. Your keys (`.env`) and records (`data`) are not in the zip, so they stay. If your computer makes a second folder instead, copy `.env` and `data` from the old one.

**Coming from version 1.5 or older:** the CoinSwitch connection and paper trading are gone. If you connected CoinSwitch, delete the file `data/keys.env` and the two `COINSWITCH` lines in `.env`, and delete the key pair in CoinSwitch PRO if nothing else uses it.

## Use it

| Screen | What it does |
|---|---|
| **Home** | Your first watched market, running signals and every other watched market |
| **Chart** | Live price every second, a countdown to the close of the current candle, automatic zones, and the name of the chart pattern price is making, such as a double top or a triangle. It opens on 15m with candles. The list beside LIVE switches to bars or hollow candles. **Layers** switches each drawing or indicator on and off, **Draw** has five tools, **Alert** sets a price alert. The panel shows the signal, a plain-English explanation and the risk calculator |
| **Scanner** | All watched symbols and timeframes, with filters. The signal log is here too |
| **Backtest** | Tests the rules on years of history and says plainly whether they had an edge |
| **Learn** | What gap, part filled, sweep, BOS, CHoCH, order block and every other word means, with drawings |
| **Settings** | Connections, watchlist, costs, alerts, colours and every rule |

**Each phone or computer remembers its own chart:** coin, timeframe, candle style, layers, zoom, side tab, theme and the numbers in the Risk tab. Other settings and drawings are shared between your devices, and each device keeps a copy that it puts back if the server has forgotten them.

**Try this first:** open Chart, choose BTCUSDT and 1h, read the Signal tab, then Explain. Look up any word you do not know in **Learn**.

**Install it as an app:** in Chrome or Edge, use the install icon in the address bar. `start.py` must still be running.

**Crypto prices come from Binance futures.** If Binance does not answer your server's address, your open page reads the public prices itself and hands them to the server. If futures do not answer there either, the app uses Binance's public spot prices and says so.

### What the result means

- **BUY or SELL** appears only when a setup happens on a closed candle and every check passes.
- **Leans BUY or SELL** is the side with the higher score when there is no signal. Under it you see how often the same lean was right on past prices: about half the time, like a coin toss.
- **NO TRADE** is the usual answer of the strict rules. The panel lists the reasons. Looser rules gave more signals and lost money on past prices (`docs/3-signal-rules.md`, section 15).
- **The score counts agreeing conditions. It is not a chance of winning.**
- **LIVE** means refreshed every second for crypto and every 3 seconds for India, **DELAYED** shows how old, **STALE** means do not trust it, **CLOSED** means the market is shut and **DEMO** means made-up prices.

## What the backtests showed

Default rules, Binance spot prices up to 27 December 2026, 0.07% cost per side, no funding costs. 1h covers three years and 4h covers six.

| Symbol | Timeframe | Trades, all history | Average result | Trades in the locked test | Edge shown |
|---|---|---|---|---|---|
| BTCUSDT | 1h | 19 | −0.24R | 1 | No |
| ETHUSDT | 1h | 27 | +0.07R | 2 | No |
| SOLUSDT | 1h | 38 | −0.29R | 6 | No |
| BTCUSDT | 4h | 10 | −0.34R | 2 | No |
| ETHUSDT | 4h | 7 | +1.25R | 2 | No |
| SOLUSDT | 4h | 9 | −0.16R | 4 | No |

1R is the money risked on one trade. The rules are strict and rarely signal, so there are far too few trades to prove anything. The one good row rests on seven trades.

## Limits

- **Not tested with real accounts:** Upstox, Alpaca, Telegram and Claude were built from their documentation. Binance futures refuses the place where this was built, so its connection was tested against its documented format only. Live prices were tested with OKX and Binance spot.
- **On your computer it is reachable only from that computer.** For your phone, use the server version in `docs/4-hosting.md`.
- **Liquidations are not shown,** because these sources do not offer them in the way this app reads data.
- **Costs are estimates.** Check your broker's charges and change them in Settings.
- **Holidays** are filled in for the end of 2026 and all of 2027.
- **For your own use.** The data licences are personal, and in India, sharing buy or sell calls on shares can need SEBI registration.

## Files

| Read | For |
|---|---|
| `docs/1-architecture.md` | How it is built and why |
| `docs/2-data-sources.md` | Data, costs and licences |
| The **Learn** screen | Every word and drawing in simple English, with pictures |
| `docs/3-signal-rules.md` | Exact rules for zones, signals, backtests and risk |
| `docs/4-hosting.md` | Putting it on a server |
| `data/app.db` | Your signals, drawings and settings. Made on first start. Back this up |

Run the tests (after the first start), Mac or Linux:

```bash
cd services/api && .venv/bin/python -m pip install -r requirements-dev.txt && .venv/bin/python -m pytest
```

```bash
python3 tools/check_spec.py -v
```
