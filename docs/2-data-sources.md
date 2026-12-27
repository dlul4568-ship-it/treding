# Data sources, costs and licences

Checked 27 December 2026. **Confirmed** means I read it in the provider's own repository or search results quoted the provider's own page. **Recheck** means it came from third-party articles or I could not open the page.

## Recommendation

| Market | Use | Label | Monthly cost | Why |
|---|---|---|---|---|
| Crypto perpetuals | **Binance USDⓈ-M**, with **OKX** as the second adapter. **Bybit** later, for complete liquidation data | LIVE | 0 | Public data, no key needed, and free history files |
| India | **Upstox** with its read-only Analytics Token | LIVE | 0 | Free, covers NSE, BSE and the indices, and the token **cannot place orders** |
| US, to start | **Alpaca** free plan, using all-exchange data that is 15 minutes old | DELAYED | 0 | Correct volume, long history. Signals on 1h and above only |
| US, upgrade | Alpaca Algo Trader Plus | LIVE | $99 | All US exchanges in real time |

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

## CoinSwitch, for your own portfolio

Used only to read your holdings and profit or loss, not as a price source for signals.

| Item | Detail |
|---|---|
| Cost | [No charge for the API at present](https://api-trading.coinswitch.co/resources/terms) |
| Where | The API licence is personal and [for use in India](https://api-trading.coinswitch.co/resources/terms) |
| Read-only key | [Not mentioned](https://api-trading.coinswitch.co/get-started/generate-api-keys) |
| Orders | [Coin orders](https://api-trading.coinswitch.co/spot/reference/list-orders), latest 500 finished ones, and [open futures orders](https://api-trading.coinswitch.co/futures/reference/open-orders) |
| Coins | [Portfolio](https://api-trading.coinswitch.co/spot/reference/portfolio): balance, buy average, invested and current value in rupees |
| Futures | [Positions](https://api-trading.coinswitch.co/futures/reference/get-positions), [wallet](https://api-trading.coinswitch.co/futures/reference/get-wallet-balance) and [own trades](https://api-trading.coinswitch.co/futures/reference/get-user-trades), 20 requests a minute each |

**To check:** the terms say the licence is "solely for the purpose of entering into trades", and they restrict storing data. A private viewer of your own account looks low-risk to me, but ask api@coinswitch.co if you want certainty.

## India

| | Upstox | Zerodha Kite Connect | Dhan | Fyers, Angel One |
|---|---|---|---|---|
| Data cost | Free | ₹500 a month | ₹499 a month plus tax | Free (recheck) |
| Login | **Read-only token lasting one year** | New token every day | Recheck | Recheck |
| 1-minute history | From January 2022 | Available, start date to recheck | Recheck | 1–2 years (recheck) |
| Daily history | From January 2000 | Available | Recheck | Recheck |
| Live stream | 2 connections, up to 2,000 symbols in full mode | Yes | Yes | Yes |
| Show data to others | **Not allowed** | **Not allowed** | Recheck | Recheck |

- Upstox states that private use, including storage, backtesting and paper trading, needs **no separate exchange licence**.
- You need an Upstox account. One user reported the live stream refusing this token type, so Phase 6 will test it first. Kite Connect is the fallback.
- **Trading hours changed on 7 December 2026.** Shares trade until 15:30, followed by a closing auction to 15:40. Most futures and options run to 15:45. Public calendar libraries do not know this yet, so the app keeps its own dated table in `config/markets.json`.
- NIFTY and BANKNIFTY have no volume of their own. The rules handle that openly instead of inventing one.

## United States

| | Alpaca Basic | Alpaca Algo Trader Plus | Massive (formerly Polygon) |
|---|---|---|---|
| Cost | Free | $99 a month | $29 or $79 delayed, $199 real time (recheck) |
| Live data | IEX exchange only, about 2.5% of US volume | All exchanges | All exchanges at $199 |
| 15-minute-old data | All exchanges | All exchanges | From $29 |
| History | Since 2016 | Since 2016 | Varies by plan |
| Limits | 200 calls a minute, 30 live symbols | 10,000 calls a minute | Varies by plan |

- **Why delayed data beats free live data here.** IEX sees about 2.5% of trading. Volume rules built on it would mislead, and mixing it with full-market history would break them.
- **If you live outside the US:** an Alpaca paper-only account is limited to IEX data. Check whether you can open a live account from your country. If not, use Massive's $29 delayed plan.
- **US exchanges began near-24-hour trading on 6 December 2026.** The app uses only the regular session, 9:30 to 16:00 New York time, because overnight volume is thin.

## Personal or public

| | Personal (recommended first) | Open to other people |
|---|---|---|
| Crypto data | Free | Enterprise licence from Binance |
| India data | Free through Upstox | Exchange licence or authorised vendor. One article quotes ₹1.2 lakh a year for 15-minute-delayed F&O data and ₹29.2 lakh for real time (recheck) |
| US data | $0–99 a month | Written redistribution agreement |
| Indian regulation | Tool for your own use | **SEBI Research Analyst rules cover buy/sell/hold calls on individual shares, whatever the method.** Get legal advice before sharing signals |

This is why the app is designed with a login and one owner. It can become multi-user later, but the licences must come first.

## Monthly cost

| Item | On your computer | On a server |
|---|---|---|
| Server, 2 CPU and 4 GB in Mumbai | 0 | about $24 plus tax (recheck) |
| Crypto and India data | 0 | 0 |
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

- **Survivorship bias.** I found no free source of past NIFTY or S&P 500 membership. Stock scans over old data will carry a warning. Crypto results on BTC, ETH and SOL have the same problem in milder form, because these are the coins that survived.
- **Trading costs still to confirm:** the official Binance fee table, NSE exchange charges and US regulatory fees. They are marked `recheck` in `config/costs.default.json`.
- **2027 holidays** for NSE and BSE come from a calendar library and match several published lists. The exact time of the Diwali (Muhurat) session on 29 October 2027 has not been announced.

## Sources

**Crypto:** [Binance stream change notice](https://developers.binance.com/docs/derivatives/usds-margined-futures/websocket-market-streams/Important-WebSocket-Change-Notice) · [liquidation stream](https://developers.binance.com/docs/derivatives/usds-margined-futures/websocket-market-streams/Liquidation-Order-Streams) · [open interest](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Open-Interest-Statistics) · [data terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md) and [FAQ](https://github.com/binance/binance-public-data/blob/master/FAQ.md) · [official connector](https://github.com/binance/binance-connector-js) · [Bybit documentation](https://github.com/bybit-exchange/docs) · [Bybit restricted countries](https://www.bybit.com/en/help-center/article/Service-Restricted-Countries) · [Binance India registration](https://www.binance.com/en/blog/regulation/3022489348045738409) · [OKX API agreement](https://www.okx.com/en-us/help/okx-api-agreement) · [OKX restricted places](https://www.okx.com/en-us/help/risk-compliance-disclosure) · [451 report](https://station.railway.com/questions/binance-api-returns-http-451-from-singap-7079b988)

**India:** [Upstox usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/) · [Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/) · [historical candles](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/) · [live feed](https://upstox.com/developer/api-documentation/v3/get-market-data-feed/) · [live feed 403 report](https://community.upstox.com/t/market-data-feed-v3-websocket-returns-403-on-handshake-for-analytics-token-ucc-2fc7a4/18869) · [Kite charges](https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/what-are-the-charges-for-kite-apis) · [Kite FAQ](https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/kite-connect-api-faqs) · [broker API comparison](https://cernoquant.com/blog/broker-api-charges-comparison) · [NSE data policy](https://www.nseindia.com/static/market-data/nse-data-policy) · [NSE licence prices, third party](https://onetradejournal.com/platforms/why-market-data-is-delayed) · [new NSE hours](https://www.kotakneo.com/news/regulations/nse-new-closing-auction-and-f-and-o-trading-rules-from-7-december/) · [NSE levies](https://www.nseindia.com/static/invest/first-time-investor-sebi-turnover-fees-stt-other-levies) · [2027 holidays](https://zerodha.com/marketintel/holiday-calendar/) · [SEBI Research Analyst FAQ](https://www.sebi.gov.in/sebi_data/faqfiles/jul-2025/1753269723942.pdf)

**US and hosting:** [Alpaca data plans](https://docs.alpaca.markets/us/docs/about-market-data-api) · [Alpaca paper accounts](https://docs.alpaca.markets/us/docs/paper-trading) · [IEX share of volume](https://alpaca.markets/support/data-provider-alpaca) · [Alpaca data agreement](https://files.alpaca.markets/disclosures/library/Alpaca+-+Market+Data+-+Master+Services+Agreement.pdf) · [Massive prices](https://aifinhub.io/articles/market-data-apis-compared-2026/) · [extended US hours](https://abcnews.com/Business/new-stock-market-trading-hours/story?id=138719562) · [Lightsail prices](https://ownkube.io/compare/aws-lightsail-pricing-explained)
