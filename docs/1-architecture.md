# Architecture

## The short version

One Python program serves the website, reads the markets, runs the rules and keeps one small database file. All analysis happens in one rule engine, so the chart, the live signals and the backtest can never disagree. No part of the system has code that can place an order.

```
 Binance   OKX   Upstox  Alpaca  CoinSwitch     Claude API    Telegram
    |       |      |       |         |          (optional)    (optional)
    v       v      v       v         v               ^            ^
 +-----------------------------------------------------------------+
 |  Python service (FastAPI), on this computer only                |
 |  sources -> feed -> engine -> signals, alerts, paper trades     |
 |                       ^                                         |
 |                   backtest (same engine)      data/app.db       |
 +-----------------------------------------------------------------+
                              |
                              v
             Web app (installable), Lightweight Charts
```

## What changed from your stack, and why

You asked for one zip that is quick to install. Your brief also said to suggest a simpler option where one works better.

| You asked for | Built | Reason |
|---|---|---|
| Next.js, TypeScript, Tailwind | Plain web modules served by Python | No Node.js and no build step. One command starts everything |
| Lightweight Charts | **Kept**, version 5.4, stored in the project | TradingView's credit stays visible on the chart |
| FastAPI | **Kept** | Same language as the analysis |
| PostgreSQL | SQLite, one file | One user on one computer. Nothing to install |
| Redis | Left out | It shares messages between several servers. There is one |
| WebSockets | The page asks for new prices every second for crypto (3 seconds for India) | Simpler and recovers by itself. Fine for closed-candle rules, not for split-second trading |

For your phone, put the same app on a server ([4-hosting.md](4-hosting.md)). It stays a one-person app. Several users would need accounts, PostgreSQL and different data licences.

## The common data interface

Each market is one adapter. Adding or replacing a source changes one file.

```python
class MarketAdapter(Protocol):
    name: str                      # "binance"
    capabilities: Capabilities     # volume? funding? open interest? liquidations?

    async def instruments(self) -> list[Instrument]: ...
    async def candles(self, symbol: str, timeframe: Timeframe,
                      start: datetime, end: datetime) -> list[Candle]: ...
    def stream(self, symbols: list[str]) -> AsyncIterator[MarketEvent]: ...
    async def funding(self, symbol: str, start: datetime, end: datetime) -> list[Funding]: ...
    async def open_interest(self, symbol: str, start: datetime, end: datetime) -> list[OpenInterest]: ...
    def calendar(self) -> TradingCalendar: ...
    def delay(self) -> timedelta: ...
```

There is deliberately no order method. A test will fail the build if order-placing endpoints appear anywhere in the code.

## Portfolio connection

A portfolio is your account, not market data, so it is separate from the market adapters. CoinSwitch is the first one (`services/api/app/coinswitch.py`). The app keeps answers in memory for 20 seconds and does not save them.

## LIVE, DELAYED and DEMO

The label is worked out from facts and travels with every candle, signal and insight. The screen never guesses it.

| Label | Condition |
|---|---|
| **LIVE** | Real source, delay under 5 seconds, last message recent |
| **DELAYED** | Real source with a known delay. The delay is shown, such as "15 min" |
| **DEMO** | Generated or sample data. Permanent striped banner, stored in separate tables, never in statistics or the live signal log |

Two states can be added: **STALE** (messages stopped) and **CLOSED** (outside market hours). If a real source fails, the app shows an error. It never switches quietly to demo data.

## Candles

- Every timeframe comes from the source itself. For US shares, 1h and 4h candles are joined from 30-minute ones, starting at the market open.
- History starts at a fixed point that moves only every 500 candles, so zones do not shift with each new candle.
- Crypto candles align to UTC. Stock candles start at the market open.
- Times are shown in your own time zone for crypto and in the exchange's time zone for shares.

## Tables in data/app.db

| Table | Holds | Rule |
|---|---|---|
| `signals`, `signal_events` | Every live signal, its reasons and its result | **Insert only.** The database blocks edits and deletes, and each signal carries a fingerprint of the one before |
| `runs`, `run_trades` | Backtests and every trade | Insert only |
| `paper`, `alerts`, `drawings`, `settings`, `notices`, `gaps` | Your own data, and the times the app was off | Editable |

Market candles stay in memory and are not saved.

## AI insights

1. The rule engine produces a small set of facts: trend, levels, signal, score, data time and label.
2. The model gets only those facts and must answer in a fixed format: trend, key levels, bullish case, bearish case, risks.
3. **Every number in the answer is checked against the facts.** One unknown number and the answer is thrown away and replaced with plain text written by the rule engine.
4. The model has no tools, no web access and no way to create a signal. Data time is always shown.

**Binance and AI.** Binance's terms do not let an AI provider keep the data after processing. AI wording therefore stays off for Binance prices, and the rule-written text is used. Claude Opus 5.6 itself needs 30-day retention.

## Security

- Keys live in environment variables or private files beside the app (`.env`, and `data/keys.env` for keys typed into the Connect form). They are never sent back to the browser, and tests check the answers for them.
- Upstox's Analytics Token and public crypto data cannot trade.
- CoinSwitch's documentation mentions no read-only key, so its key is treated as able to trade. The app limits itself: its CoinSwitch client can only read from a short list of addresses, and none of them places, changes or cancels an order. All are GET requests except one: CoinSwitch answers the list of open futures orders only to a POST. That request may carry only the exchange, a page size and a time range. Tests enforce all of this. The portfolio service listens on `127.0.0.1` only.
- The service listens on `127.0.0.1` only, refuses other host names, and refuses any change that does not come from its own page. On your own computer there is no login, because nothing else can reach it.
- On a server, `server/install.sh` puts Caddy in front for HTTPS and sets `APP_DOMAIN`. The app then refuses to start without a password and answers nothing but the sign-in page without a session. The ID and password come from outside the code: a private file on your own server, where the password is only a scrypt hash, or the private settings of a platform such as Render. Sessions are stored only as fingerprints, and five wrong tries block an address for 15 minutes (20 in total on a platform). The service runs as its own user, can write only to `data/`, and cannot change its own code.

## Running it

`python3 start.py` (Windows: `py start.py`). Live signals need the app to stay on. If the computer sleeps, the gap is logged and shown, never filled in afterwards.

## Design direction

Chart first, with one side panel for the signal and its explanation. Direction is always shown by **word, arrow and colour together**, never by colour alone. Default candles are blue and orange, which most colour-blind people can tell apart, with green and red as an option. Details open on click.
