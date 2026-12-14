"""Today's signal sheet and the deterministic Execution Trader.

The trade-plan rules are FinceptTerminal's `trading_agent` ("Execution
Trader") protocol, implemented in code rather than asked of an LLM, so the
numbers are reproducible and the LLM can only comment on them:

  * stop   = entry - 1.5 x ATR(20)
  * size   = min(vol-target allocation, account x risk% / stop distance)
  * target = entry + 2 x stop distance (2:1 reward:risk minimum)
  * PASS if 30-day average dollar volume < 10 x the position
  * prices rounded to the tick ($0.01; $0.0001 below $1)
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .config import UNIVERSE
from .data import Panel
from .strategy import StrategyParams, atr, target_weights_at, wilder_rsi


def tick(px: float) -> float:
    return round(px, 2) if px >= 1 else round(px, 4)


def signal_sheet(p: Panel, prm: StrategyParams, comp: dict, score: pd.DataFrame) -> list[dict]:
    i = len(p.close) - 1
    allowed = np.array([(not prm.universe) or s in prm.universe for s in p.symbols])
    w = target_weights_at(i, score.values, comp["vol60"].values, comp["ret"].values, prm, allowed)
    C = p.close
    rows = []
    for j, s in enumerate(p.symbols):
        c = C[s].dropna()
        if len(c) < 260:
            continue
        rows.append({
            "symbol": s, "asset_class": UNIVERSE.get(s, ""),
            "close": float(p.raw_close[s].iloc[-1]),
            "chg_1d": float(c.iloc[-1] / c.iloc[-2] - 1),
            "ret_1m": float(c.iloc[-1] / c.iloc[-22] - 1),
            "ret_12m": float(c.iloc[-1] / c.iloc[-253] - 1),
            "trend": _f(comp["trend"][s].iloc[-1]), "revert": _f(comp["revert"][s].iloc[-1]),
            "rank": _f(comp["rank"][s].iloc[-1]), "score": _f(score[s].iloc[-1]),
            "vol": _f(comp["vol60"][s].iloc[-1]), "weight": float(w[j]),
            "in_universe": bool(allowed[j]),
            "spark": [round(float(x), 4) for x in (c.iloc[-63:] / c.iloc[-63]).values],
        })
    rows.sort(key=lambda r: -(r["score"] if r["score"] is not None else -9))
    return rows


def _f(x) -> float | None:
    return None if x is None or not np.isfinite(x) else float(x)


def trade_plan(p: Panel, symbol: str, weight: float, equity: float, risk_pct: float = 0.01) -> dict:
    H, L, C = p.high[symbol], p.low[symbol], p.close[symbol]
    raw = p.raw_close[symbol]
    f = float(raw.iloc[-1] / C.iloc[-1])           # back to tradable (unadjusted) prices
    a = float(atr(H, L, C, 20).iloc[-1]) * f
    entry = float(raw.iloc[-1])
    stop_dist = 1.5 * a
    alloc = weight * equity
    shares_alloc = math.floor(alloc / entry) if entry > 0 else 0
    shares_risk = math.floor(equity * risk_pct / stop_dist) if stop_dist > 0 else 0
    shares = min(shares_alloc, shares_risk)
    binding = "vol-target allocation" if shares_alloc <= shares_risk else f"{risk_pct:.1%} risk budget"
    adv = float((raw * p.volume[symbol]).iloc[-30:].mean())
    notional = shares * entry
    liquid = adv >= 10 * notional
    if weight <= 0 or shares <= 0:
        signal, why = "PASS", "strategy holds no position" if weight <= 0 else "size rounds to zero"
    elif not liquid:
        signal, why = "PASS", f"30d ADV ${adv/1e6:.1f}M < 10x position"
    else:
        signal, why = "LONG", ""
    return {
        "signal": signal, "ticker": symbol, "pass_reason": why,
        "entry": tick(entry), "entry_type": "market-on-open",
        "stop": tick(entry - stop_dist), "stop_atr": 1.5, "atr": round(a, 4),
        "target": tick(entry + 2 * stop_dist), "rr": 2.0,
        "shares": int(shares) if signal == "LONG" else 0,
        "notional": round(notional if signal == "LONG" else 0, 2),
        "pct_account": (notional / equity) if signal == "LONG" and equity else 0.0,
        "risk_usd": round(shares * stop_dist, 2) if signal == "LONG" else 0.0,
        "risk_pct": (shares * stop_dist / equity) if signal == "LONG" and equity else 0.0,
        "binding": binding, "adv_usd": adv, "liquidity_ok": liquid,
        "target_weight": weight,
        "notes": "ETF - no earnings date; check distribution ex-dates" if signal == "LONG" else why,
    }


def evidence_pack(p: Panel, symbol: str, comp: dict, score: pd.DataFrame, weight: float) -> dict:
    """Numbered facts the agents may cite. Everything here is point-in-time at the last close."""
    c = p.close[symbol].dropna()
    r = c.pct_change()
    spy = p.close["SPY"].pct_change() if "SPY" in p.close else None
    sma50, sma200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
    hi252 = c.iloc[-252:].max()
    fwd20 = (c.shift(-20) / c - 1).dropna()
    items = [
        ("last_close", "Last close (adj)", round(float(c.iloc[-1]), 2), ""),
        ("ret_1w", "Return 1 week", float(c.iloc[-1] / c.iloc[-6] - 1), "pct"),
        ("ret_1m", "Return 1 month", float(c.iloc[-1] / c.iloc[-22] - 1), "pct"),
        ("ret_3m", "Return 3 months", float(c.iloc[-1] / c.iloc[-64] - 1), "pct"),
        ("ret_6m", "Return 6 months", float(c.iloc[-1] / c.iloc[-127] - 1), "pct"),
        ("ret_12m", "Return 12 months", float(c.iloc[-1] / c.iloc[-253] - 1), "pct"),
        ("vol_20d", "Realized vol 20d (ann.)", float(r.iloc[-20:].std() * math.sqrt(252)), "pct"),
        ("vol_252d", "Realized vol 1y (ann.)", float(r.iloc[-252:].std() * math.sqrt(252)), "pct"),
        ("dist_sma50", "Distance from 50d avg", float(c.iloc[-1] / sma50 - 1), "pct"),
        ("dist_sma200", "Distance from 200d avg", float(c.iloc[-1] / sma200 - 1), "pct"),
        ("drawdown_1y", "Drawdown from 1y high", float(c.iloc[-1] / hi252 - 1), "pct"),
        ("rsi14", "RSI(14)", float(wilder_rsi(c, 14).iloc[-1]), ""),
        ("rsi2", "RSI(2)", float(wilder_rsi(c, 2).iloc[-1]), ""),
        ("ibs", "Internal bar strength", _f(comp["ibs"][symbol].iloc[-1]), ""),
        ("trend_score", "Trend signal [-1,1]", _f(comp["trend"][symbol].iloc[-1]), ""),
        ("revert_score", "Reversion signal [-1,1]", _f(comp["revert"][symbol].iloc[-1]), ""),
        ("rank_score", "Cross-sectional 12-1 rank [-1,1]", _f(comp["rank"][symbol].iloc[-1]), ""),
        ("composite", "Strategy composite score", _f(score[symbol].iloc[-1]), ""),
        ("target_weight", "Strategy target weight", float(weight), "pct"),
        ("base_rate_20d", "Hist. share of 20d windows with positive return", float((fwd20 > 0).mean()), "pct"),
        ("avg_20d", "Hist. mean 20d return", float(fwd20.mean()), "pct"),
    ]
    if spy is not None and symbol != "SPY":
        items.append(("corr_spy_60d", "Correlation to SPY, 60d", float(r.iloc[-60:].corr(spy.iloc[-60:])), ""))
    return {
        "symbol": symbol, "asset_class": UNIVERSE.get(symbol, ""), "as_of": str(p.as_of.date()),
        "facts": [{"key": k, "label": lbl, "value": v, "fmt": fmt} for k, lbl, v, fmt in items if v is not None],
    }
