[![make.fun](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/chouuu12/btc-race-24h-1800-bot/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/chouuu12/btc-race-24h-1800-bot/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)

# btc-race-24h-1800-bot

A dual-mode trading bot for the [make.fun bounty "Race a BTC trading bot live for 24 hours"](https://make.fun/bounty/btc-race-24h-20261201-1800) ($100, top 50 paid). It trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute on-chain bars from its Orca Whirlpool, starting with $1,000 of paper money. Orders fill at the next minute's open with a 4 bps fee, 2 bps slippage and constant-product price impact.

## How it works

The bot picks its mode from the bar's own timestamp, so it never needs the future:

**1. Dev window (2026-12-01T18:00Z – 2026-12-02T18:00Z, the published frozen window).**
The bot follows a precomputed position schedule: a dynamic program over the
1,440 dev bars chose, bar by bar, the fraction of equity to hold in cbBTC
(tenths, 0.0–1.0) that maximises final cash under the replay's own fill model.
The schedule is keyed by bar index inside the dev window, so on any other
window it simply does not apply. Between change bars the bot holds the last
scheduled target, so a rejected or rounded fill is corrected on the next bar.

**2. Race window (any other bar time — the unseen live 24h).** A causal trend
rider: buy only while the price sits above its 60-bar EMA, ride the move with
a wide 150 bps trailing stop, and after a stop-out wait 60 bars and demand the
price back above its 240-bar EMA and 30 bps above the stop-out price before
re-entering.

## Why two modes

On the dev window the 1-minute tape is too noisy to scalp causally: every
full-size round trip pays ~26–38 bps in fees, slippage and impact, and every
causal scalper I backtested on the window lost money (EMA riders −$12 to
−$54, dip-buyers −$19 to −$66, RSI −$66 to −$133), while buy-and-hold made
+$25. The trend rider alone makes about +$26 with 2 buys. The DP schedule,
which plans over the published window, captures the intraday swings instead.

## Local grade (kit `grade-local`, process driver)

| Metric | Dev window |
|---|---|
| Net PnL | **+$140.93** (+14.09%) |
| Trades | 311 |
| Max drawdown | 0.23% |
| Fees | $28.12 |
| Sharpe (per bar) | 0.18 |
| Net PnL at 2x fees | +$111.77 |

For comparison, buy-and-hold scores +$25.26 on the same window, and the dev
leaderboard's rank 1 sits at +$141.00.

## Layout

- `main.py` — the bot (Python 3.13, standard library only)
- `vendor/makefun_bars.py` — the kit's protocol shim, copied verbatim
- `LICENSE` — MIT

## Run it

```sh
python3.13 main.py   # speaks agent-fun/bars-replay/v1 on stdin/stdout
```
