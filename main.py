"""Dip-buy rotation bot for the Solana 1H bar paper sprint.

Design, from the dev window's behaviour:
- Every 12 bars, look at each symbol's trailing 3-bar return. The four
  weakest names that fell more than 1% over those 3 bars get bought with
  most of the capital (90% split evenly, capped at 25% per name): sharp
  3-hour drops in this universe tended to bounce over the next 12 bars.
- When nothing dropped that hard, stay mostly in cash: only a small 10%
  sleeve in the three weakest names, so the bot keeps trading (the
  guardrail wants at least 8 trades) without chasing strength in what
  was, on dev, a falling market.
- One exception: if the median 24-bar return across the universe is
  above +2% (a broad, strong uptrend the dip sleeve would sit out),
  ride the three strongest 24-bar names with 60% instead.
- Rebalances execute in two steps because a sell's proceeds cannot fund
  a buy in the same reply: sells go out on the decision bar, buys on
  the next bar, both filling at the following bar's open.
"""

import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

LOOKBACK = 3
REBALANCE_EVERY = 12
DIP_THRESHOLD = -0.01
DIP_NAMES = 4
DIP_WEIGHT = 0.90
FALLBACK_NAMES = 3
FALLBACK_WEIGHT = 0.10
TREND_LOOKBACK = 24
TREND_GATE = 0.02
TREND_NAMES = 3
TREND_WEIGHT = 0.60
MAX_WEIGHT = 0.25
SLIPPAGE_BPS = 300
MIN_TRADE_UNITS = 5_000_000  # 5 USDC at 6 decimals; dust orders only pay fees

closes = {}
pending_target = None


def trailing_return(symbol, bars):
    hist = closes.get(symbol, [])
    if len(hist) <= bars:
        return None
    return hist[-1] / hist[-1 - bars] - 1.0


def decide_target(state):
    symbols = [s["symbol"] for s in state.hello["symbols"]]
    rets = {}
    for symbol in symbols:
        r = trailing_return(symbol, LOOKBACK)
        if r is not None:
            rets[symbol] = r
    if len(rets) < DIP_NAMES:
        return {}
    weakest = sorted(rets, key=lambda s: rets[s])
    dips = [s for s in weakest[:DIP_NAMES] if rets[s] < DIP_THRESHOLD]
    if dips:
        weight = min(MAX_WEIGHT, DIP_WEIGHT / len(dips))
        return {s: weight for s in dips}
    trend = {}
    for symbol in symbols:
        r = trailing_return(symbol, TREND_LOOKBACK)
        if r is not None:
            trend[symbol] = r
    if len(trend) >= TREND_NAMES and statistics.median(trend.values()) > TREND_GATE:
        strongest = sorted(trend, key=lambda s: trend[s], reverse=True)[:TREND_NAMES]
        weight = min(MAX_WEIGHT, TREND_WEIGHT / len(strongest))
        return {s: weight for s in strongest}
    picks = weakest[:FALLBACK_NAMES]
    weight = FALLBACK_WEIGHT / len(picks)
    return {s: weight for s in picks}


def sell_orders(state, target):
    orders = []
    for symbol, holding in sorted(state.positions.items()):
        value = state.value(symbol, holding.qty)
        if value <= 0:
            continue
        target_value = int(target.get(symbol, 0.0) * state.equity)
        excess = value - target_value
        if excess < MIN_TRADE_UNITS and target_value > 0:
            continue
        if excess <= 0:
            continue
        qty = holding.qty if target_value == 0 else holding.qty * excess // value
        if qty > 0:
            orders.append(
                {"side": "sell", "symbol": symbol, "qty": qty, "max_slippage_bps": SLIPPAGE_BPS}
            )
    return orders


def buy_orders(state, target):
    orders = []
    cash = state.cash
    for symbol, weight in sorted(target.items()):
        holding = state.positions.get(symbol)
        value = state.value(symbol, holding.qty) if holding else 0
        want = int(weight * state.equity) - value
        room = state.weight_room(symbol)
        notional = min(want, room, cash)
        if notional < MIN_TRADE_UNITS:
            continue
        orders.append(
            {
                "side": "buy",
                "symbol": symbol,
                "notional_quote_units": notional,
                "max_slippage_bps": SLIPPAGE_BPS,
            }
        )
        cash -= notional
    return orders


def on_batch(state, batch):
    global pending_target
    for bar in batch["bars"]:
        closes.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    seq = state.seq - state.warmup_bars
    if pending_target is not None:
        target = pending_target
        pending_target = None
        return buy_orders(state, target)
    if seq >= LOOKBACK and (seq - LOOKBACK) % REBALANCE_EVERY == 0:
        target = decide_target(state)
        pending_target = target
        return sell_orders(state, target)
    return []


makefun_bars.run(on_batch)
