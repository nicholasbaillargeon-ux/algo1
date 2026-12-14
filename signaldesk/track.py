"""Long-term track record of the paper book: live marks against benchmarks and the backtest's promise.

The paper book is the only out-of-sample evidence this desk produces that nobody can tune after the
fact: every mark is written on the day its bar closes. This module puts it next to

* SPY and 60/40 (SPY/IEF, rebalanced daily), started the same day with the same dollars;
* the backtest of the default strategy over the same dates (what the simulator says should have
  happened, so the gap is implementation shortfall: fill timing, whole shares, slippage, manual trades);
* a +/-1 sigma cone built from the backtest's in-sample daily mean and volatility (what was promised).

Benchmarks use price returns (raw closes) because the paper book marks at raw closes and is not
credited dividends; the backtest line uses adjusted closes and so includes them.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .backtest import drawdown, metrics
from .strategy import ANN

MIN_FOR_RATIOS = 20  # daily returns needed before a Sharpe or volatility means anything
CONE_MIN_DAYS = 63   # draw the cone at least a quarter ahead so a young record has context


def _pts(s: pd.Series, nd: int = 2) -> list[dict]:
    return [{"time": d.strftime("%Y-%m-%d"), "value": round(float(v), nd)} for d, v in s.items() if np.isfinite(v)]


def _summary(eq: pd.Series) -> dict:
    out = {"total_return": float(eq.iloc[-1] / eq.iloc[0] - 1) if len(eq) else None,
           "max_dd": float(drawdown(eq).min()) if len(eq) else None}
    m = metrics(eq)
    if m:
        out.update(sharpe=m["sharpe"], vol=m["vol"], cagr=m["cagr"])
    return out


def build(rows: list[dict], p, bt_equity: pd.Series, is_equity: pd.Series) -> dict:
    """rows: the run's marks ({day, equity, ...}); p: the data panel; bt_equity: default-strategy backtest
    equity (adjusted, growth of $1); is_equity: its in-sample part, which sets the promise."""
    r_is = is_equity.pct_change().dropna()
    mu, sd = float(r_is.mean()), float(r_is.std())
    m_is = metrics(is_equity)
    exp = {"sharpe": m_is.get("sharpe"), "max_dd": m_is.get("max_dd"), "cagr": m_is.get("cagr"),
           "vol": m_is.get("vol"), "mu_daily": mu, "sd_daily": sd}
    if not rows:
        return {"empty": True, "expected": exp}

    live = pd.Series({pd.Timestamp(r["day"]): r["equity"] for r in rows}).sort_index()
    d0, d1, e0 = live.index[0], live.index[-1], float(live.iloc[0])
    days = p.raw_close.index[(p.raw_close.index >= d0) & (p.raw_close.index <= d1)]

    bench = {}
    raw = p.raw_close.loc[days]
    if "SPY" in raw:
        bench["SPY"] = e0 * raw["SPY"] / raw["SPY"].iloc[0]
    if {"SPY", "IEF"} <= set(raw.columns):
        r = 0.6 * raw["SPY"].pct_change(fill_method=None) + 0.4 * raw["IEF"].pct_change(fill_method=None)
        bench["60/40"] = e0 * (1 + r.fillna(0)).cumprod()
    bt = bt_equity[(bt_equity.index >= d0) & (bt_equity.index <= d1)]
    if len(bt):
        bench["Backtest"] = e0 * bt / bt.iloc[0]

    # +/-1 sigma cone of log growth: e0 * exp(n*mu_log +/- sqrt(n)*sd), n trading days after d0.
    ahead = max(CONE_MIN_DAYS - (len(days) - 1), 0)
    cone_days = days.append(pd.bdate_range(d1 + pd.offsets.BDay(1), periods=ahead)) if ahead else days
    n = np.arange(len(cone_days))
    mu_log = math.log1p(mu) - sd * sd / 2 if sd else 0.0
    cone = {k: pd.Series(e0 * np.exp(n * mu_log + z * np.sqrt(n) * sd), index=cone_days)
            for k, z in (("mid", 0.0), ("hi", 1.0), ("lo", -1.0))}
    n_now = len(days) - 1
    z_now = (math.log(live.iloc[-1] / e0) - n_now * mu_log) / (math.sqrt(n_now) * sd) if n_now and sd else None

    stats = {"live": _summary(live), **{k: _summary(v) for k, v in bench.items()}}
    missed = [d.strftime("%Y-%m-%d") for d in days if d not in live.index]
    return {
        "empty": False, "start": d0.strftime("%Y-%m-%d"), "end": d1.strftime("%Y-%m-%d"),
        "start_equity": e0, "equity": float(live.iloc[-1]), "marks": int(len(live)),
        "trading_days": int(len(days)), "calendar_days": int((d1 - d0).days), "missed": missed,
        "ratios_after": MIN_FOR_RATIOS, "z_vs_promise": z_now,
        "live": _pts(live), "bench": {k: _pts(v) for k, v in bench.items()},
        "cone": {k: _pts(v) for k, v in cone.items()}, "stats": stats, "expected": exp,
        "years": n_now / ANN,
    }
