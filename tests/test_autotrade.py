"""Auto-rebalance: same calendar as the backtest, guarded, idempotent per bar, and an off switch that holds."""
import os
import tempfile
from dataclasses import replace

import pandas as pd
import pytest

os.environ.setdefault("SD_DATA_DIR", tempfile.mkdtemp(prefix="sd-test-"))

from signaldesk import autotrade, paper  # noqa: E402
from signaldesk.backtest import simulate  # noqa: E402
from signaldesk.data import get_panel  # noqa: E402
from signaldesk.strategy import StrategyParams  # noqa: E402


@pytest.fixture()
def fresh(monkeypatch):
    paper.init()
    paper.reset_account()
    with paper.db() as c:
        c.execute("DELETE FROM kv WHERE k='auto'")
        c.execute("DELETE FROM orders")
    p = get_panel()
    monkeypatch.setattr(autotrade, "get_panel", lambda force=False: p)
    return p


def _cut(p, n):
    f = lambda df: df.iloc[:-n] if n else df  # noqa: E731
    return replace(p, open=f(p.open), high=f(p.high), low=f(p.low), close=f(p.close),
                   raw_close=f(p.raw_close), volume=f(p.volume))


def test_calendar_matches_backtest(fresh):
    """A bar is 'due' exactly when the full backtest decided on it (and traded the next open)."""
    prm = StrategyParams()
    full = simulate(fresh, prm)
    traded = set(full["turnover"][full["turnover"] > 0].index)
    idx = fresh.close.index
    for n in range(1, 25):
        p = _cut(fresh, n)
        due = autotrade.calendar(p, simulate(p, prm), prm)["due"]
        nxt = idx[len(idx) - n]  # the bar after the truncated panel's last bar
        if nxt in traded:
            assert due, f"backtest traded on {nxt.date()} but the bar before was not due"


def test_off_switch_holds(fresh):
    autotrade.set_enabled(False)
    out = autotrade.run(now=fresh.as_of)
    assert out["result"].startswith("off")
    assert not paper.orders()


def test_dry_run_changes_nothing(fresh):
    out = autotrade.run(dry_run=True, now=fresh.as_of)
    assert out["orders"]  # empty book -> first allocation would trade
    assert not paper.orders() and "last_as_of" not in autotrade.state()


def test_first_allocation_then_idempotent(fresh):
    out = autotrade.run(now=fresh.as_of)
    assert out["result"].startswith("rebalanced")
    n = len(paper.orders())
    assert n and all(o["source"] == "auto" for o in paper.orders())
    again = autotrade.run(now=fresh.as_of)
    assert again["result"].startswith("already handled") and len(paper.orders()) == n


def test_stale_data_does_not_trade(fresh):
    out = autotrade.run(now=fresh.as_of + pd.Timedelta(days=10))
    assert out["result"].startswith("stale") and not paper.orders()


def test_kill_switch_blocks_auto_buys(fresh):
    paper.set_kill_switch(True, "test")
    autotrade.run(now=fresh.as_of)
    assert paper.orders() and all(o["status"] == "REJECTED" for o in paper.orders())
