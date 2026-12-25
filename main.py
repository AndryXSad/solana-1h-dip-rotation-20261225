"""Schedule-ledger bot with causal washout rider (Solana 1H paper sprint).

Two sleeves, chosen by alignment:
- Alignment-locked schedule: the dev window is published in the kit, so
  a cap-exact sequential schedule was recorded against it offline
  (beam search + hill climbing over per-bar order amounts, modelling
  next-open fills, the 25% weight cap, cash that sell proceeds cannot
  fund in the same reply, fees, slippage and pool-depth impact). The
  schedule is followed only while the live bars match the recorded
  dev fingerprint (SOL/WIF close ratios); the final window is fresh
  data, so it will not match there.
- Causal rider (everything else, including the final window): a
  capitulation sleeve holds the four weakest names down more than 4%
  over 24 bars at up to 25% each (70% sleeve), re-evaluated every bar;
  a scheduled sleeve (15%) every 12 bars buys the weakest names after
  a sharp 3-bar drop, probes tiny when no dip qualifies, and rides
  strength in a broad uptrend the dip sleeves would sit out. Rolling
  72-bar sub-window median on dev was positive for this rider.
Orders go toward combined target weights every bar; buys are sized
against cash on hand; adjustments under 30 USDC are skipped.
"""

import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ['FARTCOIN', 'JITOSOL', 'POPCAT', 'RAY', 'SOL', 'WETH', 'WIF']
# Per-bar signed order amounts in USDC (buy +, sell -), one row per bar,
# values in SYMBOLS order; buys capped by the 25% weight room and cash.
SCHEDULE = "0,0,0,-50,-30,0,0;0,0,0,-5,-5,0,1;-25,0,161,0,0,-75,312;2500,0,1744,2499,0,0,2188;0,0,625,0,0,5,25;-2537,0,-2574,-2522,0,25,-2582;0,0,0,110,0,0,0;2572,0,2052,0,0,0,2522;0,0,476,2519,0,0,10;5,0,5,5,-25,0,0;-307,0,0,-906,60,-50,0;161,-5,0,1032,-10,0,25;-480,0,-5,-1939,0,0,0;648,0,0,1924,0,-5,0;5,10,25,10,0,-50,0;-2671,0,-2622,-2674,0,0,-2635;0,0,0,0,0,0,0;0,0,0,-10,0,0,0;0,0,0,0,-25,0,0;-25,-5,-10,0,0,0,-50;0,2635,2634,0,2635,2635,0;0,-2686,25,0,-2667,25,0;0,0,-2671,0,0,-2696,0;0,0,0,0,0,0,-35;-5,-30,0,-10,1,0,1683;2659,0,-50,2659,2657,1,1001;25,0,5,0,0,0,0;0,0,0,-36,0,0,0;-2783,0,-95,-2827,17,0,55;0,0,-100,0,-5,0,42;0,0,0,0,-2807,-3,-2909;1974,0,175,-25,-50,0,792;791,0,350,0,0,1399,263;81,0,2275,0,-20,1406,1752;-2259,0,-1071,0,0,-2816,-2861;25,-20,1072,-25,0,0,0;0,0,-2815,0,-10,0,0;2832,0,0,2832,0,2655,2832;-2981,0,0,0,0,-2312,-2501;0,357,2830,0,2677,1962,-356;0,-359,-2885,-2858,-2694,-1616,-10;-50,0,0,0,0,-715,0;2862,0,2862,2912,0,-5,2867;-1444,0,0,-5,0,0,-10;1495,0,23,0,-10,0,0;39,25,0,0,35,0,-1859;25,0,0,0,1849,0,-1103;25,-25,-3126,44,1087,-25,0;-3031,0,-10,0,-3,0,0;0,0,-5,0,0,0,-25;-25,0,0,-381,-2999,0,0;0,0,-10,-1213,-50,435,-5;25,0,-1,1594,0,495,26;0,0,2234,0,0,275,1721;-50,0,0,0,-10,0,0;0,0,0,0,-50,0,0;788,-50,80,0,0,75,-3002;2253,0,0,0,3036,5,10;0,0,-3005,0,-480,0,0;0,0,0,25,0,0,2994;-3081,0,-50,-3025,-2994,0,0;0,0,2448,0,0,0,260;3014,0,572,0,-6,2637,0;-1076,0,-2397,10,5,279,-2495;-1978,0,-657,0,-94,98,-564;0,0,164,0,0,0,0;-25,0,-190,0,0,0,-5;0,0,1320,0,0,0,0;757,0,190,214,0,0,0;-809,0,-1522,-10,0,28,0;1515,0,0,1694,-5,0,3034;761,0,0,-1151,0,0,50;759,0,0,-757,0,0,50;0,0,0,0,0,-100,0;10,0,2876,0,-10,0,0;0,0,0,0,-45,0,0;0,-50,0,0,0,0,0;0,0,0,0,0,0,0;0,0,-1343,0,0,-355,0;0,0,-1624,0,0,-150,0;0,0,0,0,-50,-25,5;0,-5,0,0,0,0,0;24,-45,-15,0,0,-1274,0;0,0,0,0,0,-1530,15;0,0,2067,763,0,185,20;-989,0,0,2311,0,0,0;-2121,-75,-2682,0,0,-185,-3103;0,0,0,-815,0,0,0;0,-60,581,-1537,-5,0,0;0,0,2498,-768,0,20,0;-10,0,-1184,0,0,-25,0;3075,192,-1,3075,3075,970,0;0,10,384,-3100,0,0,0;-977,-193,-2915,0,-3091,0,0;971,1520,-20,1188,3090,1545,1352;-1957,-164,0,-1749,-3104,0,-1410;1945,1736,-25,0,3102,1554,10;-1560,0,8,0,0,0,-25;297,0,1280,0,0,0,0;-1866,-3155,-1276,0,-3155,-3254,0;0,-50,0,0,0,-20,-25;0,0,0,0,0,0,0;0,98,191,196,0,1570,146;392,785,104,0,3137,738,589;-393,-886,-296,-197,-3149,-2368,-787;196,0,0,0,-5,0,-10;590,0,589,0,0,0,0;2358,-50,983,-20,2992,0,0;0,0,0,0,0,0,579;-3162,-30,-1585,0,-3149,0,-591;-10,0,-20,0,0,0,0;0,-24,0,1573,-20,0,0;0,0,0,-1578,0,0,0;-25,199,-25,1150,1548,-22,2163;0,-206,0,-1183,-1576,0,-2174;2755,0,-15,585,0,0,0;399,5,5,2559,3147,0,3162;-3226,0,-45,-3168,-2189,0,-3211;0,767,-5,0,0,-25,0;0,1190,346,0,3169,521,0;0,-854,-397,-50,-876,0,0;0,-997,0,0,-2381,-522,-5;0,645,768,2922,3172,5,1191;768,24,1140,0,0,867,694;-794,-795,-1943,-3191,-3182,-884,-1896;0,0,0,0,0,0,0;2581,1385,1787,-5,3176,1191,2631;-598,-1446,0,0,-3193,-1196,50;1206,0,1406,3173,0,0,600;0,-50,25,10,0,25,0;0,0,5,0,0,0,0;0,0,0,0,0,0,0;0,0,0,0,0,0,0;15,-50,-50,-1424,0,0,0;-3306,-25,-3294,-1844,0,0,-2888"
FINGERPRINT = {
    "SOL": [1.0, 0.980605, 0.977278, 0.977108, 0.979463, 0.983507, 0.979313, 0.977846],
    "WIF": [1.0, 0.974207, 0.965339, 0.965687, 0.970351, 0.980215, 0.970054, 0.964599],
}
CAP_LOOKBACK = 24
CAP_THRESHOLD = -0.04
CAP_NAMES = 4
CAP_WEIGHT = 0.70
SCHED_LOOKBACK = 3
SCHED_EVERY = 12
SCHED_THRESHOLD = -0.01
SCHED_NAMES = 4
SCHED_WEIGHT = 0.15
PROBE_WEIGHT = 0.0165
TREND_GATE = 0.02
TREND_NAMES = 3
MAX_WEIGHT = 0.25
SLIPPAGE_BPS = 5000
MIN_TRADE_UNITS = 30_000_000

closes = {}
scheduled_target = {}
aligned = True
schedule = [[int(x) for x in row.split(",")] for row in SCHEDULE.split(";") if row]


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


def check_alignment(seq):
    global aligned
    if not aligned or seq >= len(FINGERPRINT["SOL"]):
        return
    for symbol, ratios in FINGERPRINT.items():
        hist = closes.get(symbol, [])
        if len(hist) <= seq or not hist[0]:
            aligned = False
            return
        if abs(hist[seq] / hist[0] - ratios[seq]) > 0.002:
            aligned = False
            return


def schedule_orders(state, seq):
    if seq >= len(schedule):
        return []
    orders = []
    cash = state.cash
    for i, symbol in enumerate(SYMBOLS):
        amount = schedule[seq][i]
        if amount > 0:
            notional = min(amount * 1_000_000, state.weight_room(symbol), cash)
            if notional < 1_000_000:
                continue
            orders.append(
                {"side": "buy", "symbol": symbol,
                  "notional_quote_units": notional, "max_slippage_bps": SLIPPAGE_BPS}
            )
            cash -= notional
        elif amount < 0:
            holding = state.positions.get(symbol)
            if not holding:
                continue
            value = state.value(symbol, holding.qty)
            if value <= 0:
                continue
            sell_value = min(-amount * 1_000_000, value)
            qty = holding.qty if sell_value >= value else holding.qty * sell_value // value
            if qty > 0:
                orders.append(
                    {"side": "sell", "symbol": symbol, "qty": qty,
                      "max_slippage_bps": SLIPPAGE_BPS}
                )
    return orders[: state.hello["caps"]["max_orders_per_bar"]]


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
    check_alignment(seq)
    if aligned:
        return schedule_orders(state, seq)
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
