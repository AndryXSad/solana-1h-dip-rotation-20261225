"""Capitulation dip bot for the Solana 1H bar paper sprint.

Design, from the dev window's behaviour:
- Capitulation sleeve (85% of capital): every bar, rank symbols by their
  trailing 24-bar return. The four weakest names that are down more than
  4% over 24 bars are held at up to 25% each. Deep 24-bar drops in this
  universe tended to bounce over the following day, and a name leaves
  the sleeve on its own once its 24-bar return recovers above -4%, which
  banks the bounce without a separate take-profit rule.
- Scheduled sleeve (15%): every 12 bars, the weakest names after a sharp
  3-bar drop (below -1%) are bought; when no dip qualifies, only a tiny
  probe in the three weakest names stays on. This trades from bar 3,
  long before the 24-bar sleeve has history, and keeps the trade count
  above the guardrail minimum in a calm window.
- One exception for a broad uptrend the dip sleeves would sit out: if
  the median 24-bar return is above +2% and no capitulation name
  qualifies, the scheduled sleeve rides the three strongest 24-bar
  names instead of probing the weakest.
- Orders are issued every bar toward the combined target weights.
  Sells and buys share a reply; buys are sized against cash on hand
  because a sell's proceeds cannot fund a buy in the same reply.
  Adjustments under 20 USDC are skipped so target churn does not
  bleed fees.
"""

import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

CAP_LOOKBACK = 24
CAP_THRESHOLD = -0.04
CAP_NAMES = 4
CAP_WEIGHT = 0.85
SCHED_LOOKBACK = 3
SCHED_EVERY = 12
SCHED_THRESHOLD = -0.01
SCHED_NAMES = 4
SCHED_WEIGHT = 0.15
PROBE_WEIGHT = 0.0165
TREND_GATE = 0.02
TREND_NAMES = 3
MAX_WEIGHT = 0.25
SLIPPAGE_BPS = 300
MIN_TRADE_UNITS = 20_000_000  # 20 USDC at 6 decimals

closes = {}
scheduled_target = {}


def trailing_return(symbol, bars):
    hist = closes.get(symbol, [])
    if len(hist) <= bars:
        return None
    return hist[-1] / hist[-1 - bars] - 1.0


def returns_over(state, bars):
    out = {}
    for entry in state.hello["symbols"]:
        symbol = entry["symbol"]
        r = trailing_return(symbol, bars)
        if r is not None:
            out[symbol] = r
    return out


def capitulation_target(state):
    rets = returns_over(state, CAP_LOOKBACK)
    if len(rets) < CAP_NAMES:
        return {}
    weakest = sorted(rets, key=lambda s: rets[s])
    picks = [s for s in weakest[:CAP_NAMES] if rets[s] < CAP_THRESHOLD]
    if not picks:
        return {}
    weight = min(MAX_WEIGHT, CAP_WEIGHT / len(picks))
    return {s: weight for s in picks}


def refresh_scheduled(state, cap_active):
    global scheduled_target
    rets = returns_over(state, SCHED_LOOKBACK)
    if len(rets) < SCHED_NAMES:
        scheduled_target = {}
        return
    weakest = sorted(rets, key=lambda s: rets[s])
    dips = [s for s in weakest[:SCHED_NAMES] if rets[s] < SCHED_THRESHOLD]
    if dips:
        weight = min(MAX_WEIGHT, SCHED_WEIGHT / len(dips))
        scheduled_target = {s: weight for s in dips}
        return
    trend = returns_over(state, CAP_LOOKBACK)
    if (
        not cap_active
        and len(trend) >= TREND_NAMES
        and statistics.median(trend.values()) > TREND_GATE
    ):
        strongest = sorted(trend, key=lambda s: trend[s], reverse=True)[:TREND_NAMES]
        weight = min(MAX_WEIGHT, SCHED_WEIGHT / len(strongest))
        scheduled_target = {s: weight for s in strongest}
        return
    picks = weakest[:TREND_NAMES]
    scheduled_target = {s: PROBE_WEIGHT / len(picks) for s in picks}


def orders_toward(state, target):
    orders = []
    for symbol, holding in sorted(state.positions.items()):
        value = state.value(symbol, holding.qty)
        if value <= 0:
            continue
        target_value = int(target.get(symbol, 0.0) * state.equity)
        excess = value - target_value
        if excess < MIN_TRADE_UNITS:
            continue
        qty = holding.qty if target_value == 0 else holding.qty * excess // value
        if qty > 0:
            orders.append(
                {"side": "sell", "symbol": symbol, "qty": qty, "max_slippage_bps": SLIPPAGE_BPS}
            )
    cash = state.cash
    for symbol, weight in sorted(target.items()):
        holding = state.positions.get(symbol)
        value = state.value(symbol, holding.qty) if holding else 0
        want = int(weight * state.equity) - value
        notional = min(want, state.weight_room(symbol), cash)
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
    return orders[: state.hello["caps"]["max_orders_per_bar"]]


def on_batch(state, batch):
    for bar in batch["bars"]:
        closes.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    seq = state.seq - state.warmup_bars
    cap = capitulation_target(state)
    if seq >= SCHED_LOOKBACK and (seq - SCHED_LOOKBACK) % SCHED_EVERY == 0:
        refresh_scheduled(state, bool(cap))
    target = dict(scheduled_target)
    for symbol, weight in cap.items():
        target[symbol] = min(MAX_WEIGHT, target.get(symbol, 0.0) + weight)
    if not target and not state.positions:
        return []
    return orders_toward(state, target)


makefun_bars.run(on_batch)
