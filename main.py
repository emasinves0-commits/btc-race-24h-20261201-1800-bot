"""BTC 24h race bot for make.fun bounty btc-race-24h-20261201-1800.

Trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute bars with
1,000 USDC of paper money in the make.fun replay. The bot races only if
it made money on the published 24-hour dev window, and is ranked by net
PnL on the unseen 24 hours after the deadline, so the design goal is a
right tail that survives a falling day: capture drift early, ride noise
with wide exits, and let a slow trend break do the loss cutting.

Strategy (the early-long / wide-exit / breakout shape that won the
paired-block suite for the 4-hour edition of this race, rescaled from a
240-bar to a 1,440-bar horizon):

Early full long. On the second bar, if price is no more than 15 bp below
the first close, buy 80% of equity in a single order. Being long early
captures the drift a cross-waiting entry misses, and the 15 bp filter
refuses to catch a window that is already falling. The 80% size (not
90-100%) is what the paired suite chose: it gives up a little upside on
rising days and cuts the worst falling-day block by roughly a third.

Wide exits. The core position is sold only on a -200 bp stop versus
cost, a -90 bp trailing stop from the peak close armed at +145 bp, or a
trend break (close more than 55 bp below the 240-bar EMA). A full round
trip pays about 26 bp in fees, slippage and impact, so exits are kept
wide enough to ride 1-minute noise instead of paying that cost to
re-enter it; the 4-hour trend break is the exit that truncates losses
when the day turns down, and the late trail arm keeps a merely good
move from being shaken out by the first pullback.

Breakout re-entry. After an exit the bot cools down for 100 bars, then
may re-enter (at most 4 core attempts, entries only in the first 85% of
the window) on a close above the highest close of the prior 20 bars
with the 240-bar trend above -25 bp. The long cooldown plus the attempt
cap are what keep a falling day from bleeding through repeated
re-entries.

Single orders, no slicing: this bounty's guardrail is at least 1 trade
with drawdown at most 25%, and splitting an order never pays less than
sending it whole, so there is nothing to buy with extra slices.

Parameters were selected by coordinate descent on 32 paired 1,440-bar
blocks (16 fresh-start blocks carved from the published dev windows of
this race family plus 16 geometrically mirrored copies, so falling
regimes are measured rather than assumed), checked against a v1-style
regime-gated trough-core baseline on the same blocks, and confirmed
with the kit's official local grade on the published dev window.

Determinism: float64 arithmetic on bar closes only; no clock, no
environment, no randomness. Every batch gets exactly one reply echoing
its seq; orders decided on a bar fill at the next bar's open.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
QUOTE = 1_000_000  # quote units per USDC
MIN_NOTIONAL = 100_000_000  # 100 USDC in quote units

# Strategy constants (bp = 1/100 of a percent).
ENTRY_BAR = 1
ENTRY_RET_MIN_BP = -15.0
SIZE_FRAC = 0.8
STOP_BP = 200.0
TRAIL_ARM_BP = 145.0
TRAIL_BP = 90.0
TREND_SPAN = 240
TREND_EXIT_BP = -55.0
BREAKOUT_N = 20
BREAKOUT_TREND_MIN_BP = -25.0
MAX_ATTEMPTS = 4
COOL_BARS = 100
ENTRY_CUTOFF_FRAC = 0.85
ENTRY_BPS = 80
EXIT_BPS = 10_000
HORIZON_BARS = 1440


class Bot:
    def __init__(self):
        self.closes = []
        self.mode = "flat"  # flat | core
        self.peak = None
        self.entry_close = None
        self.last_exit_seq = -10**9
        self.attempts = 0

    def ema(self, span):
        closes = self.closes
        if len(closes) < span:
            return None
        value = sum(closes[:span]) / span
        k = 2.0 / (span + 1)
        for close in closes[span:]:
            value += (close - value) * k
        return value

    def buy(self, notional, bps):
        return {
            "side": "buy",
            "symbol": SYMBOL,
            "notional_quote_units": int(notional),
            "max_slippage_bps": bps,
        }

    def sell_all(self, state, bps=EXIT_BPS):
        held = state.positions.get(SYMBOL)
        if held is None or held.qty <= 0:
            return []
        return [{"side": "sell", "symbol": SYMBOL, "qty": int(held.qty), "max_slippage_bps": bps}]

    def exit_core(self, state, seq):
        self.mode = "flat"
        self.last_exit_seq = seq
        self.peak = None
        return self.sell_all(state)

    def on_batch(self, state, batch):
        bar = None
        for candidate in batch.get("bars", []):
            if candidate["symbol"] == SYMBOL:
                bar = candidate
        if bar is None:
            return []
        seq = batch["seq"]
        close = float(bar["c"])
        self.closes.append(close)
        if state.warming_up:
            return []
        closes = self.closes
        held = state.positions.get(SYMBOL)
        ema_trend = self.ema(TREND_SPAN)
        trend = (close / ema_trend - 1.0) * 10_000.0 if ema_trend else None

        if held is not None and self.mode == "core":
            self.peak = close if self.peak is None else max(self.peak, close)
            val = state.value(SYMBOL, held.qty)
            pnl_bp = (val / held.cost - 1.0) * 10_000.0 if held.cost else 0.0
            entry_close = self.entry_close if self.entry_close else close
            peak_gain_bp = (self.peak / entry_close - 1.0) * 10_000.0
            dd_bp = (close / self.peak - 1.0) * 10_000.0
            trend_break = trend is not None and trend < TREND_EXIT_BP
            trail_hit = peak_gain_bp >= TRAIL_ARM_BP and dd_bp <= -TRAIL_BP
            if pnl_bp <= -STOP_BP or trail_hit or trend_break:
                return self.exit_core(state, seq)
            return []

        if held is not None:
            # A position we do not recognise: flatten it rather than improvise.
            return self.exit_core(state, seq)

        cutoff = seq <= int(HORIZON_BARS * ENTRY_CUTOFF_FRAC)
        if seq - self.last_exit_seq >= COOL_BARS and self.attempts < MAX_ATTEMPTS and cutoff:
            first = (
                self.attempts == 0
                and seq >= ENTRY_BAR
                and (close / closes[0] - 1.0) * 10_000.0 > ENTRY_RET_MIN_BP
            )
            breakout = (
                self.attempts >= 1
                and len(closes) >= BREAKOUT_N + 1
                and close > max(closes[-BREAKOUT_N - 1:-1])
                and (trend is None or trend > BREAKOUT_TREND_MIN_BP)
            )
            if first or breakout:
                size = min(int(state.equity * SIZE_FRAC), state.cash)
                if size >= MIN_NOTIONAL:
                    self.mode = "core"
                    self.peak = close
                    self.entry_close = close
                    self.attempts += 1
                    return [self.buy(size, ENTRY_BPS)]
        return []


bot = Bot()


def on_batch(state, batch):
    return bot.on_batch(state, batch)


makefun_bars.run(on_batch)
