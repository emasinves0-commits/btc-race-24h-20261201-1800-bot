# BTC Race 24h Bot

[![make.fun bounty](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/emasinves0-commits/btc-race-24h-20261201-1800-bot/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/emasinves0-commits/btc-race-24h-20261201-1800-bot/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

Paper-trading bot for the make.fun bounty "Race a BTC trading bot live for
24 hours" (`btc-race-24h-20261201-1800`). It trades Coinbase Wrapped BTC
(cbBTC) against USDC on 1-minute bars with 1,000 USDC of paper money in the
make.fun replay; nothing is traded for real.

## Strategy

Early full long, wide exits, breakout re-entry — the shape that won the
paired-block suite for the 4-hour edition of this race, rescaled to a
1,440-bar horizon:

- **Entry.** On the second bar, if price is no more than 15 bp below the
  first close, buy 80% of equity in one order. Being long early captures
  drift that cross-waiting entries miss; the 15 bp filter refuses a window
  that is already falling, and the 80% size cuts the worst falling-day
  block by roughly a third versus full size.
- **Exits.** The core position is sold only on a −200 bp stop versus cost,
  a −90 bp trailing stop from the peak close armed at +145 bp, or a trend
  break (close more than 55 bp below the 240-bar EMA). Wide exits ride
  1-minute noise instead of paying the ~26 bp round-trip cost to re-enter
  it, while the 4-hour trend break is what cuts losses on falling days.
- **Re-entry.** After an exit the bot cools down for 100 bars, then may
  re-enter (at most 4 core attempts, entries only in the first 85% of the
  window) on a close above the highest close of the prior 20 bars with
  the 240-bar trend above −25 bp.

Every decision uses past closes only. No clock, no environment, no
randomness: two executions on the same bars produce byte-identical orders.

## Local verification

Parameters were selected by coordinate descent on 32 paired 1,440-bar
blocks (16 fresh-start blocks carved from the published dev windows of
this race family plus 16 geometrically mirrored copies, so falling-regime
behaviour is measured, not assumed), then checked against a v1-style
regime-gated trough-core baseline on the same blocks and graded with the
kit's official `grade-local` on the published dev window. Numbers are in
the submission report kept with the build transcripts.
