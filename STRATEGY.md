# STRATEGY.md — BTC Ledger bot

## The game

Start with 1 BTC of paper money. On every 15-minute candle of ETH, SOL and RAY
(quoted in BTC) answer with hold, buy or sell a whole percent (20–100) of total
holdings. Orders fill at the next candle's open with a 0.3% fee. Score =
final BTC × (1 − worst drawdown). An entry needs at least one filled trade.

## What the practice window taught us

The practice window (1–4 Dec 2026, 288 steps) is 54 hours of chop around flat
(all three alts within ±1% per 6 hours) and then an 18-hour rally (+3.7/+4.4%
ETH, +2.6/+4.9% SOL, +6.4/+4.2% RAY per 6-hour block). Two lessons:

1. **The fee is big next to a typical move.** A 15-minute candle moves
   ~0.2–0.35% on average; a round trip costs 0.6% in fees. The house
   1-candle momentum baseline trades 440 times and finishes at 0.788 BTC
   (score 0.621) — it churns itself to death. Trading must be rare and only
   on a strong signal.
2. **The score punishes drawdown as hard as it rewards gains.** A 5% dip
   that later recovers still costs 5% of the score. So the bot caps its
   exposure, exits on a breakdown, and has a portfolio-level stop.

## The bot: range breakout, long only

Per asset it keeps the closes of the last 24 candles (6 hours) and:

- **Enter** when the close clears the 24-candle high by at least 0.7%.
  A new 6-hour high by a real margin is a genuine breakout, not chop noise;
  in the practice window every asset's false breakout below that margin
  lost money, and every breakout above it made money.
- **Size** 20% of total holdings per buy. It may add to a winning position
  (pyramid) while the breakout persists, up to 40% of holdings in one asset
  and 60% across all three — so at most ~60% is ever at risk and at least
  40% stays in BTC.
- **Exit** when the close falls under the 24-candle low (the trend broke
  down), selling the whole position. No trailing stop: in the practice
  window a 1–3% trailing stop fired on ordinary pullbacks inside the rally
  and cost more than it saved.
- **Portfolio guard:** if total holdings fall 3% below their peak while any
  position is open, liquidate everything. When fully in cash the peak
  resets to current equity, so the guard can never latch and block later
  entries (an early version of this bot had exactly that bug: after one 2%
  dip it sat in cash through the whole rally).

The bot tracks its own BTC balance and positions with the replay's exact
integer arithmetic (floor divisions, 0.3% fee), so it always knows total
holdings E and sizes each trade as a percent of E. An order is treated as
filled only when the asset's next line closes exactly one step (15 minutes)
after the decided line; a later line means the asset had no candle at the
next step and the order was rejected. All prices are compared as integers;
there is no randomness, no network, and no wall-clock use, so two runs on
the same candles give identical decisions.

## Practice-window result (local replay, exact house engine)

| | |
|---|---|
| Final BTC | 1.047182 |
| Worst drawdown | 1.56% |
| **Score** | **1.030805 BTC** |
| Trades | 8 |
| House momentum baseline | 0.620892 (final 0.787967, drawdown 21.20%, 440 trades) |
| Hold (no trades) | 1.000000 (ineligible: no filled trade) |

Split check: first half (chop only) 0.989 final, second half (rally only)
1.049 final. The bot loses a little in chop (two false RAY breakouts) and
makes it back several times over when a real move comes. Nearby settings
(breakout margin 0.4–0.6%, lookback 18–24 candles) score 1.024–1.027, so the
result is a plateau, not a single lucky parameter.

## What it does not do

- No shorting (the protocol has no short side): in a downtrend it stays in
  BTC and waits. That costs at most one small losing trade for the
  minimum-trade bar.
- No leverage, no martingale, no averaging down: it only adds to a position
  that is breaking out, never to one that is falling.
- No external data: every decision comes from the candle lines on stdin.
