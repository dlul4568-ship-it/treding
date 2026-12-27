# The Brandt-inspired strategy

A module inside the app: the **Brandt** tab. It is inspired by classical chart trading. **It is not Peter Brandt's own strategy, he is not connected with this app, and none of the numbers below are his.**

## How it is built

| Part | Where | What it does |
|---|---|---|
| Patterns | `services/api/app/patterns.py` | The same finder as the chart, now with pennants |
| Strategy | `services/api/app/brandt.py` | Breaks, plan, score, position size, backtest. One function, `walk()`, feeds the live answer, the journal and the backtest |
| Live part | `services/api/app/service.py` | Prices, answers for each coin, journal, alerts |
| Screen | `services/api/app/static/brandt.js` | The tab. It reuses the chart library, drawings and design of the app |
| Measurement | `tools/brandt_history.py` | Six coins, five timeframes, written to `config/brandt.json` |

Nothing was replaced. Prices come from the source chosen in Settings: Binance futures, Binance spot, Bybit futures or OKX. The page asks for new prices about every second or two; it does not use WebSockets. If Binance or Bybit does not answer the server, the open page fetches the public prices itself.

## Classical, and added

| Classical chart trading | Added by this app |
|---|---|
| Complete patterns only | The exact numbers of every rule |
| A close past the boundary, never a wick alone | The score from 0 to 100 |
| The measured move as target | Higher timeframes, volume, RSI, MACD and all filters |
| One stop, fixed before the entry | Partial exits, and the stop moving to the entry |
| Little risk on each trade, and patience | The daily limit and the pause after losses |

## When it says BUY or SELL

On closed candles only (5m, 15m, 1h, 4h, 1D):

1. One of 12 patterns is complete: head and shoulders, inverse head and shoulders, double top, double bottom, ascending, descending and symmetrical triangle, bull and bear flag, bullish and bearish pennant, rectangle.
2. A candle closes at least 0.25 ATR past the boundary.
3. **Stop:** back in the middle of the pattern, or past its last turn if that is nearer, plus 0.25 ATR. At least 1 ATR away, at most 4.
4. **Target 1:** the measured move (the height of the pattern, or for flags and pennants the move before it). **Target 3:** 1.618 times that. **Target 2:** the next strong zone between them, otherwise the middle.
5. It is refused when every higher timeframe points the other way, when price is more than 1.5 ATR past the boundary, when target 1 pays less than 1.5 times the risk, when costs take more than 20% of the risk, when candles are extremely large, or when the score is under 65.
6. The answer stays BUY or SELL for up to 3 candles, while price has not run away, returned into the pattern or reached a level of the plan.

**Score:** higher timeframes 20, pattern quality 20, breakout 20, volume 10, support and resistance 10, reward to risk 10, momentum 10. From 80 it is called high quality, from 65 moderate. It counts agreement. It is not a chance of making money.

**Filters** (RSI, MACD, EMA 20/50, EMA 200, VWAP, volume, Bollinger Bands, volume profile, ATR) are off at first. They can only refuse a setup.

**A trade is followed like this:** entry at the open of the next candle, half leaves at target 1 and the stop moves to the entry, a quarter leaves at target 2, a quarter at target 3, and everything after 100 candles. If one candle reaches stop and target, the stop counts.

## Size and risk

Size = account × risk ÷ (distance to the stop + costs). Risk is 0.5% unless changed. **Leverage never changes the size,** only the margin and the estimated liquidation price (0.5% maintenance margin assumed). The tab warns when liquidation would come before the stop. It pauses after a daily loss of 2% or 3 losses in a row.

## What it earned in the past

BTC, ETH, SOL, BNB, XRP and DOGE on Binance spot up to 27 December 2026, 0.07% cost for each side, no funding:

| Timeframe | Trades | Average | Won | By chance | Verdict |
|---|---|---|---|---|---|
| 5m | 68 | −0.30R | 34% | −0.02R | Lost |
| 15m | 128 | −0.18R | 30% | −0.07R | Lost |
| 1h | 221 | −0.11R | 32% | −0.03R | Lost |
| 4h | 126 | +0.11R | 40% | +0.02R | Not proven, luck is possible |
| 1D | 19 | +0.82R | 53% | +0.34R | Too few trades |

**It did not pass on any timeframe.** The rules were not changed to make this table look better. Tests check that later candles never change an earlier break, and that random prices give about zero.

## Limits

- **Liquidation data is not shown,** because no free source offers it here.
- The journal and alerts work only while the app is awake. On free hosting that means while a page is open.
- Bybit was built from its documentation and tested with sample answers, not live.
- There is no code that can place an order.
