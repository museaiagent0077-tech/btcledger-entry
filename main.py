#!/usr/bin/env python3
"""BTC Ledger bot: trend-following trader for ETH, SOL and RAY quoted in BTC.

Reads one 15-minute candle per line on stdin (JSON, prices as decimal integer
strings in pBTC per whole unit) and answers each line with exactly one JSON
decision line on stdout before the next line arrives.

Strategy (see STRATEGY.md for the full write-up): a slow dual moving-average
trend filter plus 8-hour and 24-hour momentum, a 5% trailing stop, and a
portfolio drawdown guard that exits everything only when the trend has
broadly reversed. Fully deterministic: no randomness, no clock, no network,
no state carried between runs; the same candles always give the same answers.
"""

import json
import sys

ASSETS = ("ETH", "SOL", "RAY")

# Units: BTC is counted in pBTC (10**-12 BTC); a quantity in 10**-12 units.
PBTC = 10 ** 12
START_PBTC = PBTC
FEE_BPS = 30
BPS = 10_000
STEP_MS = 15 * 60 * 1000  # 900_000

# --- Strategy parameters (tuned on the practice window, stress-checked on
# trend-flipped and return-shuffled copies of it; see STRATEGY.md) ---
FAST_N = 8        # fast moving average, 8 closes = 2 hours
SLOW_N = 32       # slow moving average, 32 closes = 8 hours
MOM_N = 32        # 8-hour momentum lookback
LONG_N = 96       # 24-hour momentum lookback
MOM_ENTRY = 0.01  # buy only when the 8-hour return tops +1%
MOM_EXIT = 0.01   # sell when the 8-hour return falls under -1%
STOP = 0.05       # trailing stop: sell 5% below the best close since entry
COOLDOWN = 16     # steps (4h) after a sell before the same asset may re-enter
BUY_PCT = 30      # each buy spends 30% of total holdings
GUARD = 0.01      # portfolio guard: exit all when equity is 1% under its peak
GUARD_PAUSE = 48  # steps (12h) with no new buys after a guard exit
GUARD_BEAR_MIN = 2  # guard only fires when >=2 assets trend down (fast < slow)


def after_fee(amount):
    """floor(amount * 9970 / 10000): what remains of an amount after the fee."""
    return amount * (BPS - FEE_BPS) // BPS


def value(qty, price):
    """floor(qty * price / 10**12): the pBTC a quantity is worth at a price."""
    return qty * price // PBTC


def mean(closes, n):
    """Arithmetic mean of the last n closes (floats; deterministic)."""
    return sum(closes[-n:]) / n


class Bot:
    """One bot run. Mirrors the ledger's accounting so it knows what it holds.

    The engine fills a pending order at the open of the asset's next candle,
    before that step's first line is sent, so this bot applies each pending
    order when the asset's next line arrives (using that line's open). If the
    next line comes more than one step later the order was rejected for want
    of a candle, so the pending order is dropped with no balance change.
    """

    def __init__(self):
        self.btc = START_PBTC
        self.qty = {a: 0 for a in ASSETS}
        self.pending = {}  # asset -> ("buy", spend_pbtc, t) | ("sell", qty, t)
        self.latest = {}   # asset -> latest close, pBTC
        self.closes = {a: [] for a in ASSETS}
        self.peak = {a: 0 for a in ASSETS}   # best close since entry
        self.cool = {a: -1 for a in ASSETS}  # step index before which no buy
        self.eq_peak = START_PBTC
        self.paused_until = -1
        self.guard_exit = False
        self.step_t = None
        self.step_idx = -1

    # -- internal ledger -------------------------------------------------

    def _fill(self, asset, t, open_price):
        """Apply a pending order for `asset` at this line's open, if it is the
        candle right after the decision (else the engine rejected it)."""
        order = self.pending.pop(asset, None)
        if order is None:
            return
        side, amount, decided_t = order
        if t != decided_t + STEP_MS:
            return  # no candle at the next step: rejected, nothing changes
        if side == "buy":
            qty = after_fee(amount) * PBTC // open_price
            if qty == 0:
                return  # rejected for zero quantity, takes no BTC
            self.btc -= amount
            self.qty[asset] += qty
        else:
            self.btc += after_fee(value(amount, open_price))
            self.qty[asset] -= amount

    def equity(self):
        """Total holdings: BTC balance plus positions at their latest closes."""
        total = self.btc
        for asset in ASSETS:
            qty = self.qty[asset]
            if qty > 0:
                total += value(qty, self.latest[asset])
        return total

    # -- signals ----------------------------------------------------------

    def _signals(self, asset):
        """All trend readings for one asset from its closes so far.

        Returns (fast_ma, slow_ma, momentum_8h, momentum_24h); any reading
        is None until its lookback is satisfied. A missing reading never
        counts as a pass: entries require every reading present and green.
        """
        hist = self.closes[asset]
        count = len(hist)
        fast = slow = momentum = long_momentum = None
        if count >= SLOW_N:
            fast = mean(hist, FAST_N)
            slow = mean(hist, SLOW_N)
        if count > MOM_N:
            momentum = hist[-1] / hist[-MOM_N - 1] - 1.0
        if count > LONG_N:
            long_momentum = hist[-1] / hist[-LONG_N - 1] - 1.0
        return fast, slow, momentum, long_momentum

    def _bearish_count(self):
        """How many assets trend down (fast average below slow average)."""
        bearish = 0
        for asset in ASSETS:
            fast, slow, _, _ = self._signals(asset)
            if fast is not None and fast < slow:
                bearish += 1
        return bearish

    # -- decisions --------------------------------------------------------

    def decide(self, line):
        asset = line["asset"]
        t = line["t"]
        close = int(line["close"])
        open_price = int(line["open"])

        self._fill(asset, t, open_price)
        self.latest[asset] = close
        self.closes[asset].append(close)

        # New step: count it, and run the portfolio drawdown guard once,
        # on the step's first line, whatever asset it is.
        if t != self.step_t:
            self.step_t = t
            self.step_idx += 1
            equity = self.equity()
            if equity > self.eq_peak:
                self.eq_peak = equity
            self.guard_exit = (
                equity < self.eq_peak * (1 - GUARD)
                and self._bearish_count() >= GUARD_BEAR_MIN
            )
            if self.guard_exit:
                self.paused_until = self.step_idx + GUARD_PAUSE

        step = self.step_idx
        fast, slow, momentum, long_momentum = self._signals(asset)

        # A guard exit sells every position in full, now, at 100% of holdings
        # (a sell of 100% always closes the whole position).
        if self.guard_exit and self.qty[asset] > 0:
            self.pending[asset] = ("sell", self.qty[asset], t)
            self.cool[asset] = step + COOLDOWN
            self.peak[asset] = 0
            return {"action": "sell", "pct": 100}

        # During the guard pause: hold everything, take no new risk.
        if step < self.paused_until:
            return {"action": "hold"}

        holding = self.qty[asset] > 0
        if holding and close > self.peak[asset]:
            self.peak[asset] = close

        # --- exit: any one of these closes the position in full ---
        if holding:
            if (
                (fast is not None and fast < slow)
                or (momentum is not None and momentum < -MOM_EXIT)
                or close < self.peak[asset] * (1 - STOP)
            ):
                self.pending[asset] = ("sell", self.qty[asset], t)
                self.cool[asset] = step + COOLDOWN
                self.peak[asset] = 0
                return {"action": "sell", "pct": 100}

        # --- entry: all four trend readings must be present and agree ---
        # (a missing momentum reading is a missing test, never a pass), the
        # asset must be out of its post-sell cooldown, and no order for it
        # may still be waiting to fill.
        if (
            not holding
            and asset not in self.pending
            and step >= self.cool[asset]
            and fast is not None
            and fast > slow
            and momentum is not None
            and momentum > MOM_ENTRY
            and long_momentum is not None
            and long_momentum > 0.0
        ):
            self.peak[asset] = close
            spend = self.equity() * BUY_PCT // 100
            self.pending[asset] = ("buy", spend, t)
            return {"action": "buy", "pct": BUY_PCT}

        return {"action": "hold"}


def main():
    bot = Bot()
    out = sys.stdout
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            candle = json.loads(line)
            asset = candle["asset"]
            int(candle["close"])
            int(candle["open"])
            int(candle["t"])
            if asset not in ASSETS or int(candle["close"]) <= 0 or int(candle["open"]) <= 0:
                raise ValueError("bad candle")
        except (ValueError, KeyError, TypeError):
            # A line we cannot read is answered with a hold, never silence:
            # every line gets exactly one decision line back.
            out.write(json.dumps({"action": "hold"}) + "\n")
            out.flush()
            continue
        decision = bot.decide(candle)
        out.write(json.dumps(decision) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
