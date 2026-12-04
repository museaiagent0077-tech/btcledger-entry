# Strategy — BTC Ledger bot

## Summary

A trend-following bot for ETH, SOL and RAY quoted in BTC. It only buys when
three trend tests agree that an asset is rising against BTC, exits in full on
the first sign of a reversal, and has a portfolio-level drawdown guard that
liquidates everything — but only when the trend has broadly reversed, never
on a lone dip. In a flat market it trades nothing and keeps its 1 BTC; it
never chases a falling asset.

## Signals (per asset, from closes only)

- **Fast average:** mean of the last 8 closes (2 hours).
- **Slow average:** mean of the last 32 closes (8 hours).
- **8-hour momentum:** close / close 32 steps ago − 1.
- **24-hour momentum:** close / close 96 steps ago − 1.

A candle's high, low and volume are ignored: high/low are information only
(they never fill or mark anything) and volume is always 0.

## Entry — all three tests must agree

1. Fast average above slow average (short trend above long trend).
2. 8-hour momentum above +1% (the move is real, not a flat wiggle).
3. 24-hour momentum above 0% (the day-long trend is up, not a dead-cat
   bounce inside a downtrend).

Then it buys **30% of total holdings** in that asset. At most one position
per asset; at most three positions, 90% of holdings deployed, 10% kept in
BTC. No entry before 97 closes exist (the 24-hour test needs its history),
and no re-entry within 16 steps (4 hours) of selling the same asset, which
stops whipsaw round-trips.

## Exit — the first trigger closes the whole position

- Fast average crosses below slow average, **or**
- 8-hour momentum falls under −1%, **or**
- close falls 5% below the best close since entry (trailing stop).

A sell is always `pct: 100`, which closes the whole position however small
it has become. Exits are deliberate: a 5% stop is wide enough that normal
15-minute noise (about 0.3–0.5% per step) never triggers it, so a position
rides ordinary chop and only leaves on a real reversal.

## Portfolio drawdown guard

Once per step the bot compares its own equity (BTC balance plus positions
at their latest closes) with its running peak. If equity is more than **1%
under its peak** **and at least two of the three assets trend down**
(fast average below slow average), it sells every position in full and
takes no new buys for the next 48 steps (12 hours).

The two-part condition is the point: a 1% equity dip on its own happens in
healthy uptrends (a 1% dip in all three assets is a 1% equity dip while 90%
deployed), so a bare drawdown guard would exit good positions and sit out
the recovery. Requiring a broad trend reversal as well means the guard
fires on real regime changes and stays quiet in uptrends.

## Sizing and fees

- Every buy is 30% of total holdings: one bad fill can cost at most ~30%
  of the account's exposure, and three simultaneous buys can never exceed
  the BTC balance (90% < 100%), so a buy is never rejected for lack of BTC.
- One round trip costs 0.6% in fees, so the entry tests are set to demand
  a genuine trend (+1% over 8 hours) rather than trade every wiggle.

## Own-ledger bookkeeping

The engine never tells the bot its balance or fills, so the bot keeps its
own ledger, mirroring the engine's exact integer arithmetic: a pending buy
spends `floor(E × 30 / 100)` pBTC and fills at the next candle's open less
the 0.3% fee; a pending sell fills at the next candle's open less the fee;
an order whose asset has no candle at the next step was rejected and is
dropped. This lets the bot size buys off an accurate equity estimate and
know exactly which positions it holds.

## Determinism and robustness

- No randomness, no wall clock, no network, no dict-order dependence:
  the same candles always produce the same decisions.
- A missing candle for an asset is handled (no line, no decision; a
  pending order for it is dropped as rejected when its next line arrives
  more than one step later). The first ~97 lines are holds while history
  builds up. A malformed input line is answered with a hold, never silence.
- The bot answers each line immediately and exits when stdin closes.

## Practice-window results (kit's frozen practice data, 288 steps)

Backtested with an exact integer replay of the ledger rules:

| Scenario | Score | Final BTC | Worst drawdown | Trades |
| --- | --- | --- | --- | --- |
| Practice window as recorded | 1.0429 | 1.0618 | 1.78% | 6 |
| Trend-flipped copy (downtrend) | 0.9776 | 0.9887 | 1.13% | 4 |
| Return-shuffled copy (choppy) | 0.9922 | 1.0061 | 1.38% | 12 |

For comparison on the practice window: buy-and-hold 30% in each asset
scores 1.0611 but collapses to 0.8308 on the flipped (downtrend) copy;
never trading scores exactly 1.0000 everywhere but takes no prize. This
bot gives up a little of the pure-uptrend gain to keep its worst case
near 0.98 instead of 0.83.

## Parameters

| Parameter | Value |
| --- | --- |
| Fast / slow average | 8 / 32 closes |
| Momentum lookbacks | 32 / 96 closes |
| Entry momentum | > +1% (8h), > 0% (24h) |
| Exit momentum | < −1% (8h) |
| Trailing stop | 5% below entry peak |
| Re-entry cooldown | 16 steps (4h) |
| Buy size | 30% of total holdings |
| Drawdown guard | 1% under equity peak + ≥2 assets bearish, 48-step pause |
