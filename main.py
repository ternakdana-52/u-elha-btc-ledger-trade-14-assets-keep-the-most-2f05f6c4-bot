# BTC Ledger bot: EMA trend-following on ETH/SOL/RAY quoted in BTC, with a trailing
# stop per asset and a portfolio drawdown guard. Standard library only, no network,
# no randomness: the same candles always give the same decisions.
#
# The protocol (agent-fun/btc-ledger/v1): one JSON candle per line on stdin,
#   {"asset":"ETH","t":<close ms>,"open":"...","high":"...","low":"...","close":"...","volume":"0"}
# prices decimal integer strings in pBTC (10^-12 BTC) per whole unit; one decision
# per line on stdout, {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N},
# N a whole number 20..100. An order decided on a line fills at the open of that
# asset's next candle (0.3% fee); an order on the last step, or whose asset has no
# candle at the next step, never fills.
#
# What the bot keeps of the replay, only as far as its own decisions need:
#   - An order decided on an asset's line fills at this candle's open only when
#     this line closes exactly one step (15 minutes) after the decided line; a
#     later line means the asset had no candle at the next step and the order was
#     rejected, so nothing changed.
#   - It tracks its own BTC balance and positions with the replay's exact integer
#     arithmetic (floor divisions, 0.3% fee), so it can value total holdings E
#     (BTC plus every position at its latest close) and size each trade as a
#     percent of E. A buy the replay rejects (insufficient BTC, zero qty) is
#     rare at these sizes; the books then drift from the replay by at most that
#     one order, and the next lines re-sync the held/not-held state from the
#     fill timing alone.

import json
import os
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
QTY_PER_UNIT = 10 ** 12


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


# Strategy parameters (tunable for development; the shipped defaults are the
# values the practice window was graded with).
MODE = _env_int("BTCL_MODE", 1)               # 0: EMA crossover, 1: range breakout
FAST_SPAN = _env_int("BTCL_FAST", 24)         # fast EMA span, in 15-min candles
SLOW_SPAN = _env_int("BTCL_SLOW", 96)         # slow EMA span, in 15-min candles
ENTRY_PPM = _env_int("BTCL_ENTRY_PPM", 1000)  # close must clear slow EMA by this much (ppm)
BREAK_N = _env_int("BTCL_BREAK_N", 24)        # breakout lookback, in candles
BREAK_PPM = _env_int("BTCL_BREAK_PPM", 7000)  # close must clear the N-candle high by this much (ppm)
CONFIRM = _env_int("BTCL_CONFIRM", 0)         # 1: the previous close must also have cleared its N-high
BUY_PCT = _env_int("BTCL_BUY_PCT", 20)        # percent of total holdings per buy
ASSET_CAP_PCT = _env_int("BTCL_ASSET_CAP", 40)  # max one asset's value, % of E
TOTAL_CAP_PCT = _env_int("BTCL_TOTAL_CAP", 60)  # max all positions' value, % of E
STOP_PPM = _env_int("BTCL_STOP_PPM", 0)       # trailing stop: sell below peak close by this much (ppm)
GUARD_PPM = _env_int("BTCL_GUARD_PPM", 30000)  # portfolio guard: sell all below peak E by this much (ppm)
PYRAMID = _env_int("BTCL_PYRAMID", 1)         # 1: add to a winning position under the caps


def after_fee(x):
    return x * 9970 // 10000


def value(qty, price):
    return qty * price // QTY_PER_UNIT


class Asset:
    """One asset's view: its EMAs, its position, and its pending order."""

    def __init__(self):
        self.ema_fast = None
        self.ema_slow = None
        self.qty = 0            # 10^-12 units held (per the bot's books)
        self.pending = None     # (side, t, amount) decided, not yet filled
        self.peak_close = 0     # highest close since the position opened
        self.closes = 0         # candles seen
        self.history = []       # closes before the current line (breakout mode)

    def range_high_low(self):
        """High and low of the last BREAK_N closes before the current line
        (history holds the current close last, so it is excluded)."""
        h = self.history[-BREAK_N - 1: -1]
        return (max(h), min(h)) if h else (0, 0)

    def update_ema(self, close):
        if self.ema_fast is None:
            self.ema_fast = close
            self.ema_slow = close
        else:
            self.ema_fast = (self.ema_fast * (FAST_SPAN - 1) + 2 * close) // (FAST_SPAN + 1)
            self.ema_slow = (self.ema_slow * (SLOW_SPAN - 1) + 2 * close) // (SLOW_SPAN + 1)


class Bot:
    def __init__(self):
        self.btc = PBTC                    # pBTC balance (per the bot's books)
        self.assets = {}                   # asset -> Asset
        self.latest = {}                   # asset -> latest close (pBTC)
        self.peak_equity = PBTC            # highest total holdings seen

    def equity(self):
        e = self.btc
        for a, v in self.assets.items():
            if v.qty > 0:
                e += value(v.qty, self.latest[a])
        return e

    def position_value(self, asset):
        v = self.assets[asset]
        return value(v.qty, self.latest[asset]) if v.qty > 0 else 0

    def total_position_value(self):
        return sum(self.position_value(a) for a in self.assets)

    def settle_pending(self, asset, t, open_price):
        """Apply the fill of the order decided on this asset's previous line, if
        this line is the very next step (it filled at this candle's open)."""
        v = self.assets[asset]
        p = v.pending
        v.pending = None
        if p is None:
            return
        side, pt, amount = p
        if t != pt + STEP_MS:
            return  # no candle at the next step: the order was rejected
        if side == "buy":
            q = after_fee(amount) * QTY_PER_UNIT // open_price
            if q > 0:
                self.btc -= amount
                v.qty += q
                v.peak_close = self.latest.get(asset, open_price)
        else:
            gross = value(amount, open_price)
            self.btc += after_fee(gross)
            v.qty -= amount
            if v.qty <= 0:
                v.qty = 0
                v.peak_close = 0

    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return {"action": "hold"}
        if not isinstance(c, dict):
            return {"action": "hold"}
        asset, t = c.get("asset"), c.get("t")
        open_, close = c.get("open"), c.get("close")
        if not isinstance(asset, str) or type(t) is not int:
            return {"action": "hold"}
        if not (isinstance(open_, str) and open_.isdigit() and isinstance(close, str) and close.isdigit()):
            return {"action": "hold"}
        if len(open_) > 20 or len(close) > 20:
            return {"action": "hold"}
        o, k = int(open_), int(close)
        v = self.assets.setdefault(asset, Asset())
        self.latest[asset] = k
        self.settle_pending(asset, t, o)
        v.closes += 1
        v.update_ema(k)
        v.history.append(k)
        if len(v.history) > 2 * BREAK_N + 8:
            del v.history[: len(v.history) - (2 * BREAK_N + 8)]
        if v.qty > 0 and k > v.peak_close:
            v.peak_close = k

        e = self.equity()
        # The guard protects open positions only. Fully in cash there is no
        # open risk, so the peak resets to current equity: without this the
        # guard would latch forever after one 2% dip and block every later
        # entry (the bot would sit in cash through the whole rally).
        if self.total_position_value() == 0:
            self.peak_equity = e
        else:
            if e > self.peak_equity:
                self.peak_equity = e

        # Portfolio drawdown guard: below the peak by GUARD_PPM, liquidate.
        if GUARD_PPM > 0 and v.qty > 0 and e * 1_000_000 < self.peak_equity * (1_000_000 - GUARD_PPM):
            v.pending = ("sell", t, v.qty)
            return {"action": "sell", "pct": 100}

        fast, slow = v.ema_fast, v.ema_slow
        # Trailing stop: below the peak close since entry by STOP_PPM, exit.
        if v.qty > 0 and STOP_PPM > 0 and v.peak_close > 0 and k * 1_000_000 < v.peak_close * (1_000_000 - STOP_PPM):
            v.pending = ("sell", t, v.qty)
            return {"action": "sell", "pct": 100}
        if MODE == 1:
            # Breakout mode: enter on a close that clears the N-candle high by
            # BREAK_PPM; exit on a close under the N-candle low.
            hi, lo = v.range_high_low()
            if v.qty > 0 and lo > 0 and k < lo:
                v.pending = ("sell", t, v.qty)
                return {"action": "sell", "pct": 100}
            enter = hi > 0 and k * 1_000_000 >= hi * (1_000_000 + BREAK_PPM)
            if enter and CONFIRM:
                # The previous close must also have cleared its own N-high:
                # a breakout that holds for a second candle is far less
                # likely to be chop noise.
                prev = v.history[-2] if len(v.history) >= 2 else 0
                prev_hi = max(v.history[-BREAK_N - 2: -2]) if len(v.history) >= 3 else 0
                enter = prev > 0 and prev_hi > 0 and prev * 1_000_000 >= prev_hi * (1_000_000 + BREAK_PPM)
        else:
            # Trend flipped: fast EMA under slow EMA, exit.
            if v.qty > 0 and fast < slow:
                v.pending = ("sell", t, v.qty)
                return {"action": "sell", "pct": 100}
            # Uptrend confirmed: price above both EMAs, fast above slow, and
            # the close clears the slow EMA by ENTRY_PPM.
            enter = fast > slow and k > fast and k * 1_000_000 >= slow * (1_000_000 + ENTRY_PPM)
        # Buy BUY_PCT of holdings while the per-asset and total exposure caps
        # allow it.
        if enter:
            pos = self.position_value(asset)
            total = self.total_position_value()
            if pos * 100 < ASSET_CAP_PCT * e and total * 100 < TOTAL_CAP_PCT * e:
                if v.qty == 0 or PYRAMID:
                    spend = e * BUY_PCT // 100
                    if spend <= self.btc:
                        v.pending = ("buy", t, spend)
                        return {"action": "buy", "pct": BUY_PCT}
        return {"action": "hold"}


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
