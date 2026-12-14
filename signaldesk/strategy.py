"""The multi-signal ETF ensemble.

Three signal families, each scaled to [-1, 1] and computed only from data
available at the close of day t (decide at close, trade at the next open):

* Trend   - time-series momentum: 1/3/6/12-month returns divided by their
            volatility-implied standard error (a t-stat), squashed by tanh.
* Revert  - short-horizon mean reversion: a 5-day oversold z-score blended with
            internal bar strength (IBS, from Fincept's GlobalEquityMeanReversionIBS
            alpha). Bullish reversion only counts above the 200-day average, so
            the strategy buys pullbacks in uptrends rather than falling knives.
* Rank    - cross-sectional 12-1 momentum, ranked across the universe each day.

The composite picks the top-N names above a score threshold, weights them by
score / volatility, caps single names, then scales the book to a target
volatility using a 60-day covariance estimate (gross capped, rest in cash).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from .config import UNIVERSE
from .data import Panel

ANN = 252


@dataclass
class StrategyParams:
    w_trend: float = 0.5
    w_revert: float = 0.2
    w_rank: float = 0.3
    top_n: int = 6
    threshold: float = 0.10
    target_vol: float = 0.10
    max_weight: float = 0.30
    max_gross: float = 1.0
    rebalance_days: int = 10
    band: float = 0.03
    cost_bps: float = 5.0
    holdout_months: int = 24
    universe: list[str] = field(default_factory=list)  # empty = all

    @classmethod
    def from_dict(cls, d: dict) -> "StrategyParams":
        p = cls()
        for k, v in (d or {}).items():
            if hasattr(p, k) and v is not None:
                cur = getattr(p, k)
                setattr(p, k, type(cur)(v) if not isinstance(cur, list) else list(v))
        p.top_n = max(1, min(p.top_n, len(UNIVERSE)))
        p.rebalance_days = max(1, min(p.rebalance_days, 63))
        p.max_weight = min(max(p.max_weight, 0.05), 1.0)
        p.max_gross = min(max(p.max_gross, 0.1), 2.0)
        p.target_vol = min(max(p.target_vol, 0.02), 0.40)
        return p

    def key(self) -> str:
        d = asdict(self)
        d.pop("holdout_months")  # changing the boundary is not a new strategy trial
        # "all" is spelled out, so growing the universe is logged as a new trial
        d["universe"] = sorted(d["universe"] or UNIVERSE)
        return repr(sorted(d.items()))


# ---------------------------------------------------------------- indicators
def wilder_rsi(close: pd.DataFrame | pd.Series, n: int = 14):
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = up / dn.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def atr(high, low, close, n: int = 20):
    prev = close.shift(1)
    tr = np.maximum(high - low, np.maximum((high - prev).abs(), (low - prev).abs()))
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


# ---------------------------------------------------------------- signals
def signal_components(p: Panel) -> dict[str, pd.DataFrame]:
    C, H, L = p.close, p.high, p.low
    ret = C.pct_change(fill_method=None)
    vol60 = ret.rolling(60, min_periods=40).std() * np.sqrt(ANN)
    vol20 = ret.rolling(20, min_periods=15).std() * np.sqrt(ANN)

    trend = None
    for lb in (21, 63, 126, 252):
        r = C / C.shift(lb) - 1
        z = r / (vol60 * np.sqrt(lb / ANN))
        t = np.tanh(z / 1.5)
        trend = t if trend is None else trend + t
    trend = trend / 4

    z5 = -(C / C.shift(5) - 1) / (vol20 * np.sqrt(5 / ANN))
    rng = (H - L).replace(0, np.nan)
    ibs = ((C - L) / rng).clip(0, 1)
    revert = (0.6 * np.tanh(z5 / 1.5) + 0.4 * (1 - 2 * ibs)).clip(-1, 1)
    sma200 = C.rolling(200, min_periods=150).mean()
    revert = revert.where(~((revert > 0) & (C < sma200)), 0.0)

    mom = C.shift(21) / C.shift(252) - 1
    r1 = mom.rank(axis=1)                       # 1..n
    n = mom.notna().sum(axis=1).astype(float)
    denom = (n - 1).where(n > 2)                # rank 1 -> -1, rank n -> +1
    rank = (r1.sub(1).div(denom, axis=0) * 2 - 1)

    return {"trend": trend, "revert": revert, "rank": rank, "vol60": vol60,
            "ret": ret, "ibs": ibs, "sma200": sma200}


def composite(comp: dict[str, pd.DataFrame], prm: StrategyParams) -> pd.DataFrame:
    wsum = prm.w_trend + prm.w_revert + prm.w_rank or 1.0
    s = (prm.w_trend * comp["trend"].fillna(0) + prm.w_revert * comp["revert"].fillna(0)
         + prm.w_rank * comp["rank"].fillna(0)) / wsum
    ready = comp["trend"].notna() & comp["rank"].notna() & comp["vol60"].notna()
    return s.where(ready)


def _cap(w: np.ndarray, cap: float) -> np.ndarray:
    """Cap single weights, redistributing the excess pro rata (weights sum to 1)."""
    w = w.copy()
    for _ in range(50):
        over = w > cap + 1e-12
        if not over.any():
            break
        excess = (w[over] - cap).sum()
        w[over] = cap
        free = ~over & (w > 0)
        if not free.any():
            break
        w[free] += excess * w[free] / w[free].sum()
    return w


def target_weights_at(i: int, score: np.ndarray, vol: np.ndarray, rets: np.ndarray,
                      prm: StrategyParams, allowed: np.ndarray) -> np.ndarray:
    """Target weights from information up to and including row i."""
    n = score.shape[1]
    s, v = score[i], vol[i]
    ok = allowed & np.isfinite(s) & np.isfinite(v) & (v > 0) & (s > prm.threshold)
    w = np.zeros(n)
    if not ok.any():
        return w
    idx = np.where(ok)[0]
    idx = idx[np.argsort(-s[idx])][: prm.top_n]
    raw = s[idx] / v[idx]
    w_sel = _cap(raw / raw.sum(), prm.max_weight) if len(idx) * prm.max_weight >= 1 else np.minimum(raw / raw.sum(), prm.max_weight)
    window = rets[max(0, i - 59): i + 1][:, idx]
    window = np.nan_to_num(window)
    if window.shape[0] >= 20:
        cov = np.cov(window, rowvar=False) * ANN
        cov = np.atleast_2d(cov)
        pv = float(np.sqrt(max(w_sel @ cov @ w_sel, 1e-12)))
        k = min(prm.target_vol / pv, prm.max_gross / max(w_sel.sum(), 1e-9))
    else:
        k = 0.0
    w[idx] = np.minimum(w_sel * k, prm.max_weight)  # the cap is binding after scaling too
    return w


def build(p: Panel, prm: StrategyParams):
    comp = signal_components(p)
    score = composite(comp, prm)
    return comp, score
