# Trading Analyst

Chart analysis, signals, backtests, paper trading and your CoinSwitch portfolio in one app, on your own computer or your own server.

**It never places orders and does not promise profit.** On past BTC, ETH and SOL prices the default signal rules showed **no edge after costs** (details below). Use it to learn, analyse and practise, not as a reason to trade real money.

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

**CoinSwitch:** open the CoinSwitch screen in the app, paste both keys and press Connect. They are kept in `data/keys.env` on this computer.

The other keys go in the file named `.env`. The first start makes it. Open it from a second terminal in the same folder. Windows:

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
| **CoinSwitch portfolio** | CoinSwitch PRO, Profile, API Trading, generate a key pair. Both are shown once, and a new pair cancels the old one | Use the form in the app |
| **Indian markets** | Create the free read-only [Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/) in Upstox (needs an Upstox account) | `UPSTOX_TOKEN` |
| **US markets**, 15 minutes old | Create a free key pair in [Alpaca](https://alpaca.markets) | `ALPACA_KEY`, `ALPACA_SECRET` |
| **Telegram alerts** | In Telegram, message @BotFather, send `/newbot` and copy the token. Send your new bot any message, then get your chat ID, for example from @userinfobot. Then switch alerts on in Settings | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` |
| **AI wording** | Optional and paid. The app explains charts without it | `ANTHROPIC_API_KEY` |

CoinSwitch's documentation mentions no read-only keys, so treat that key as able to trade. This app can only read with it.

**Updating from an older version:** stop the app, then unzip the new version over the old folder and choose to replace the files. Your keys (`.env`) and records (`data`) are not in the zip, so they stay. If your computer makes a second folder instead, copy `.env` and `data` from the old one.

## Use it

| Screen | What it does |
|---|---|
| **Home** | Your CoinSwitch result, running signals and every watched market |
| **Chart** | Live price every second, with automatic zones. The list beside LIVE switches between bars, candles and hollow candles. **Layers** switches each drawing or indicator on and off, **Draw** has five tools, **Alert** sets a price alert. The panel shows the signal, a plain-English explanation and the risk calculator |
| **Scanner** | All watched symbols and timeframes, with filters. The signal log is here too |
| **Backtest** | Tests the rules on years of history and says plainly whether they had an edge |
| **Paper** | Practice trades and your journal |
| **CoinSwitch** | Your overall profit or loss, open orders, futures and coins. Open a coin to see what the chart analysis says about it |
| **Settings** | Connections, watchlist, costs, alerts, colours and every rule |

**Try this first:** open Chart, choose BTCUSDT and 1h, read the Signal tab, then Explain. Open Risk and choose "Enter now at this price" to make a practice trade.

**Install it as an app:** in Chrome or Edge, use the install icon in the address bar. `start.py` must still be running.

**If CoinSwitch coins, orders or positions are missing:** on the CoinSwitch screen press **Check connection**. It shows what CoinSwitch answers to each request, in CoinSwitch's own words. The report under it holds only field names and counts, so it is safe to send to someone who helps you.

**If crypto prices do not load:** Binance futures may be blocked where you are. The page then offers Binance's public spot prices instead.

### What the result means

- **BUY or SELL** appears only when a setup happens on a closed candle and every check passes.
- **NO TRADE** is the usual answer. The panel lists the reasons.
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

## Portfolio numbers

| Shown | How it is worked out |
|---|---|
| Coins, profit or loss | CoinSwitch's current value minus what you invested, buying fees included. Before selling fees, TDS and income tax |
| Not available | CoinSwitch has no reliable buy price or no price for that coin. It is left out of the profit total, never counted as zero |
| Futures, open positions | (mark price - entry price) x size, reversed for shorts, in USDT. You are told if CoinSwitch reports something different |
| Closed futures | Money received minus money paid in your own trades of the last 90 days, after trading fees. If a trade began earlier, CoinSwitch's own result is used and the symbol is named as approximate. No funding payments |
| Coins you sold | Money received minus what those coins cost, before fees. Counted only when your order list matches what you hold now, otherwise the coin is named and left out |
| Overall profit or loss | The four parts above in rupees. Futures are changed at CoinSwitch's current USDT price. If a part cannot be read, the page says the total is incomplete |
| Open orders | Coin limit orders, and futures orders placed in the last 28 days |

The overall figure is an estimate, not a tax statement. It leaves out selling fees, TDS, income tax, funding payments and older futures trades, and CoinSwitch's list of finished orders stops at the latest 500.

## Limits

- **Not tested with real accounts:** CoinSwitch, Upstox, Alpaca, Telegram and Claude were built from their documentation. Binance futures refuses the place where this was built, so its connection was tested against its documented format only. Live prices were tested with OKX and Binance spot.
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
| `docs/3-signal-rules.md` | Exact rules for zones, signals, backtests and risk |
| `docs/4-hosting.md` | Putting it on a server |
| `data/app.db` | Your signals, paper trades and settings. Made on first start. Back this up |

Run the tests (after the first start), Mac or Linux:

```bash
cd services/api && .venv/bin/python -m pip install -r requirements-dev.txt && .venv/bin/python -m pytest
```

```bash
python3 tools/check_spec.py -v
```
