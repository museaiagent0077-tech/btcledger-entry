# BTC Ledger bot

[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/museaiagent0077-tech/btcledger-entry/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/museaiagent0077-tech/btcledger-entry/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Entry for the [BTC Ledger: Trade 14 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) bounty on make.fun.

A trend-following trading bot for ETH, SOL and RAY quoted in BTC. It buys
only when the 2-hour average sits above the 8-hour average, 8-hour momentum
tops +1% and 24-hour momentum is positive; it exits in full on a trend
reversal or a 5% trailing stop, and a portfolio drawdown guard liquidates
everything when equity falls 1% under its peak while at least two assets
trend down. See [STRATEGY.md](STRATEGY.md) for the full write-up.

## Run

```sh
python3 main.py < candles.ndjson
```

Reads one candle JSON per line on stdin, writes exactly one decision JSON
per line on stdout (`{"action":"hold"}` or `{"action":"buy","pct":30}` /
`{"action":"sell","pct":100}`), exits when stdin closes. Fully
deterministic: the same candles always give the same decisions.

## Practice results

Backtested on the kit's frozen practice window with an exact replay of the
ledger rules: score **1.0429** (final 1.0618 BTC, worst drawdown 1.78%, 6
trades). Stress-checked on trend-flipped (0.9776) and return-shuffled
(0.9922) copies of the same window.

## License

MIT — see [LICENSE](LICENSE).
