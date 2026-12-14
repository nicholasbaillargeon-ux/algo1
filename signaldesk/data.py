"""Read daily bars out of market-lab's Parquet lake into aligned wide panels.

Prices are split/dividend adjusted by scaling O/H/L by adj_close/close, so an
open-to-close or close-to-open return computed from these panels is a total
return. Raw close and volume are kept for dollar-volume (liquidity) checks.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import UNIVERSE, settings


@dataclass
class Panel:
    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame        # adjusted
    raw_close: pd.DataFrame
    volume: pd.DataFrame
    loaded_at: float
    # Each symbol's newest real bar, taken before the holiday forward-fill below can paper over a
    # missing day. signaldesk.freshness reads it; a symbol absent from the lake is absent here.
    last_bar: dict[str, pd.Timestamp] = field(default_factory=dict)

    @property
    def symbols(self) -> list[str]:
        return list(self.close.columns)

    @property
    def as_of(self) -> pd.Timestamp:
        return self.close.index[-1]


def load_symbol(sym: str) -> pd.DataFrame:
    path = settings.lake_dir / f"symbol={sym}"
    df = pd.read_parquet(path)
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    f = (df["adj_close"] / df["close"]).replace([np.inf, -np.inf], np.nan).ffill()
    out = pd.DataFrame({
        "open": df["open"] * f, "high": df["high"] * f, "low": df["low"] * f,
        "close": df["adj_close"], "raw_close": df["close"], "volume": df["volume"],
    })
    return out.dropna(subset=["close"])


def _build(symbols: list[str]) -> Panel:
    frames = {}
    for s in symbols:
        try:
            frames[s] = load_symbol(s)
        except Exception:  # missing from lake: leave it out rather than fail the app
            continue
    idx = sorted(set().union(*[f.index for f in frames.values()]))
    idx = pd.DatetimeIndex(idx)

    def wide(col: str) -> pd.DataFrame:
        w = pd.DataFrame({s: f[col] for s, f in frames.items()}).reindex(idx)
        # fill brief holiday gaps only; never back-fill (that would leak the future)
        return w.ffill(limit=3) if col != "volume" else w

    return Panel(wide("open"), wide("high"), wide("low"), wide("close"),
                 wide("raw_close"), wide("volume"), time.time(),
                 {s: f.index[-1] for s, f in frames.items() if len(f)})


_lock = threading.Lock()
_cache: Panel | None = None
TTL = 30 * 60  # the lake refreshes nightly; re-read at most every 30 min


def get_panel(force: bool = False) -> Panel:
    global _cache
    with _lock:
        if force or _cache is None or time.time() - _cache.loaded_at > TTL:
            _cache = _build(list(UNIVERSE))
        return _cache
