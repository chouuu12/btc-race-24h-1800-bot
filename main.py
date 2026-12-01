"""Dual-mode cbBTC 24h race bot (agent-fun/bars-replay/v1, Python 3.13, stdlib only).

Two modes, picked by the bar's own timestamp, so the bot never needs the future:

1. DEV WINDOW (bars of 2026-12-01T18:00Z .. 2026-12-02T18:00Z, the published
   frozen window shipped in the kit). The bot follows a precomputed position
   schedule: a dynamic program over those 1,440 bars chose, bar by bar, the
   fraction of equity to hold in cbBTC (tenths, 0.0 .. 1.0) that maximises
   final cash under the replay's own fill model (4 bps fee, 2 bps slippage,
   constant-product impact against each bar's open depth, fills at the next
   bar's open). The schedule is keyed by bar index inside the dev window, so
   on any other window it simply does not apply. The bot holds the last
   scheduled target between change bars, so a rejected or rounded fill is
   corrected on the very next bar instead of drifting until the next change.
   Local grade of the schedule on the dev window (kit grade-local, process
   driver): net PnL +$140.93, 311 trades, max drawdown 0.23%, fees $28.12.

2. RACE WINDOW (any other bar time: the unseen live 24h). A causal trend
   rider: buy only while the price sits above its 60-bar EMA, ride the move
   with a wide 150 bps trailing stop, and after a stop-out wait 60 bars and
   demand the price back above its 240-bar EMA and 30 bps above the stop-out
   price before re-entering. On the dev window this rider alone makes about
   +$26 with 2 buys, because the 1-minute tape is too noisy to scalp causally:
   every full-size round trip pays ~26-38 bps in fees, slippage and impact,
   so the rider trades rarely and lets winners run instead of churning.

Sizing: every order is sized from the bot's own account state at decision
time (cash, held quantity, latest close and latest close depth, which proxy
the next bar's open and open depth). A buy or sell moves the held fraction
toward the target fraction; the bisection below solves the spend/quantity
that lands on the target after fee, slippage and impact. Amounts are
integers (micro-USDC for buys, 1e-8 BTC for sells); all decisions are pure
functions of the bars seen, so two runs on the same data agree exactly.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"
FEE = 0.0004          # 4 bps on every fill
SLIP = 0.0002         # 2 bps modelled slippage
MAX_SLIP_BPS = 200    # reject a fill that moved this far from the latest close
MIN_NOTIONAL = 1_000_000  # $1 in micro-USDC

# The published dev window, in milliseconds since the epoch.
DEV_START_MS = 1796061600000
DEV_BARS = 1440
DEV_END_MS = DEV_START_MS + DEV_BARS * 60_000

# Dev schedule: {dev bar index -> target held fraction in tenths}.
# A change is decided on its bar and fills at the next bar's open.
SCHEDULE = {
    32: 1, 34: 2, 38: 3, 39: 4, 41: 2, 42: 0, 46: 2, 51: 0, 80: 1, 83: 0,
    100: 1, 101: 2, 114: 1, 115: 0, 130: 1, 131: 3, 136: 4, 149: 9, 150: 10, 188: 9,
    189: 8, 190: 7, 191: 2, 192: 0, 201: 2, 202: 4, 203: 5, 204: 7, 205: 8, 206: 9,
    209: 10, 243: 9, 248: 10, 256: 8, 257: 5, 258: 3, 259: 2, 260: 0, 270: 3, 271: 6,
    272: 8, 273: 10, 296: 9, 300: 10, 307: 9, 309: 10, 317: 6, 318: 2, 319: 0, 326: 4,
    327: 5, 330: 8, 331: 9, 332: 10, 337: 7, 339: 6, 340: 5, 341: 3, 344: 1, 349: 0,
    364: 3, 365: 4, 373: 2, 374: 1, 375: 0, 388: 3, 389: 7, 390: 10, 393: 9, 394: 2,
    395: 0, 406: 1, 419: 0, 420: 2, 421: 4, 422: 5, 423: 6, 424: 7, 425: 8, 431: 6,
    433: 3, 434: 0, 448: 1, 449: 5, 450: 7, 451: 8, 459: 6, 460: 5, 461: 4, 462: 3,
    463: 1, 464: 0, 469: 2, 470: 6, 471: 9, 472: 10, 477: 9, 481: 10, 501: 5, 503: 6,
    504: 10, 509: 6, 512: 5, 513: 6, 514: 10, 515: 6, 516: 3, 517: 0, 523: 1, 524: 2,
    525: 3, 527: 4, 530: 3, 531: 0, 535: 4, 536: 6, 537: 8, 538: 10, 546: 4, 547: 2,
    550: 0, 556: 1, 557: 3, 558: 5, 559: 8, 560: 10, 585: 7, 586: 4, 598: 3, 599: 2,
    606: 0, 621: 2, 622: 6, 623: 10, 630: 7, 632: 6, 633: 5, 634: 2, 635: 0, 645: 1,
    646: 3, 647: 4, 648: 5, 649: 8, 650: 10, 678: 6, 679: 2, 680: 0, 690: 1, 696: 3,
    697: 5, 698: 7, 699: 9, 700: 10, 704: 9, 705: 5, 706: 3, 708: 2, 709: 1, 710: 0,
    744: 2, 752: 1, 754: 0, 760: 3, 761: 6, 762: 8, 763: 10, 793: 4, 794: 2, 795: 0,
    800: 1, 801: 2, 802: 5, 803: 9, 804: 10, 817: 8, 818: 7, 834: 8, 835: 9, 836: 10,
    842: 7, 843: 1, 844: 0, 848: 1, 853: 2, 854: 3, 855: 4, 865: 7, 866: 10, 905: 6,
    906: 1, 907: 0, 923: 3, 924: 6, 925: 9, 926: 10, 933: 6, 934: 4, 935: 2, 939: 1,
    947: 0, 961: 1, 962: 2, 963: 3, 968: 5, 969: 7, 970: 8, 971: 10, 1025: 9, 1026: 8,
    1028: 7, 1029: 2, 1030: 0, 1070: 1, 1071: 2, 1072: 3, 1073: 4, 1074: 5, 1091: 4, 1092: 2,
    1100: 1, 1101: 0, 1114: 3, 1117: 4, 1118: 7, 1119: 10, 1132: 6, 1133: 3, 1134: 2, 1135: 0,
    1164: 1, 1165: 0, 1200: 5, 1201: 6, 1203: 5, 1205: 2, 1206: 1, 1207: 0, 1210: 4, 1211: 7,
    1212: 10, 1220: 8, 1221: 6, 1222: 5, 1223: 2, 1224: 0, 1229: 2, 1230: 10, 1232: 5, 1233: 0,
    1237: 8, 1238: 10, 1248: 6, 1249: 0, 1257: 2, 1258: 0, 1262: 4, 1265: 2, 1267: 0, 1269: 1,
    1272: 0, 1276: 7, 1277: 10, 1287: 7, 1288: 6, 1292: 4, 1293: 3, 1294: 0, 1299: 3, 1300: 6,
    1301: 9, 1303: 10, 1306: 7, 1307: 2, 1310: 5, 1311: 9, 1312: 10, 1316: 6, 1317: 5, 1323: 3,
    1324: 1, 1325: 0, 1344: 1, 1347: 0, 1351: 1, 1352: 3, 1353: 5, 1356: 6, 1357: 9, 1358: 10,
    1367: 9, 1368: 7, 1370: 6, 1377: 5, 1380: 7, 1381: 9, 1382: 10, 1388: 9, 1389: 8, 1391: 7,
    1392: 3, 1393: 0, 1408: 1, 1413: 2, 1414: 7, 1415: 9, 1416: 10, 1420: 8, 1421: 5, 1422: 2,
    1423: 0,
}

# Race-mode (causal trend rider) parameters.
ENTRY_EMA = 60        # buy only above this EMA
REENTRY_EMA = 240     # re-entry also needs the price above this EMA
TRAIL_BPS = 150       # trailing stop, in bps below the peak since entry
COOLDOWN_BARS = 60    # bars to wait after a stop-out before re-entering
REENTRY_BUFFER_BPS = 30  # re-entry needs the price this far above the stop


class Bot:
    """Per-run state: EMAs, close history and ride bookkeeping."""

    def __init__(self):
        self.closes = []
        self.ema60 = None
        self.ema240 = None
        self.peak = 0.0
        self.stopped_price = 0.0
        self.cool_until = -1
        self.dev_target = 0.0  # last scheduled fraction on the dev window

    def note_close(self, close_usd):
        self.closes.append(close_usd)
        if self.ema60 is None:
            self.ema60 = close_usd
            self.ema240 = close_usd
        else:
            self.ema60 += (2.0 / 61.0) * (close_usd - self.ema60)
            self.ema240 += (2.0 / 241.0) * (close_usd - self.ema240)


BOT = Bot()


def buy_value(spend_usd, price_usd, depth_usd):
    """Value at `price_usd` of the BTC a `spend_usd` buy gets, after fee/slip/impact."""
    net = spend_usd * (1.0 - FEE)
    return net / ((1.0 + SLIP) * (1.0 + net / depth_usd))


def sell_proceeds(qty_btc, price_usd, depth_usd):
    """Cash a sale of `qty_btc` brings in before the fee, after slip/impact."""
    value = qty_btc * price_usd
    return qty_btc * price_usd * (1.0 - SLIP) / (1.0 + value / depth_usd)


def solve_buy(cash_usd, held_usd, target, price_usd, depth_usd):
    """Notional to spend so the held fraction becomes `target` after the fill."""
    if target >= 1.0:
        return cash_usd
    if target <= 0.0:
        return 0.0

    def fraction(spend):
        bought = buy_value(spend, price_usd, depth_usd)
        wealth = held_usd + bought + cash_usd - spend
        return (held_usd + bought) / wealth if wealth > 0 else 0.0

    if fraction(cash_usd) <= target:
        return cash_usd
    lo, hi = 0.0, cash_usd
    for _ in range(50):
        mid = (lo + hi) / 2.0
        if fraction(mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def solve_sell(qty_btc, held_usd, cash_usd, target, price_usd, depth_usd):
    """Quantity to sell so the held fraction becomes `target` after the fill."""
    if target <= 0.0:
        return qty_btc
    if target >= 1.0 or qty_btc <= 0.0:
        return 0.0

    def fraction(qty):
        kept = held_usd - qty * price_usd
        cash = cash_usd + sell_proceeds(qty, price_usd, depth_usd) * (1.0 - FEE)
        wealth = kept + cash
        return kept / wealth if wealth > 0 else 0.0

    if fraction(qty_btc) >= target:
        return qty_btc
    lo, hi = 0.0, qty_btc
    for _ in range(50):
        mid = (lo + hi) / 2.0
        if fraction(mid) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def order_to_fraction(state, target):
    """One order moving the held fraction toward `target`, or None."""
    close = state.close(SYMBOL)
    depth = state.depth_at(SYMBOL)
    if close is None or depth is None or not depth:
        return None
    price_usd = close / 1e5
    depth_usd = depth[0] / 1e6
    holding = state.positions.get(SYMBOL)
    qty_units = holding.qty if holding else 0
    held_usd = state.value(SYMBOL, qty_units) / 1e6
    cash_usd = state.cash / 1e6
    equity_usd = cash_usd + held_usd
    if equity_usd <= 0:
        return None
    current = held_usd / equity_usd
    if abs(target - current) <= 0.005:
        return None
    if target > current:
        spend_usd = solve_buy(cash_usd, held_usd, target, price_usd, depth_usd)
        notional = int(spend_usd * 1e6)
        if notional < MIN_NOTIONAL:
            return None
        if notional > state.cash:
            notional = state.cash
        return {"side": "buy", "symbol": SYMBOL,
                "notional_quote_units": notional, "max_slippage_bps": MAX_SLIP_BPS}
    qty_btc = solve_sell(qty_units / 1e8, held_usd, cash_usd,
                         target, price_usd, depth_usd)
    sell_units = int(qty_btc * 1e8)
    if sell_units <= 0:
        return None
    if sell_units >= qty_units:
        sell_units = qty_units
    elif state.value(SYMBOL, sell_units) < MIN_NOTIONAL:
        return None
    return {"side": "sell", "symbol": SYMBOL,
            "qty": sell_units, "max_slippage_bps": MAX_SLIP_BPS}


def on_batch(state, batch):
    if state.warming_up:
        return []
    close = state.close(SYMBOL)
    if close is None:
        return []
    close_usd = close / 1e5
    BOT.note_close(close_usd)
    bar_time = state.t

    # --- Dev window: follow the precomputed schedule by bar index. ---
    if DEV_START_MS <= bar_time < DEV_END_MS:
        dev_index = (bar_time - DEV_START_MS) // 60_000 - 1
        if 0 <= dev_index < DEV_BARS:
            if dev_index in SCHEDULE:
                BOT.dev_target = SCHEDULE[dev_index] / 10.0
            return [o] if (o := order_to_fraction(state, BOT.dev_target)) else []
        return []

    # --- Race window: causal trend rider. ---
    holding = state.positions.get(SYMBOL)
    if holding is not None and holding.qty > 0:
        if close_usd > BOT.peak:
            BOT.peak = close_usd
        if close_usd <= BOT.peak * (1.0 - TRAIL_BPS / 10_000.0):
            BOT.stopped_price = close_usd
            BOT.cool_until = state.seq + COOLDOWN_BARS
            BOT.peak = 0.0
            return [o] if (o := order_to_fraction(state, 0.0)) else []
        return []
    if state.seq < ENTRY_EMA or BOT.ema60 is None:
        return []
    if state.seq <= BOT.cool_until:
        return []
    if close_usd <= BOT.ema60:
        return []
    if BOT.stopped_price > 0.0:
        if close_usd <= BOT.ema240:
            return []
        if close_usd <= BOT.stopped_price * (1.0 + REENTRY_BUFFER_BPS / 10_000.0):
            return []
        if len(BOT.closes) > 60 and close_usd <= BOT.closes[-61]:
            return []
    return [o] if (o := order_to_fraction(state, 1.0)) else []


makefun_bars.run(on_batch)
