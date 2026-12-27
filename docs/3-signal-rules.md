# Signal rules, version 1.0.0

Every rule here is exact enough to turn into a unit test. Numbers in code style, such as `swing.right` = 3, are settings: they live in `config/rules.default.json` and will be editable in the app.

**These defaults are reasoned starting points. Nothing here has been shown to make money.** The first backtests found no edge (section 13).

## 1. Ground rules

- **Closed candles only.** The candle still forming is drawn but never analysed.
- **Two timestamps on everything.** `formed_at` is where a pattern sits on the chart. `confirmed_at` is the first candle close at which it could be known. Live analysis and backtests may only use a pattern from `confirmed_at` onwards.
- **Distances are in ATR**, the average candle size over `atr.length` = 14 candles (Wilder's method). A rule then behaves the same on BTC and on a small coin.
- **Notation.** O, H, L, C, V are open, high, low, close and volume. `i` is the candle that just closed.
- **Only long rules are written out.** Short rules are the exact mirror.
- **What cannot be backtested cannot affect the score.** Liquidations have no usable history, so they are display only.

## 2. Chart concepts

### Swing highs and lows
*A peak with lower candles on both sides.*

Candle `s` is a swing high if H[s] is **greater than** the highs of the previous `swing.left` = 3 candles and **greater than or equal to** the highs of the next `swing.right` = 3 candles. It is confirmed at the close of candle s + 3, so every swing is known three candles late. The uneven comparison means that two equal neighbouring highs give one swing, not two.

### Trend
*Three yes/no votes.*

| Vote | +1 | −1 | 0 |
|---|---|---|---|
| Averages | EMA `trend.ema_fast` = 20 above EMA `trend.ema_slow` = 50 | below | equal |
| Slope | slow EMA rose by more than `trend.slope_min_atr` = 0.1 ATR over `trend.slope_lookback` = 10 candles | fell by more than that | in between |
| Structure | structure state is up | down | none yet |

Total of +2 or more is **up**, −2 or less is **down**, anything else is **sideways**.

Each timeframe is read with two higher ones (1m: 5m and 15m; 5m: 15m and 1h; 15m: 1h and 4h; 1h: 4h and 1D; 4h: 1D and 1W; 1D: 1W only). Only higher-timeframe candles that have already closed are used.

### Break of structure (BOS) and change of character (CHoCH)
*Price closes past the last peak or dip.*

Track the most recent confirmed, unbroken swing high and swing low. When C[i] is above the swing high by more than `structure.break_buffer_atr` = 0 ATR, it is broken:

- State was up or none: **bullish BOS**. The trend continues.
- State was down: **bullish CHoCH**. A possible turn.

The state then becomes up. A wick alone does not count, and each swing can be broken only once.

### Support and resistance zones
*Areas where price has turned more than once.*

Swings are processed in the order they are confirmed, so an old zone never changes because of later data that was not known then.

1. A new swing (high or low) joins the nearest zone if its price is within `sr.join_atr` = 0.25 ATR of the zone's edges and the zone stays no taller than `sr.max_width_atr` = 1 ATR. The zone stretches to include it. This is a **touch**.
2. Otherwise it starts a new zone: price ± `sr.seed_half_atr` = 0.1 ATR.
3. A zone is shown once it has `sr.min_touches` = 2 touches.
4. It is support when price is above it and resistance when price is below it.
5. A close beyond the far edge by `sr.break_atr` = 0.25 ATR **breaks** it. Its strength is halved. After a third break, or `sr.max_age` = 300 candles without a touch, it is retired.

**Strength, 0 to 100:**

| Part | Points | Formula |
|---|---|---|
| Touches | 40 | min(touches, 5) ÷ 5 |
| Volume | 30 | average relative volume at the touches, scaled so 0.5× = 0 and 2× = 1 |
| Recency | 30 | halves every `sr.half_life` = 100 candles since the last touch |

Signals ignore zones weaker than `sr.min_strength` = 40.

### Order blocks
*The last opposite candle before a strong move that broke structure.*

When a bullish BOS or CHoCH happens at candle `b`, scan back from b − 1 for up to `ob.lookback` = 20 candles. The block is the first candle `k` where all of these hold:

1. It closed down: C[k] < O[k].
2. The move away was strong: C[b] − H[k] is at least `ob.impulse_atr` = 1.5 ATR.
3. No candle from k + 1 to b traded below L[k].
4. Its height is no more than `ob.max_height_atr` = 2 ATR.

The zone is L[k] to H[k], confirmed at `b`. If no candle qualifies, there is no block.

- **Fresh:** no later low has reached H[k].
- **Tested:** a later low reached H[k], with no close below L[k].
- **Broken:** a candle closed below L[k].

### Fair value gaps (FVG)
*A gap left by a fast move.*

Bullish when L[i] > H[i−2], the middle candle closed up, and the gap is at least `fvg.min_atr` = 0.25 ATR. The zone is H[i−2] to L[i], confirmed at `i`. It is **open** until a later low enters it, then **part filled**, then **filled** when a low reaches H[i−2].

### Liquidity: equal highs and lows, zones and sweeps
*Places where stop orders probably sit. This is an inference from price; nobody outside the exchange can see the actual stops.*

- **Liquidity levels:** confirmed swings that price has not yet passed, plus the previous day's and previous week's high and low.
- **Equal highs:** two swing highs within `liq.equal_atr` = 0.1 ATR of each other, `liq.min_gap` = 5 to `liq.max_gap` = 100 candles apart, with nothing trading above them in between. The level is the higher of the two.
- **Drawn band:** from the level to `liq.band_atr` = 0.25 ATR beyond it.
- **Sweep of highs (bearish):** H[i] goes past the level by at least `liq.sweep_min_atr` = 0.05 ATR but C[i] closes back below it. The level must also be the highest point of the last `liq.major_lookback` = 50 candles; poking a lesser level uses it up without counting. A sweep of lows is the bullish mirror.
- **Taken:** C[i] closes at or beyond the level. A swept or taken level is used up. A smaller poke that closes back leaves the level in place.

### Crypto extras

- **Funding crowding:** funding is positive and at or above the `crypto.funding_extreme_pct` = 90th percentile of the last `crypto.funding_window_days` = 90 days. Longs then lose `crypto.funding_penalty` = 5 points. Shorts mirror this with negative funding.
- **Open interest:** price up with OI up is labelled "new positions", price up with OI down is "positions closing". Display only at first. Binance's free archive holds 5-minute history (I checked files back to December 2021), so Phase 4 can test whether it deserves a place in the score.
- **Liquidations:** display only.

## 3. Setups

A score alone never signals. One of three events must happen on the candle that just closed, and that candle must close up, in the top half of its range.

| Setup | Long condition | Stop goes below |
|---|---|---|
| **Sweep reversal** | This candle swept a low | the sweep low |
| **Break and retest** | A bullish BOS or CHoCH happened 2 to `setup.retest_max_age` = 20 candles ago at price P, no close below P since, this low came within `setup.retest_atr` = 0.25 ATR of P, and C > P | P |
| **Trend pullback** | Trend is up, and this low touched a bullish order block, open bullish FVG or support zone, then closed above its top edge | the zone |

If several match, all are listed. Statistics use the first match in the order above.

## 4. Score, 0 to 100

**The score measures how many conditions agree. It is not a probability of winning.** The app prints that sentence beside every score.

| Part | Points | How a long scores |
|---|---|---|
| Trend | `weights.trend` = 20 | 40% this timeframe, 35% the next, 25% the highest. Up = 1, sideways = 0.5, down = 0 |
| Structure | `weights.structure` = 20 | Last event bullish: 1, fading to 0 over `structure.max_age` = 100 candles. Bearish: 0 |
| Zones | `weights.zones` = 20 | Best zone touched: fresh order block 1.0, tested 0.6, open FVG 0.5, support strength ÷ 100. Add 0.2 if two kinds overlap, up to 1 |
| Liquidity | `weights.liquidity` = 15 | 0.7 if lows were swept in the last `liq.sweep_max_age` = 10 candles, plus 0.3 if untouched highs lie at least 1.5R away |
| Volume | `weights.volume` = 10 | Candle volume ÷ average of the previous `volume.length` = 20. Scales from `volume.rvol_low` = 0.8 (zero) to `volume.rvol_high` = 1.5 (full). Zero if the candle closed down |
| Momentum | `weights.momentum` = 10 | Half if RSI(`momentum.rsi_length` = 14) is above its value `momentum.rsi_rise` = 3 candles ago and below `momentum.rsi_cap` = 70. Half if the MACD histogram (`momentum.macd_fast` = 12, `momentum.macd_slow` = 26, `momentum.macd_signal` = 9) rose |
| Volatility | `weights.volatility` = 5 | ATR ranked against the last `volatility.window` = 200 candles. Full from the `volatility.inner_low` = 20th to `volatility.inner_high` = 80th percentile, half from the `volatility.outer_low` = 10th to `volatility.outer_high` = 90th, otherwise zero |

## 5. Entry, stop and targets

R is the distance from entry to stop.

- **Entry zone:** from C[i] down to `setup.entry_depth_atr` = 0.25 ATR below it, valid for `setup.valid_candles` = 3 candles. If price never returns, it is logged as "not filled".
- **Stop:** the lower of the setup's level and L[i], less `setup.stop_buffer_atr` = 0.25 ATR. If that is nearer than `setup.stop_min_atr` = 0.5 ATR it is widened to 0.5. If it is further than `setup.stop_max_atr` = 3 ATR there is no trade.
- **Target 1:** the nearest opposing level (resistance, bearish order block or untouched highs). If none is within `setup.far_target_r` = 3R, use `setup.default_t1_r` = 2R.
- **Target 2:** the next opposing level at least 0.5R past target 1, otherwise target 1 plus 1R. Never beyond 5R.
- **Management assumed in all statistics:** close `setup.t1_share` = 0.5 of the position at target 1, move the stop to entry from the next candle, close the rest at target 2, or at the close after `setup.time_stop` = 50 candles.
- **Invalidation:** a candle closing beyond the stop level before entry, or a CHoCH against the trade before entry.

## 6. When the answer is NO TRADE

Any one of these is enough, and the app shows which one.

| Gate | NO TRADE when |
|---|---|
| Stale data | No new closed candle for `gate.stale_tf` = 1.5 timeframes while the market is open, or a gap in the last 50 candles |
| Delayed data | The feed delay is more than `gate.max_delay_tf` = 0.25 of the timeframe. A 15-minute delay therefore allows signals only on 1h and above |
| Warm-up | Fewer than `gate.warmup` = 300 closed candles |
| Weak | Score below `gate.min_score` = 65 |
| Conflicting | Lead over the opposite direction is under `gate.min_lead` = 15 points |
| Against the big trend | The highest timeframe opposes the trade, unless it is a sweep reversal scoring `gate.reversal_min_score` = 75 or more |
| Not enough room | Target 1 is nearer than `gate.min_rr` = 1.5R, or under `gate.min_rr_net` = 1.2R after costs |
| Costs too high | Round-trip costs are more than `gate.max_cost_r` = 0.2 of R |
| Wild market | ATR is above the `gate.max_atr_pct` = 95th percentile |
| Already open | A signal in this symbol, timeframe and direction is still active |

**What the cost gate means in practice.** With crypto costs of 0.14% per round trip (0.05% fee and 0.02% slippage on each side), the stop must be at least 0.70% away. I measured how often BTC candles allowed that, using real Binance data from September to November 2026:

| Timeframe | Typical candle size (ATR) | A stop of 1 ATR passes | A stop of 3 ATR, the widest allowed, passes |
|---|---|---|---|
| 1m | 0.05% | 0% | 1% |
| 5m | 0.14% | 0.1% | 17% |
| 15m | 0.26% | 2% | 60% |
| 1h | 0.55% | 27% | 97% |
| 4h | 1.11% | 99.8% | 100% |

So 1m and 5m will say NO TRADE almost all the time and 15m most of the time. **Useful signals will come mainly from 1h and 4h.** That is the honest result of trading costs, not a fault. The shorter charts still work for viewing.

## 7. Signals never repaint

1. A signal is written once, at the candle close, with its rule version, settings, inputs and data label.
2. The database rejects any update or delete on signals. Results (filled, target hit, stopped, expired) go in a separate table.
3. Each record contains a fingerprint of the one before it, so later tampering is detectable.
4. An automated test replays history one candle at a time and compares it with a full run. Any difference fails the build.

## 8. Similar setups

"Similar" means the same setup, direction, market, timeframe and score band (65–74, 75–84, 85+), using **out-of-sample trades only**. The app shows the number of trades, win rate with its 95% range, average R and profit factor. With fewer than `backtest.min_trades_show` = 30 trades it says "too few to judge".

## 9. Backtest rules

- **Same code** for live and backtest. There is one engine, in Python.
- **Fills:** the earliest fill is the next candle. If it opens inside or below the entry zone, fill at the open. Otherwise price must trade *through* the entry, not just touch it. A gap past the stop fills at the worse price. If one candle hits both stop and target, count the **stop**. Orders are capped at `backtest.max_volume_pct` = 1 percent of the candle's volume.
- **Costs:** fees, slippage and the actual historical funding for each funding time held.
- **Split:** `backtest.train_pct` = 60 percent training, `backtest.validate_pct` = 20 validation, `backtest.test_pct` = 20 locked out-of-sample, with `backtest.embargo` = 50 candles left out between parts. Each look at the locked part is logged and counted on screen.
- **Walk-forward:** tune on one window, test on the next, roll forward. Windows by timeframe are in the settings file.
- **Survivorship:** testing today's index members on old data flatters the result. The app shows a warning wherever historical membership is unavailable.

**Verdict.** The app says **"No edge shown after costs"** unless all of these hold out of sample:

1. At least `backtest.min_trades_edge` = 100 trades.
2. The low end of the 95% range for average R is above zero. The range is widened for each extra settings variant tried.
3. Profit factor is at least `backtest.min_pf` = 1.1.
4. At least `backtest.min_windows_pct` = 60 percent of walk-forward windows are profitable.

Buy-and-hold for the same period is always shown beside it, with its return and drawdown.

## 10. Money at risk in the backtest

Returns and drawdown in the backtest assume that every trade risks `backtest.risk_pct` = 1 percent of the account.

## 11. What a first check on real data showed

I ran the pattern rules (not the signals) on real BTC candles from September to November 2026.

- **No repainting:** replaying the 15m, 1h and 4h history step by step gave zero differences from the full run.
- **One rule was wrong and is fixed.** The first version of the sweep rule had a recent sweep on the chart more than half the time, which made the liquidity score meaningless. With `liq.major_lookback` it is about a quarter of the time.
- **One rule to watch.** Structure breaks happen about every 15 candles with 3-candle swings. That is frequent, so Phase 4 will compare wider swings.


## 12. Details fixed while building the app

- **Memory limits.** The newest 60 order blocks and 60 gaps per direction, and the newest 200 liquidity levels per side, are kept.
- **Touches are judged on zones known before the candle.** A zone confirmed by a candle cannot be touched by it.
- **Zones on the chart** are the nearest ones with a strength of 20 or more. Signals still need `sr.min_strength`.
- **Fills.** On the candle that fills a waiting entry, the stop counts but targets do not, because the high may have come before the fill.
- **Walk-forward** chooses between three score limits (`gate.min_score`, plus 5, plus 10) on each training window. The range for average R is widened for those three tries.
- **Order size** is not capped by candle volume in the backtest, so `backtest.max_volume_pct` is not used yet. It would matter only for large orders or thinly traded shares.
- **1D** has only one higher timeframe, so its trend points are shared between the two that exist.

## 13. First backtest of the default rules

Six runs on BTC, ETH and SOL (1h and 4h) up to 27 December 2026 showed **no edge after costs**. All six together gave only 110 trades, 17 of them in the locked test. The table is in `README.md`.

## 14. Chart patterns, display only

The chart names the shape price is making now. **It is never part of a score or a signal.** Section 16 shows what followed these shapes in the past. Code: `services/api/app/patterns.py`.

**Peaks and dips.** A peak counts at the first close that is `pattern.swing_atr` = 2.5 ATR below it, a dip at the first close that far above it. They take turns, and once counted they never move. The name itself describes the newest candles, so it can change with the next one.

Tops are written out. Bottoms are the mirror image. The first match in this order is shown:

| Pattern | Rule |
|---|---|
| **Flag** | A move of at least `pattern.pole_atr` = 6 ATR within 30 candles, then two peaks and two dips that go sideways or against it and give back at most half |
| **Head and shoulders** | The last five turns are peak, dip, peak, dip, peak. The middle peak is at least `pattern.equal_atr` = 1 ATR above both others. The outer peaks, and the two dips, are within `pattern.shoulder_atr` = 1.5 ATR of each other. The head is at least `pattern.min_height_atr` = 3 ATR above the line through the dips |
| **Double top** | Two peaks within `pattern.equal_atr` of each other, the dip between them at least `pattern.min_height_atr` lower, and a rise of at least that size before the first peak, starting below the dip |
| **Triangle, wedge, channel, range, broadening** | Lines through the last two peaks and the last two dips. A line that moves less than `pattern.flat_atr` = 1 ATR is flat. Both lines sloping the same way are a wedge if the space shrinks to three quarters or less, broadening if it grows by a third or more, otherwise a channel. Closes must stay within 1 ATR of the lines |

- **Confirmed** (tops, bottoms, head and shoulders): a close `pattern.break_atr` = 0.25 ATR past the middle point or neckline. **Broke up, broke down** (the others): a close that far past a line. Otherwise it is **forming**.
- **No clear pattern:** none of these fit, the shape began more than `pattern.max_age` = 200 candles ago, or price has already moved the pattern's full height away.
- On BTC, ETH and SOL (15m, 1h, 4h, about 1,500 candles each up to 27 December 2026) a name was shown about three quarters of the time.

## 15. The lean, and why there are not more signals

When the rules say NO TRADE, the app shows which side scores higher: a **lean**. A lead under 3 points is very slight and says nothing, 3 to 10 is slight, 10 to 25 clear, more is strong. It is not a signal and is never logged as one.

`tools/lean_history.py` measured what followed on past prices of BTC, ETH and SOL (Binance spot, made 2026-12-27): was the lean right 12 candles later? Results are in `config/lean.json`, and the chart shows the matching row.

| Timeframe | Clear buy | Strong buy | Clear sell | Strong sell |
|---|---|---|---|---|
| 5m | 47.4% of 4,399 | 46.6% of 3,629 | 48.8% of 4,458 | 47.8% of 3,999 |
| 15m | 47.7% of 4,354 | 47.2% of 3,559 | 47.8% of 4,636 | 47.0% of 4,021 |
| 1h | 50.2% of 3,433 | 48.5% of 2,886 | 47.7% of 3,299 | 46.8% of 2,799 |
| 4h | 49.9% of 1,714 | 48.7% of 1,350 | 49.5% of 1,738 | 48.2% of 1,369 |
| 1D | 50.6% of 247 | 48.4% of 217 | 50.4% of 228 | 49.2% of 199 |

**That is a coin toss.** No lean beat the costs of 0.14% even at the low end of its range.

Looser rules give more signals, and lost money. Average result of each trade, costs included:

| Timeframe | Today's rules | Score 50 is enough | Every lean of 50 or more, no setup needed |
|---|---|---|---|
| 5m | 8 trades, −0.77R | 18 trades, −0.59R | 102 trades, −0.03R |
| 15m | 27 trades, −0.28R | 84 trades, −0.31R | 548 trades, −0.11R |
| 1h | 84 trades, −0.16R | 279 trades, −0.09R | 2,401 trades, −0.17R |
| 4h | 27 trades, +0.11R | 155 trades, −0.17R | 2,138 trades, −0.13R |
| 1D | no trades | no trades | 232 trades, −0.12R |

So the strict rules stay, and the lean is shown with its past results beside it.

## 16. What followed each sign on the chart

Also from `tools/lean_history.py`: BTC, ETH and SOL, 15m, 1h, 4h together, price 12 candles later. "Right" means that price went the way traders usually expect. The Learn screen shows these numbers under "Will price go up or down?".

| Sign | Right | Cases | Average move that way |
|---|---|---|---|
| block down | 51.6% | 4,155 | −0.15% |
| block up | 52.4% | 4,189 | −0.00% |
| bos down | 45.6% | 3,049 | −0.10% |
| bos up | 46.5% | 3,059 | +0.08% |
| channel down | 52.7% | 877 | +0.37% |
| channel up | 48.3% | 993 | +0.10% |
| choch down | 47.1% | 3,893 | −0.01% |
| choch up | 48.6% | 3,884 | −0.01% |
| double down | 46.4% | 377 | +0.06% |
| double up | 49.0% | 312 | −0.02% |
| ema down | 47.0% | 2,052 | −0.01% |
| ema up | 48.8% | 2,027 | +0.09% |
| flag down | 42.3% | 26 | −0.17% |
| flag up | 45.8% | 24 | +0.43% |
| gap down | 50.0% | 6,835 | −0.05% |
| gap up | 50.6% | 6,934 | +0.10% |
| macd down | 49.0% | 7,169 | −0.00% |
| macd up | 49.7% | 7,192 | +0.04% |
| rsi down | 49.5% | 2,101 | −0.20% |
| rsi up | 52.2% | 2,148 | −0.04% |
| shoulders down | 46.3% | 95 | +0.02% |
| shoulders up | 59.5% | 116 | +1.14% |
| sweep down | 51.8% | 2,630 | −0.15% |
| sweep up | 53.5% | 2,590 | +0.04% |
| triangle down | 44.6% | 698 | −0.06% |
| triangle up | 48.1% | 672 | −0.05% |
| wedge down | 53.1% | 490 | +0.13% |
| wedge up | 48.9% | 425 | −0.02% |
| zones down | 50.4% | 3,138 | −0.08% |
| zones up | 52.3% | 3,153 | +0.02% |

Costs are about 0.14%. A pattern counts when it is confirmed or broken, everything else on the candle where it appears.

## 17. Testing your own strategy

Code: `services/api/app/strategy.py`. Backtest, My strategy.

- **Entry:** all chosen rules must be true on a closed candle, and not all of them on the candle before. Signs that "just happened" may be a few candles old (3, unless you change it). The trade starts at the open of the next candle. One trade at a time for each coin.
- **Exit:** a stop measured in ATR, a target as a multiple of the risk (or none), an optional stop that follows each close by the same distance, and a time limit. If one candle reaches stop and target, the stop counts. If a candle opens past the stop, the worse price counts.
- **Costs:** the percentage from Settings on both sides, and real funding payments where the source has them.
- **Locked part:** the last 20% of the history is hidden until you ask for it. The range of its average is widened for every different idea you have opened there on that timeframe. Trades across the border are left out.
- **Chance:** 400 entries drawn at random for each coin, with the same exits and costs. An idea that is not better than this has no useful entry rule.
- **Passed** needs all four: at least 100 trades in the locked part, an average above zero even at the low end of its range, a profit factor of at least 1.1, and 4 of 6 equal periods in profit.

Tests check that no rule changes when later candles are cut off, and that random prices give about zero.

The four example ideas on BTC, ETH and SOL (Binance spot, up to 27 December 2026, no funding) did not pass. The best was Breakout on 4h with +0.21R for each trade, and entries by chance with the same exits earned the same.

**In your own words.** With an Anthropic key, Claude can turn a sentence into these rules. It receives only that sentence and the list of rules, never prices or results. Every value is checked before it reaches the form.

## 18. The signal record on free hosting

A free server forgets its database at each restart. Every device that opens the app keeps a copy of the signal record and hands back what is missing. The server refuses a row whose seal or contents do not fit, and never changes a row it has. The seal finds damage. It cannot stop the owner of a device from inventing a record for themselves.
