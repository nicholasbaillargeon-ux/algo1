"""Auto-rebalance: same calendar as the backtest, guarded, idempotent per bar, and an off switch that holds."""
import os
import tempfile
from dataclasses import replace

import pandas as pd
import pytest

os.environ.setdefault("SD_DATA_DIR", tempfile.mkdtemp(prefix="sd-test-"))

from signaldesk import autotrade, freshness, paper  # noqa: E402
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
    p = replace(p, last_bar={s: p.as_of for s in p.last_bar})  # a complete lake, whatever the real one holds today
    monkeypatch.setattr(autotrade, "get_panel", lambda force=False: p)
    # never touch the network or the real lake, never send mail, never wait
    monkeypatch.setattr(autotrade, "REFETCH_WAIT", 0)
    monkeypatch.setattr(freshness, "refetch", lambda syms, **k: {"ok": False, "detail": "stubbed"})
    sent = []
    monkeypatch.setattr(autotrade.notify, "send", lambda subj, body: sent.append((subj, body)) or {"sent": True, "to": "t@example.invalid"})
    p.sent = sent  # type: ignore[attr-defined]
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
    assert "no ETF has" in out["result"]                              # every ETF behind: the lake job failed


def test_kill_switch_blocks_auto_buys(fresh):
    paper.set_kill_switch(True, "test")
    autotrade.run(now=fresh.as_of)
    assert paper.orders() and all(o["status"] == "REJECTED" for o in paper.orders())


def _morning(p):
    return p.as_of + pd.Timedelta(days=1)  # bare date: after the lake job, so the newest bar is due


def _lagging(p, symbols, n=1):
    """The same panel, but `symbols` lost their last n real bars (as a partial lake failure leaves it)."""
    lb = dict(p.last_bar)
    for sym in symbols:
        lb[sym] = p.raw_close.index[-1 - n]
    return replace(p, last_bar=lb)


def test_one_lagging_etf_blocks_mark_and_trades_and_emails_once(fresh, monkeypatch):
    lag = _lagging(fresh, ["SPY"])
    monkeypatch.setattr(autotrade, "get_panel", lambda force=False: lag)
    with paper.db() as c:
        c.execute("DELETE FROM track")
    out = autotrade.run(now=_morning(fresh))
    assert out["result"].startswith("stale") and "SPY" in out["result"]
    assert not paper.orders() and paper.track()["rows"] == []
    assert len(fresh.sent) == 1 and "SPY" in fresh.sent[0][1]
    assert len(autotrade.state()["freshness"]["refetch"]) == autotrade.REFETCH_ATTEMPTS
    autotrade.run(now=_morning(fresh))                                    # same problem next run: no second email
    assert len(fresh.sent) == 1
    monkeypatch.setattr(autotrade, "get_panel", lambda force=False: fresh)
    assert autotrade.run(now=_morning(fresh))["result"].startswith("rebalanced")
    assert len(fresh.sent) == 2 and "back to normal" in fresh.sent[1][0]   # all-clear once fixed
    assert not autotrade.state()["alert"]["open"]


def test_refetch_that_fixes_it_trades_normally(fresh, monkeypatch):
    panels = iter([_lagging(fresh, ["TLT", "GLD"])])
    monkeypatch.setattr(autotrade, "get_panel", lambda force=False: next(panels, fresh))
    out = autotrade.run(now=_morning(fresh))
    assert out["result"].startswith("rebalanced") and not fresh.sent
    assert len(autotrade.state()["freshness"]["refetch"]) == 1


def test_freshness_levels(fresh):
    now = fresh.as_of + pd.Timedelta(days=1)                         # morning after the newest bar
    exp = freshness.expected_bar(now)
    ok = replace(fresh, last_bar={s: exp for s in fresh.last_bar})
    assert freshness.check(ok, now)["level"] == "ok"
    one = replace(ok, last_bar={**ok.last_bar, "SPY": freshness.last_session_before(exp)})
    r = freshness.check(one, now)
    assert r["level"] == "warn" and [b["symbol"] for b in r["behind"]] == ["SPY"]
    two = replace(ok, last_bar={**ok.last_bar, "SPY": exp - pd.Timedelta(days=7)})
    assert freshness.check(two, now)["level"] == "crit"
    gone = replace(ok, last_bar={k: v for k, v in ok.last_bar.items() if k != "SPY"})
    assert freshness.check(gone, now)["level"] == "crit"
    ahead = replace(ok, last_bar={**ok.last_bar, "QQQ": exp + pd.offsets.BDay(1)})   # one ETF already has a newer bar
    r = freshness.check(ahead, now)
    assert r["level"] == "warn" and len(r["behind"]) == len(ok.last_bar) - 1 and "QQQ" not in [b["symbol"] for b in r["behind"]]


def test_expected_bar_respects_weekends_holidays_and_the_lake_hour():
    eb = lambda t: str(freshness.expected_bar(pd.Timestamp(t)).date())  # noqa: E731
    assert eb("2026-12-14 06:45") == "2026-12-11"   # Monday morning wants Friday
    assert eb("2026-12-15 03:00") == "2026-12-11"   # before the lake job lands, Monday's bar isn't due
    assert eb("2026-12-15 06:45") == "2026-12-14"
    assert eb("2026-12-28 06:45") == "2026-12-24"   # Christmas Friday is a holiday
    assert eb("2027-04-01 06:45") == "2027-03-31"
    assert eb("2027-03-29 06:45") == "2027-03-25"   # Good Friday 2027-03-26


def test_email_unconfigured_is_a_result_not_an_error(monkeypatch):
    from signaldesk import notify
    for k in ("SD_SMTP_USER", "SD_SMTP_PASSWORD", "SD_ALERT_TO"):
        monkeypatch.delenv(k, raising=False)
    r = notify.send("x", "y")
    assert r["sent"] is False and "not configured" in r["reason"]
