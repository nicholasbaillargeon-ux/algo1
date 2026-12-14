"""Event-ordered simulation + the evidence layer.

Timing (market-lab's convention, ML4T ch.16 "next-open fills"):
  decide on the close of day t  ->  trade at the open of day t+1.
Each day the book earns the overnight move on the weights it held at the
close, then (on a rebalance day) trades to target at the open, paying
cost_bps on the traded notional, then earns the open-to-close move on the new
weights. Weights drift with prices between rebalances. Cash earns zero.

Evidence (ML4T ch.7/16): the tail of the sample is a sealed holdout; the
in-sample Sharpe is deflated for the number of configurations tried this
session (Bailey & Lopez de Prado's Deflated Sharpe Ratio).
"""
from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np
import pandas as pd

from .data import Panel
from .strategy import ANN, StrategyParams, build, target_weights_at

N01 = NormalDist()


def simulate(p: Panel, prm: StrategyParams, cost_bps: float | None = None, comp=None, score=None):
    if comp is None:
        comp, score = build(p, prm)
    cost = (prm.cost_bps if cost_bps is None else cost_bps) / 1e4
    O, C = p.open.values, p.close.values
    T, N = C.shape
    rets = comp["ret"].values
    vol = comp["vol60"].values
    sc = score.values
    allowed = np.array([(not prm.universe) or s in prm.universe for s in p.symbols])

    w = np.zeros(N)
    equity = np.ones(T)
    weights = np.zeros((T, N))
    turnover = np.zeros(T)
    costs = np.zeros(T)
    pending = None
    first = int(np.argmax(np.isfinite(sc).sum(axis=1) >= 3))
    for t in range(1, T):
        r_on = np.nan_to_num(O[t] / C[t - 1] - 1)
        r_id = np.nan_to_num(C[t] / O[t] - 1)
        g_on = 1 + float(w @ r_on)
        w = w * (1 + r_on) / g_on if g_on > 0 else w
        cst = 0.0
        if pending is not None:
            tgt = pending
            trade = tgt - w
            small = np.abs(trade) < prm.band
            trade[small & (tgt > 0) & (w > 0)] = 0.0       # no-trade band on held names
            new = w + trade
            tv = float(np.abs(trade).sum())
            cst = tv * cost
            turnover[t] = tv
            w = new
            pending = None
        g_id = 1 + float(w @ r_id)
        equity[t] = equity[t - 1] * g_on * (1 - cst) * g_id
        costs[t] = cst
        w = w * (1 + r_id) / g_id if g_id > 0 else w
        weights[t] = w
        if t >= first and (t - first) % prm.rebalance_days == 0 and t < T - 1:
            pending = target_weights_at(t, sc, vol, rets, prm, allowed)
    idx = p.close.index
    eq = pd.Series(equity, idx)
    start = idx[first]
    return {
        "equity": eq[start:],
        "weights": pd.DataFrame(weights, idx, p.symbols)[start:],
        "turnover": pd.Series(turnover, idx)[start:],
        "costs": pd.Series(costs, idx)[start:],
        "comp": comp, "score": score,
    }


def benchmarks(p: Panel, start) -> dict[str, pd.Series]:
    C = p.close[start:]
    out = {}
    if "SPY" in C:
        out["SPY"] = C["SPY"] / C["SPY"].iloc[0]
    if {"SPY", "IEF"} <= set(C.columns):
        r = 0.6 * C["SPY"].pct_change(fill_method=None) + 0.4 * C["IEF"].pct_change(fill_method=None)
        out["60/40"] = (1 + r.fillna(0)).cumprod()
    return out


# ---------------------------------------------------------------- metrics
def drawdown(eq: pd.Series) -> pd.Series:
    return eq / eq.cummax() - 1


def metrics(eq: pd.Series, turnover: pd.Series | None = None, weights: pd.DataFrame | None = None) -> dict:
    r = eq.pct_change().dropna()
    if len(r) < 20:
        return {}
    yrs = len(r) / ANN
    cagr = float(eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1 if yrs > 0 else 0.0
    vol = float(r.std() * math.sqrt(ANN))
    sr_d = float(r.mean() / r.std()) if r.std() > 0 else 0.0
    down = r[r < 0]
    sortino = float(r.mean() / down.std() * math.sqrt(ANN)) if len(down) > 1 and down.std() > 0 else 0.0
    dd = drawdown(eq)
    mdd = float(dd.min())
    q = float(r.quantile(0.05))
    out = {
        "cagr": cagr, "vol": vol, "sharpe": sr_d * math.sqrt(ANN), "sortino": sortino,
        "max_dd": mdd, "calmar": cagr / abs(mdd) if mdd < 0 else 0.0,
        "hit_rate": float((r > 0).mean()), "var95": q, "cvar95": float(r[r <= q].mean()),
        "skew": float(r.skew()), "kurt": float(r.kurt() + 3), "days": int(len(r)),
        "sr_daily": sr_d, "total_return": float(eq.iloc[-1] / eq.iloc[0] - 1),
    }
    if turnover is not None:
        out["turnover"] = float(turnover.loc[eq.index].sum() / 2 / yrs)
    if weights is not None:
        w = weights.loc[eq.index]
        out["gross"] = float(w.sum(axis=1).mean())
        out["time_in_market"] = float((w.sum(axis=1) > 0.01).mean())
    return out


def expected_max_sr(trial_srs: list[float], n: int) -> float:
    """E[max SR] over n independent trials under the null (daily units)."""
    if n < 2:
        return 0.0
    var = float(np.var(trial_srs, ddof=1)) if len(trial_srs) >= 2 else 0.0
    g = 0.5772156649
    return math.sqrt(max(var, 0.0)) * ((1 - g) * N01.inv_cdf(1 - 1 / n) + g * N01.inv_cdf(1 - 1 / (n * math.e)))


def psr(sr: float, sr_star: float, n_obs: int, skew: float, kurt: float) -> float:
    den = 1 - skew * sr + (kurt - 1) / 4 * sr * sr
    if den <= 0 or n_obs < 2:
        return float("nan")
    return N01.cdf((sr - sr_star) * math.sqrt(n_obs - 1) / math.sqrt(den))


def deflated_sharpe(m: dict, trial_srs: list[float]) -> dict:
    n = max(len(trial_srs), 1)
    sr_star = expected_max_sr(trial_srs, n)
    return {
        "trials": n,
        "sr_star_ann": sr_star * math.sqrt(ANN),
        "psr": psr(m["sr_daily"], 0.0, m["days"], m["skew"], m["kurt"]),
        "dsr": psr(m["sr_daily"], sr_star, m["days"], m["skew"], m["kurt"]),
    }


def monthly_table(eq: pd.Series) -> list[dict]:
    m = eq.resample("ME").last()
    r = m.pct_change()
    r.iloc[0] = m.iloc[0] / eq.iloc[0] - 1
    return [{"y": int(d.year), "m": int(d.month), "r": float(v)} for d, v in r.items() if np.isfinite(v)]


def rolling_sharpe(eq: pd.Series, n: int = 126) -> pd.Series:
    r = eq.pct_change()
    return (r.rolling(n).mean() / r.rolling(n).std() * math.sqrt(ANN)).dropna()
