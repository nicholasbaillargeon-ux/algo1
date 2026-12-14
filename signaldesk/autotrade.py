"""Scheduled paper rebalancing: keeps the paper book on the strategy's own calendar.

Run once each weekday morning, after market-lab's nightly lake top-up, by
deploy/signal-desk-autorebalance.timer. Each run:

1. Re-reads the lake, so it sees the bar that arrived overnight.
2. Checks every ETF has the bar it should (signaldesk.freshness). If some don't, re-fetches
   just those through market-lab, twice; if they still don't, it audits DATA_STALE, emails an
   alert (once per problem, plus an all-clear when fixed) and stops: no mark, no trades.
   Then stops if auto-rebalancing is switched off, or if this bar was already handled.
3. Works out whether the latest bar is a decision day on the backtest's
   calendar: every `rebalance_days` bars counted from the backtest's first
   bar, so the paper book trades on the same days the backtest does.
4. If it is (or the book is empty), it sends the orders that move the book to
   the default strategy's targets, through the same guarded broker as a
   manual order, with source "auto". Kill switch, shadow mode and every risk
   limit still apply. Trades smaller than the no-trade band are skipped on
   funds the book already holds, as in the backtest.

Paper only: nothing here can reach a broker. Agent-desk multipliers are not
applied (the desk needs a person to convene it), so sizes are the plain plan.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

import pandas as pd

from . import freshness, notify, paper
from .backtest import simulate
from .data import get_panel
from .execution import signal_sheet, trade_plan
from .strategy import StrategyParams

REFETCH_ATTEMPTS = 2
REFETCH_WAIT = 90  # seconds between attempts: Yahoo's rate limit is the usual cause
DEFAULT_STATE = {"enabled": True}


def state() -> dict:
    with paper.db() as c:
        return paper._get(c, "auto", None) or dict(DEFAULT_STATE)


def _save(st: dict) -> None:
    with paper.db() as c:
        paper._set(c, "auto", st)


def set_enabled(on: bool) -> dict:
    st = state()
    st["enabled"] = bool(on)
    _save(st)
    with paper.db() as c:
        paper._audit(c, "AUTO_ENABLED" if on else "AUTO_DISABLED", {})
    return st


def _alert(st: dict, fr: dict, attempts: list[dict]) -> None:
    """Email once per problem: a new expected bar or a different set of lagging ETFs is a new one."""
    key = fr["expected"] + ":" + ",".join(sorted(b["symbol"] for b in fr["behind"]))
    prev = st.get("alert") or {}
    if prev.get("key") == key and prev.get("sent"):
        return
    n = len(fr["behind"])
    subject = (f"price data stale: no ETF has the {fr['expected']} bar" if n == len(freshness.UNIVERSE)
               else f"price data stale: {n} ETF{'s' if n > 1 else ''} missing the {fr['expected']} bar")
    r = notify.send(subject, freshness.report(fr, attempts))
    st["alert"] = {"key": key, "ts": time.time(), "open": True, **r}
    with paper.db() as c:
        paper._audit(c, "ALERT_SENT" if r["sent"] else "ALERT_NOT_SENT", {"subject": subject, **r})


def _all_clear(st: dict, fr: dict, attempts: list[dict]) -> None:
    prev = st.get("alert") or {}
    if not prev.get("open"):
        return
    how = " after a re-fetch" if attempts else ""
    r = notify.send(f"price data back to normal ({fr['expected']})",
                    f"All {len(freshness.UNIVERSE)} ETFs have the {fr['expected']} bar again{how}. "
                    "The track record and auto-rebalance carry on as normal from today.\n")
    st["alert"] = {**prev, "open": False, "cleared": time.time()}
    with paper.db() as c:
        paper._audit(c, "ALERT_CLEARED", {"expected": fr["expected"], **r})


def calendar(p, sim, prm: StrategyParams) -> dict:
    """Where the latest bar sits on the backtest's rebalance calendar."""
    idx = p.close.index
    first = idx.get_loc(sim["equity"].index[0])
    k = (len(idx) - 1 - first) % prm.rebalance_days
    left = (prm.rebalance_days - k) % prm.rebalance_days  # trading days until the next decision bar
    nxt = idx[-1] + pd.offsets.BDay(left) if left else idx[-1]  # ignores holidays: an estimate
    return {"due": k == 0, "days_left": left, "next_bar": str(nxt.date())}


def run(force: bool = False, dry_run: bool = False, now: pd.Timestamp | None = None) -> dict:
    paper.init()
    st = state()
    now = now if now is not None else pd.Timestamp.now()
    st["last_check"] = time.time()

    def finish(result: str, **extra) -> dict:
        st["last_result"] = result
        st.update(extra)
        if not dry_run:
            _save(st)
        return {"result": result, **extra}

    p = get_panel(force=True)
    fr = freshness.check(p, now)
    attempts = []
    if fr["level"] != "ok" and not dry_run:
        for i in range(REFETCH_ATTEMPTS):
            if i:
                time.sleep(REFETCH_WAIT)
            attempts.append(freshness.refetch([b["symbol"] for b in fr["behind"]]))
            p = get_panel(force=True)
            fr = freshness.check(p, now)
            if fr["level"] == "ok":
                break
    st["freshness"] = {**fr, "refetch": attempts}
    as_of = p.as_of.normalize()
    if fr["level"] != "ok":
        if not dry_run:
            with paper.db() as c:
                paper._audit(c, "DATA_STALE", {"expected": fr["expected"], "behind": [b["symbol"] for b in fr["behind"]],
                                               "refetch": attempts})
            _alert(st, fr, attempts)
        return finish(f"stale: {fr['summary']}; no mark, no trades", stale=True)
    if not dry_run:
        _all_clear(st, fr, attempts)

    # The track record is marked every weekday, whether or not auto-rebalancing is on.
    prices = {s: float(p.raw_close[s].dropna().iloc[-1]) for s in p.symbols}
    if not dry_run:
        paper.mark(str(as_of.date()), prices)

    if not st.get("enabled", True) and not force:
        return finish("off: auto-rebalancing is switched off (track record still marked)")

    prm = StrategyParams()
    sim = simulate(p, prm)
    cal = calendar(p, sim, prm)
    st.update(next_bar=cal["next_bar"], days_left=cal["days_left"], stale=False)
    if st.get("last_as_of") == str(as_of.date()) and not force:
        return finish(f"already handled the {as_of.date()} bar")

    acct = paper.account(prices)
    empty = not acct["positions"]
    if not (cal["due"] or empty or force):
        if not dry_run:
            st["last_as_of"] = str(as_of.date())
        return finish("not due", next_bar=cal["next_bar"], days_left=cal["days_left"])

    rows = signal_sheet(p, prm, sim["comp"], sim["score"])
    plans = [trade_plan(p, r["symbol"], r["weight"], acct["equity"]) for r in rows if r["weight"] > 0]
    orders = paper.rebalance_orders(plans, prices)
    held = {x["symbol"]: x["qty"] for x in acct["positions"]}
    want = {pl["ticker"]: pl["shares"] for pl in plans}
    banded = [o["symbol"] for o in orders
              if held.get(o["symbol"]) and want.get(o["symbol"]) and o["notional"] / acct["equity"] < prm.band]
    orders = [o for o in orders if o["symbol"] not in banded]
    why = "first allocation (book was empty)" if empty and not cal["due"] else "forced" if force and not cal["due"] else "decision bar"

    if dry_run:
        return {"result": f"dry run ({why}): {len(orders)} orders", "orders": orders, "skipped_band": banded}

    results = [paper.submit(o["symbol"], o["side"], o["qty"], prices, source="auto") | o for o in orders]
    tally = {s: sum(r["status"] == s for r in results) for s in ("FILLED", "REJECTED", "SHADOW")}
    with paper.db() as c:
        paper._audit(c, "AUTO_REBALANCE", {"as_of": str(as_of.date()), "why": why, **tally,
                                           "skipped_band": banded})
    paper.mark(str(as_of.date()), prices)  # re-mark after the fills (and for a first allocation)
    st["last_as_of"] = str(as_of.date())
    st["last_rebalance"] = {"ts": time.time(), "as_of": str(as_of.date()), "why": why, **tally}
    return finish(f"rebalanced ({why}): {tally['FILLED']} filled, {tally['REJECTED']} rejected, "
                  f"{tally['SHADOW']} shadow", orders=results)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Rebalance the Signal Desk paper book on the strategy's calendar.")
    ap.add_argument("--force", action="store_true", help="rebalance now, even off-calendar or switched off")
    ap.add_argument("--dry-run", action="store_true", help="show what would be sent; change nothing")
    a = ap.parse_args(argv)
    out = run(force=a.force, dry_run=a.dry_run)
    print(json.dumps(out, indent=1, default=str))
    return 1 if out["result"].startswith("stale") else 0


if __name__ == "__main__":
    sys.exit(main())
