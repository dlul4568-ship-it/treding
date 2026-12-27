# Data sources, costs and licences

Checked 27 December 2026. **Confirmed** means I read it in the provider's own repository or search results quoted the provider's own page. **Recheck** means it came from third-party articles or I could not open the page.

## Recommendation

| Market | Use | Label | Monthly cost | Why |
|---|---|---|---|---|
| Crypto perpetuals | **Binance USDⓈ-M**, with **OKX** as the second adapter. **Bybit** later, for complete liquidation data | LIVE | 0 | Public data, no key needed, and free history files |

**The licences only cover you.** Every one of these is for personal use. If other people can open the app, even free of charge, you need different contracts. See "Personal or public" below.

## Crypto

| | Binance USDⓈ-M | OKX | Bybit |
|---|---|---|---|
| Live candles | Yes, with a "closed" flag | Yes, with a "closed" flag | Yes, with a `confirm` flag |
| Funding history | Yes | Yes | Yes |
| Open interest history | Latest month by API, **years in the free files** | Yes, length not checked | Back to each symbol's launch |
| Liquidations | Only the **largest one per second** per symbol | Recent ones | **All of them**, every 500 ms |
| Bulk history files | Yes, free | Yes, personal use | Not checked |
| Personal use allowed | Yes, see the terms below | Yes, non-commercial | Own account or internal use |
| Restricted places include | US | **India**, and the US except OKX US | US |
| **Tested from this cloud container** | Live: **blocked** (451). History files: **work** | **Works** | **Blocked** (403) |

**Your country decides this.** From India, Binance is the natural choice: it is registered with India's FIU, while OKX lists India as restricted. From the US, Binance and Bybit are both closed to you. Run the source checker on your own computer to see what you get.

**Watch out for these:**

- **Binance moved its live streams.** Since 23 April 2026, candles, funding and liquidations come only from `wss://fstream.binance.com/market`. Old addresses connect but stay silent, so many online tutorials are now wrong. The app will treat a silent stream as stale.
- **Hosting location matters.** Binance decides by IP address, and people report blocks from some cloud servers even in permitted countries. Run `tools/probe_sources.py` on the actual server before paying for it. The app will not try to get round a block.
- **Binance's data terms changed on 21 December 2026.** Bulk files are free for non-commercial use and for trading your own money. Passing the data or strategy output to others is not allowed. Live API data falls under a separate document, "API Market Data Terms", which I could not open. **Please read it before Phase 2 goes live.**
- **AI providers.** The same Binance terms say an outside AI provider must not keep the data after processing it. Normal AI API accounts keep requests for a time. This needs settling before AI insights run on Binance data (options in the architecture document).

**What this means for Phase 2.** I can test Binance only against its real history files, because its live service refuses this container. Its live connection must be tested on your computer. I can test live data here with OKX, once its streaming address is also allowed.

## Personal or public

| | Personal (recommended first) | Open to other people |
|---|---|---|
| Crypto data | Free | Enterprise licence from Binance |
| US data | $0–99 a month | Written redistribution agreement |
| Indian regulation | Tool for your own use | **SEBI Research Analyst rules cover buy/sell/hold calls on individual shares, whatever the method.** Get legal advice before sharing signals |

This is why the app is designed with a login and one owner. It can become multi-user later, but the licences must come first.

## Monthly cost

| Item | On your computer | On a server |
|---|---|---|
| Server, 2 CPU and 4 GB in Mumbai | 0 | about $24 plus tax (recheck) |
| US data | $0 delayed, $99 live | same |
| Telegram alerts | 0 | 0 |
| AI insights | see below | same |
| **Total before AI** | **$0 to $99** | **about $24 to $123** |

**AI insights at 20 a day.** I assume 3,000 tokens in and 1,500 out for each. Phase 5 will measure the real figure.

| Model | Price per million tokens, in / out | Each | Per month |
|---|---|---|---|
| Claude Opus 5.6 | $4 / $20 | $0.042 | about $25 |
| Claude Sonnet 5.6 | $2 / $10 | $0.021 | about $13 |
| Claude Haiku 5.5 | $0.10 / $0.50 | $0.001 | under $1 |

Insights are made only when you ask and are reused until the next candle closes, so cost follows use.

## Known data limits

- **Trading costs still to confirm:** the official Binance fee table, NSE exchange charges and US regulatory fees. They are marked `recheck` in `config/costs.default.json`.
- **2027 holidays** for NSE and BSE come from a calendar library and match several published lists. The exact time of the Diwali (Muhurat) session on 29 October 2027 has not been announced.

## Sources

**Crypto:** [Binance stream change notice](https://developers.binance.com/docs/derivatives/usds-margined-futures/websocket-market-streams/Important-WebSocket-Change-Notice) · [liquidation stream](https://developers.binance.com/docs/derivatives/usds-margined-futures/websocket-market-streams/Liquidation-Order-Streams) · [open interest](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Open-Interest-Statistics) · [data terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md) and [FAQ](https://github.com/binance/binance-public-data/blob/master/FAQ.md) · [official connector](https://github.com/binance/binance-connector-js) · [Bybit documentation](https://github.com/bybit-exchange/docs) · [Bybit restricted countries](https://www.bybit.com/en/help-center/article/Service-Restricted-Countries) · [Binance India registration](https://www.binance.com/en/blog/regulation/3022489348045738409) · [OKX API agreement](https://www.okx.com/en-us/help/okx-api-agreement) · [OKX restricted places](https://www.okx.com/en-us/help/risk-compliance-disclosure) · [451 report](https://station.railway.com/questions/binance-api-returns-http-451-from-singap-7079b988)

