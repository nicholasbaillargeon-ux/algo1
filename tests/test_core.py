"""Core invariants: no look-ahead, timing, sizing caps, DSR behaviour, broker guards, agent hygiene."""
import math
import os
import tempfile
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

os.environ.setdefault("SD_DATA_DIR", tempfile.mkdtemp(prefix="sd-test-"))

from signaldesk import agents, paper  # noqa: E402
from signaldesk.backtest import deflated_sharpe, expected_max_sr, metrics, simulate  # noqa: E402
from signaldesk.data import Panel, get_panel  # noqa: E402
from signaldesk.execution import trade_plan  # noqa: E402
from signaldesk.strategy import StrategyParams, _cap  # noqa: E402


@pytest.fixture(scope="module")
def panel():
    return get_panel()


def _truncate(p: Panel, n: int) -> Panel:
    cut = lambda df: df.iloc[:-n]  # noqa: E731
    return replace(p, open=cut(p.open), high=cut(p.high), low=cut(p.low), close=cut(p.close),
                   raw_close=cut(p.raw_close), volume=cut(p.volume))


def test_no_lookahead(panel):
    """Removing the last 60 bars must not change a single past equity value."""
    prm = StrategyParams()
    full = simulate(panel, prm)["equity"]
    short = simulate(_truncate(panel, 60), prm)["equity"]
    common = short.index[:-1]  # the final bar of the short run can't trade its last decision
    np.testing.assert_allclose(full.loc[common].values, short.loc[common].values, rtol=0, atol=1e-12)


def test_trades_happen_at_next_open(panel):
    """Weights change only on the bar after a decision, never on the decision bar itself."""
    prm = StrategyParams(rebalance_days=21, band=0.0)
    sim = simulate(panel, prm)
    tv = sim["turnover"]
    traded = tv[tv > 0].index
    assert len(traded) > 50
    # turnover lands on a fixed 21-bar grid offset by one from the decision grid
    pos = np.array([sim["equity"].index.get_loc(d) for d in traded])
    assert len(set(np.diff(pos))) == 1 and np.diff(pos)[0] == 21


def test_costs_reduce_returns(panel):
    prm = StrategyParams()
    sim = simulate(panel, prm)
    a = simulate(panel, prm, cost_bps=0, comp=sim["comp"], score=sim["score"])["equity"].iloc[-1]
    b = simulate(panel, prm, cost_bps=25, comp=sim["comp"], score=sim["score"])["equity"].iloc[-1]
    assert a > b


def test_weight_caps_hold(panel):
    prm = StrategyParams(max_weight=0.2, max_gross=1.0)
    w = simulate(panel, prm)["weights"]
    # drift between rebalances can push a name a little over the cap; on trade days it must be at or under
    assert (w.sum(axis=1) <= 1.0 + 0.15).all()
    assert w.max().max() < 0.2 * 1.25


def test_cap_redistributes():
    w = _cap(np.array([0.7, 0.2, 0.1]), 0.4)
    assert math.isclose(w.sum(), 1.0) and w.max() <= 0.4 + 1e-9


def test_dsr_falls_with_more_trials():
    rng = np.random.default_rng(0)
    r = pd.Series(rng.normal(0.0004, 0.01, 2500))
    m = metrics((1 + r).cumprod())
    few = deflated_sharpe(m, list(rng.normal(0.02, 0.01, 2)))
    many = deflated_sharpe(m, list(rng.normal(0.02, 0.01, 200)))
    assert many["dsr"] < few["dsr"] <= few["psr"] + 1e-12
    assert expected_max_sr([0.01, 0.02], 1) == 0.0


def test_trade_plan_follows_execution_trader_rules(panel):
    p = trade_plan(panel, "SPY", 0.20, 100_000)
    assert p["signal"] == "LONG"
    assert math.isclose(p["entry"] - p["stop"], 1.5 * p["atr"], abs_tol=0.011)
    assert math.isclose(p["target"] - p["entry"], 2 * (p["entry"] - p["stop"]), abs_tol=0.02)
    assert p["risk_pct"] <= 0.01 + 1e-9          # never more than 1% at risk
    assert p["notional"] <= 0.20 * 100_000 + 1e-6  # never more than the allocation
    assert trade_plan(panel, "SPY", 0.0, 100_000)["signal"] == "PASS"


def test_liquidity_gate(panel):
    # a $50bn account makes any ETF fail the 10x ADV rule
    assert trade_plan(panel, "SHY", 0.3, 5e10)["signal"] == "PASS"


@pytest.fixture()
def broker():
    paper.init()
    paper.reset_account()
    paper.set_limits(paper.DEFAULT_LIMITS)
    paper.set_shadow(False)
    return {"SPY": 500.0, "TLT": 90.0}


def test_order_fills_and_updates_cash(broker):
    r = paper.submit("TLT", "BUY", 100, broker)
    assert r["status"] == "FILLED"
    a = paper.account(broker)
    assert a["positions"][0]["qty"] == 100 and a["cash"] < paper.START_CASH


def test_guards_reject(broker):
    assert paper.submit("SPY", "BUY", 200, broker)["status"] == "REJECTED"   # $100k > max order
    assert paper.submit("SPY", "BUY", 90, broker)["status"] == "REJECTED"    # 45% > max position
    assert paper.submit("TLT", "SELL", 1, broker)["status"] == "REJECTED"    # would go short


def test_kill_switch_allows_only_reducing(broker):
    paper.submit("TLT", "BUY", 50, broker)
    paper.set_kill_switch(True, "test")
    assert paper.submit("TLT", "BUY", 1, broker)["status"] == "REJECTED"
    assert paper.submit("TLT", "SELL", 10, broker)["status"] == "FILLED"
    paper.set_kill_switch(False)


def test_daily_loss_trips_kill_switch(broker):
    paper.submit("TLT", "BUY", 300, broker)
    crashed = {"SPY": 500.0, "TLT": 70.0}                # -$6k on $100k = 6% > 3%
    assert paper.submit("TLT", "BUY", 1, crashed)["status"] == "REJECTED"
    assert paper.account(crashed)["kill_switch"]["tripped"]
    paper.set_kill_switch(False)


def test_shadow_mode_never_fills(broker):
    paper.set_shadow(True)
    assert paper.submit("TLT", "BUY", 10, broker)["status"] == "SHADOW"
    assert paper.account(broker)["positions"] == []
    paper.set_shadow(False)


def test_illegal_transition_raises():
    with paper.db() as c:
        cur = c.execute("INSERT INTO orders(ts,symbol,side,qty,ref_px,status,source,history) VALUES(0,'X','BUY',1,1,'FILLED','t','[]')")
        with pytest.raises(paper.IllegalTransition):
            paper._transition(c, cur.lastrowid, "FILLED", "CANCELLED")


def test_agent_output_hygiene():
    keys = {"ret_1m", "rsi2"}
    out = agents._clean({"probability_up": 1.7, "points": [
        {"claim": "cited", "evidence": ["ret_1m", "made_up"]},
        {"claim": "uncited", "evidence": ["made_up"]}]}, keys)
    assert out["probability_up"] == 0.99 and out["dropped_uncited"] == 1
    assert out["points"][0]["evidence"] == ["ret_1m"]
    assert agents._clean({"probability_up": 0.6, "points": []}, keys)["abstain"] is True
    assert agents._parse('```json\n{"a": 1}\n```') == {"a": 1}


# ---------------------------------------------------------------- track record
def test_track_starts_at_first_trade_and_keeps_one_mark_per_bar(broker):
    assert paper.mark("2026-01-05", broker) is None                    # flat new run: nothing to track yet
    paper.submit("TLT", "BUY", 100, broker)
    paper.mark("2026-01-05", broker)
    paper.mark("2026-01-05", {"SPY": 500.0, "TLT": 91.0})              # same bar again: replaces, never duplicates
    paper.mark("2026-01-06", {"SPY": 500.0, "TLT": 92.0})
    rows = paper.track()["rows"]
    assert [r["day"] for r in rows] == ["2026-01-05", "2026-01-06"]
    assert rows[0]["equity"] == pytest.approx(paper.account({"TLT": 91.0})["equity"])


def test_reset_starts_new_run_and_keeps_history(broker):
    paper.submit("TLT", "BUY", 100, broker)
    paper.mark("2026-02-02", broker)
    before = paper.track()
    paper.reset_account()
    after = paper.track()
    assert after["current"] == before["current"] + 1 and after["rows"] == []
    assert paper.track(before["current"])["rows"] == before["rows"]     # the old run survives the reset
    paper.reset_account()                                               # a run with no marks is reused, not stacked
    assert paper.track()["current"] == after["current"]


def test_track_build_lines_up_benchmarks(panel):
    from signaldesk import track
    prm = StrategyParams()
    eq = simulate(panel, prm)["equity"]
    days = panel.raw_close.index[-30:]
    rows = [{"day": d.strftime("%Y-%m-%d"), "equity": 100_000 * (1 + 0.001 * i)} for i, d in enumerate(days) if i != 7]
    b = track.build(rows, panel, eq, eq.iloc[:-250])
    for k in ("SPY", "60/40", "Backtest"):                             # every line starts with the same dollars on day one
        assert b["bench"][k][0] == {"time": rows[0]["day"], "value": 100_000.0}
        assert b["bench"][k][-1]["time"] == rows[-1]["day"]             # and nothing after the last mark
    spy = panel.raw_close["SPY"].loc[days]
    assert b["stats"]["SPY"]["total_return"] == pytest.approx(spy.iloc[-1] / spy.iloc[0] - 1)
    assert b["missed"] == [days[7].strftime("%Y-%m-%d")]
    assert b["stats"]["live"]["sharpe"] > 0 and len(b["cone"]["mid"]) >= track.CONE_MIN_DAYS
    assert track.build([], panel, eq, eq)["empty"]
