"""Simulated paper broker behind a SafeBroker-style guard (ML4T ch.25).

* Orders move through an explicit state machine; an illegal transition raises.
* Every order passes pre-trade checks: kill switch, shadow mode, max position
  %, max order notional, max orders per day, and a daily-loss limit that trips
  the kill switch on its own.
* Fills are simulated at the last lake close +/- slippage. The lake holds
  daily bars, so there is no live quote to fill against; the blotter says so.
* Everything lands in an append-only audit log.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager

from .config import settings

TRANSITIONS = {
    "NEW": {"ACCEPTED", "REJECTED", "SHADOW"},
    "ACCEPTED": {"FILLED", "CANCELLED", "REJECTED"},
    "FILLED": set(), "REJECTED": set(), "CANCELLED": set(), "SHADOW": set(),
}

DEFAULT_LIMITS = {
    "max_position_pct": 0.30,
    "max_order_notional": 50_000.0,
    "max_daily_loss_pct": 0.03,
    "max_orders_per_day": 60,
    "slippage_bps": 2.0,
    "commission_per_share": 0.0,
}
START_CASH = 100_000.0

_lock = threading.RLock()


class IllegalTransition(RuntimeError):
    pass


@contextmanager
def db():
    with _lock:
        con = sqlite3.connect(settings.data_dir / "desk.sqlite3")
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        finally:
            con.close()


def init() -> None:
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS positions (symbol TEXT PRIMARY KEY, qty INTEGER, avg_px REAL);
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, symbol TEXT, side TEXT, qty INTEGER,
            ref_px REAL, status TEXT, fill_px REAL, reason TEXT, source TEXT, history TEXT);
        CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, event TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS equity_log (ts REAL, equity REAL);
        -- Long-term track record: one mark per daily bar per run. A reset ends the run and starts a
        -- new one; marks are never deleted.
        CREATE TABLE IF NOT EXISTS track_runs (run INTEGER PRIMARY KEY, started REAL, ended REAL, start_cash REAL);
        CREATE TABLE IF NOT EXISTS track (
            run INTEGER, day TEXT, equity REAL, cash REAL, invested REAL, ts REAL, PRIMARY KEY (run, day));
        """)
        if c.execute("SELECT COUNT(*) n FROM track_runs").fetchone()["n"] == 0:
            first = c.execute("SELECT MIN(ts) t FROM equity_log").fetchone()["t"]
            c.execute("INSERT INTO track_runs VALUES(1, ?, NULL, ?)", (first or time.time(), START_CASH))
        if _get(c, "cash") is None:
            _set(c, "cash", START_CASH)
            _set(c, "limits", DEFAULT_LIMITS)
            _set(c, "kill_switch", {"tripped": False, "reason": "", "ts": None})
            _set(c, "shadow_mode", False)
            _audit(c, "ACCOUNT_OPENED", {"cash": START_CASH})


def _get(c, k, default=None):
    row = c.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return json.loads(row["v"]) if row else default


def _set(c, k, v):
    c.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))


def _audit(c, event: str, detail: dict):
    c.execute("INSERT INTO audit(ts,event,detail) VALUES(?,?,?)", (time.time(), event, json.dumps(detail)))


def _transition(c, oid: int, cur: str, new: str, **fields):
    if new not in TRANSITIONS[cur]:
        raise IllegalTransition(f"order {oid}: {cur} -> {new} is not a legal transition")
    hist = json.loads(c.execute("SELECT history FROM orders WHERE id=?", (oid,)).fetchone()["history"])
    hist.append({"ts": time.time(), "from": cur, "to": new, **({"reason": fields["reason"]} if fields.get("reason") else {})})
    sets = ", ".join(f"{k}=?" for k in fields)
    c.execute(f"UPDATE orders SET status=?, history=?{', ' + sets if sets else ''} WHERE id=?",
              (new, json.dumps(hist), *fields.values(), oid))
    _audit(c, f"ORDER_{new}", {"id": oid, "from": cur, **fields})


# ---------------------------------------------------------------- state
def account(prices: dict[str, float]) -> dict:
    with db() as c:
        cash = _get(c, "cash")
        pos = [dict(r) for r in c.execute("SELECT * FROM positions WHERE qty != 0 ORDER BY symbol")]
        mv = 0.0
        for p in pos:
            px = prices.get(p["symbol"], p["avg_px"])
            p["last"] = px
            p["mv"] = p["qty"] * px
            p["upl"] = (px - p["avg_px"]) * p["qty"]
            mv += p["mv"]
        equity = cash + mv
        for p in pos:
            p["pct"] = p["mv"] / equity if equity else 0
        day = time.strftime("%Y-%m-%d")
        ds = _get(c, "day_start")
        if not ds or ds.get("day") != day:
            ds = {"day": day, "equity": equity}
            _set(c, "day_start", ds)
        last = c.execute("SELECT ts FROM equity_log ORDER BY ts DESC LIMIT 1").fetchone()
        if not last or time.time() - last["ts"] > 300:
            c.execute("INSERT INTO equity_log VALUES(?,?)", (time.time(), equity))
        return {
            "cash": cash, "market_value": mv, "equity": equity, "positions": pos,
            "day_start_equity": ds["equity"], "day_pnl": equity - ds["equity"],
            "total_pnl": equity - START_CASH, "start_cash": START_CASH,
            "limits": _get(c, "limits"), "kill_switch": _get(c, "kill_switch"),
            "shadow_mode": _get(c, "shadow_mode"),
        }


def orders(limit: int = 100) -> list[dict]:
    with db() as c:
        return [dict(r) | {"history": json.loads(r["history"])}
                for r in c.execute("SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,))]


def audit_log(limit: int = 80) -> list[dict]:
    with db() as c:
        return [dict(r) | {"detail": json.loads(r["detail"])}
                for r in c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))]


def equity_history() -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute("SELECT ts, equity FROM equity_log ORDER BY ts")]


# ---------------------------------------------------------------- controls
def set_kill_switch(tripped: bool, reason: str = "manual") -> None:
    with db() as c:
        _set(c, "kill_switch", {"tripped": tripped, "reason": reason if tripped else "", "ts": time.time()})
        _audit(c, "KILL_SWITCH_TRIPPED" if tripped else "KILL_SWITCH_RESET", {"reason": reason})


def set_shadow(on: bool) -> None:
    with db() as c:
        _set(c, "shadow_mode", bool(on))
        _audit(c, "SHADOW_MODE", {"on": bool(on)})


def set_limits(new: dict) -> dict:
    with db() as c:
        lim = _get(c, "limits") | {k: float(v) for k, v in new.items() if k in DEFAULT_LIMITS}
        _set(c, "limits", lim)
        _audit(c, "LIMITS_CHANGED", lim)
        return lim


def _run_id(c) -> int:
    return c.execute("SELECT MAX(run) r FROM track_runs").fetchone()["r"]


def mark(day: str, prices: dict[str, float]) -> dict | None:
    """Record the book's value at the close of bar `day` in the current run's track record.

    One row per bar: a later mark for the same bar (after a rebalance, or a page view) replaces it.
    Nothing is written while a fresh run has never held a position, so a run starts at its first trade.
    """
    acct = account(prices)
    with db() as c:
        run = _run_id(c)
        has = c.execute("SELECT 1 FROM track WHERE run=? LIMIT 1", (run,)).fetchone()
        if not has and not acct["positions"]:
            return None
        row = (run, day, acct["equity"], acct["cash"], acct["market_value"], time.time())
        c.execute("INSERT INTO track VALUES(?,?,?,?,?,?) ON CONFLICT(run, day) DO UPDATE SET "
                  "equity=excluded.equity, cash=excluded.cash, invested=excluded.invested, ts=excluded.ts", row)
        return dict(zip(("run", "day", "equity", "cash", "invested", "ts"), row))


def track(run: int | None = None) -> dict:
    """Marks for one run (default: the current one) and a list of every run."""
    with db() as c:
        cur = _run_id(c)
        run = run or cur
        runs = [dict(r) for r in c.execute(
            "SELECT r.run, r.started, r.ended, r.start_cash, COUNT(t.day) marks, MIN(t.day) first_day, MAX(t.day) last_day "
            "FROM track_runs r LEFT JOIN track t ON t.run = r.run GROUP BY r.run ORDER BY r.run")]
        rows = [dict(r) for r in c.execute("SELECT day, equity, cash, invested FROM track WHERE run=? ORDER BY day", (run,))]
        return {"run": run, "current": cur, "runs": runs, "rows": rows}


def reset_account() -> None:
    with db() as c:
        now = time.time()
        run = _run_id(c)
        if run is not None and c.execute("SELECT 1 FROM track WHERE run=? LIMIT 1", (run,)).fetchone():
            c.execute("UPDATE track_runs SET ended=? WHERE run=?", (now, run))
            c.execute("INSERT INTO track_runs VALUES(?, ?, NULL, ?)", (run + 1, now, START_CASH))
            _audit(c, "TRACK_RUN_STARTED", {"run": run + 1, "previous_run_kept": run})
        c.execute("DELETE FROM positions")
        c.execute("DELETE FROM equity_log")
        _set(c, "cash", START_CASH)
        _set(c, "day_start", None)
        _set(c, "kill_switch", {"tripped": False, "reason": "", "ts": None})
        _audit(c, "ACCOUNT_RESET", {"cash": START_CASH})


# ---------------------------------------------------------------- orders
def submit(symbol: str, side: str, qty: int, prices: dict[str, float], source: str = "manual") -> dict:
    side = side.upper()
    if side not in ("BUY", "SELL") or qty <= 0:
        raise ValueError("side must be BUY/SELL and qty > 0")
    px = prices.get(symbol)
    if px is None:
        raise ValueError(f"no price for {symbol}")
    acct = account(prices)
    with db() as c:
        cur = c.execute(
            "INSERT INTO orders(ts,symbol,side,qty,ref_px,status,source,history) VALUES(?,?,?,?,?,?,?,?)",
            (time.time(), symbol, side, int(qty), px, "NEW", source, json.dumps([{"ts": time.time(), "to": "NEW"}])))
        oid = cur.lastrowid
        _audit(c, "ORDER_NEW", {"id": oid, "symbol": symbol, "side": side, "qty": qty, "source": source})

        lim, ks = acct["limits"], acct["kill_switch"]
        held = next((p["qty"] for p in acct["positions"] if p["symbol"] == symbol), 0)
        new_qty = held + qty if side == "BUY" else held - qty
        notional = qty * px
        today = time.strftime("%Y-%m-%d")
        n_today = c.execute("SELECT COUNT(*) n FROM orders WHERE date(ts,'unixepoch','localtime')=?", (today,)).fetchone()["n"]
        dd = -acct["day_pnl"] / acct["day_start_equity"] if acct["day_start_equity"] else 0

        reason = None
        if dd >= lim["max_daily_loss_pct"] and not ks["tripped"]:
            _set(c, "kill_switch", {"tripped": True, "reason": f"daily loss {dd:.2%} >= limit", "ts": time.time()})
            _audit(c, "KILL_SWITCH_TRIPPED", {"reason": "daily loss limit", "loss": dd})
            ks = {"tripped": True}
        reducing = side == "SELL" and new_qty >= 0
        if ks["tripped"] and not reducing:
            reason = "kill switch is tripped (risk-reducing sells only)"
        elif new_qty < 0:
            reason = "would go short; this book is long-only"
        elif notional > lim["max_order_notional"]:
            reason = f"order notional ${notional:,.0f} > limit ${lim['max_order_notional']:,.0f}"
        elif not reducing and new_qty * px > lim["max_position_pct"] * acct["equity"]:
            reason = f"position would be {new_qty*px/acct['equity']:.1%} of equity > {lim['max_position_pct']:.0%}"
        elif side == "BUY" and notional > acct["cash"]:
            reason = f"insufficient cash (${acct['cash']:,.0f})"
        elif n_today >= lim["max_orders_per_day"]:
            reason = f"{n_today} orders today >= limit"

        if reason:
            _transition(c, oid, "NEW", "REJECTED", reason=reason)
            return {"id": oid, "status": "REJECTED", "reason": reason}
        if _get(c, "shadow_mode"):
            _transition(c, oid, "NEW", "SHADOW", reason="shadow mode: logged, not sent")
            return {"id": oid, "status": "SHADOW"}

        _transition(c, oid, "NEW", "ACCEPTED")
        slip = lim["slippage_bps"] / 1e4
        fill = round(px * (1 + slip) if side == "BUY" else px * (1 - slip), 4)
        cash = _get(c, "cash") - (fill * qty if side == "BUY" else -fill * qty) - lim["commission_per_share"] * qty
        row = c.execute("SELECT qty, avg_px FROM positions WHERE symbol=?", (symbol,)).fetchone()
        q0, a0 = (row["qty"], row["avg_px"]) if row else (0, 0.0)
        avg = (q0 * a0 + qty * fill) / new_qty if side == "BUY" and new_qty else (a0 if new_qty else 0.0)
        c.execute("INSERT INTO positions VALUES(?,?,?) ON CONFLICT(symbol) DO UPDATE SET qty=excluded.qty, avg_px=excluded.avg_px",
                  (symbol, new_qty, avg))
        _set(c, "cash", cash)
        _transition(c, oid, "ACCEPTED", "FILLED", fill_px=fill)
        return {"id": oid, "status": "FILLED", "fill_px": fill}


def rebalance_orders(plans: list[dict], prices: dict[str, float]) -> list[dict]:
    """Orders that move the paper book to the plan's share counts. Sells first, to free cash."""
    acct = account(prices)
    held = {p["symbol"]: p["qty"] for p in acct["positions"]}
    want = {pl["ticker"]: pl["shares"] for pl in plans}
    out = []
    for s in sorted(set(held) | set(want)):
        d = want.get(s, 0) - held.get(s, 0)
        if d:
            out.append({"symbol": s, "side": "BUY" if d > 0 else "SELL", "qty": abs(d),
                        "ref_px": prices.get(s), "notional": abs(d) * (prices.get(s) or 0)})
    out.sort(key=lambda o: o["side"] != "SELL")
    return out
