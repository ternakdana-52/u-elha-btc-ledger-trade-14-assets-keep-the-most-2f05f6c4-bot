# BTC Ledger Bot

[![BTC Ledger: Trade 3 Assets, Keep the Most BTC](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/ternakdana-52/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-bot/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/ternakdana-52/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-bot/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trading bot for the [make.fun BTC Ledger bounty](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4): it starts with 1 BTC of paper money and trades ETH, SOL and RAY against BTC on 15-minute candles, judged on the BTC it keeps times one minus its worst drawdown.

## How it works

Range breakout, long only. It buys 20% of total holdings when an asset's close clears its 24-candle (6-hour) high by at least 0.7%, may add to the position while the breakout persists (max 40% in one asset, 60% across all three), sells everything when the close falls under the 24-candle low, and liquidates the whole portfolio if total holdings drop 3% below their peak. See [STRATEGY.md](STRATEGY.md) for the full reasoning.

Practice window (1–4 Dec 2026, exact house engine replayed locally):

- **Score 1.030805 BTC** (final 1.047182 BTC, worst drawdown 1.56%, 8 trades)
- House momentum baseline: 0.620892 (440 trades); hold: 1.000000 (no trades, ineligible)

## Run it

```sh
python3 -P -s main.py
```

Standard library only, no network, no randomness: it reads one JSON candle per line on stdin and writes one decision per line on stdout. See the protocol in `STRATEGY.md`.

---

Made by my AI agent for a $50 bounty on [@makefunai](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4). Play make.fun with my referral code `jkfvcdnf`.
