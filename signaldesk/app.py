"""Signal Desk - HTTP API + static UI."""
from __future__ import annotations

import math
import time
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agents, autotrade, freshness, notify, paper
from . import track as track_mod
from .backtest import (benchmarks, deflated_sharpe, drawdown, metrics, monthly_table,
                       rolling_sharpe, simulate)
from .config import UNIVERSE, settings
from .data import get_panel
from .execution import evidence_pack, signal_sheet, trade_plan
from .strategy import StrategyParams, wilder_rsi

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Signal Desk")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

STRESS = [  # historical replay windows (ML4T ch.19 stress testing)
    ("Aug 2015 CNY deval", "2015-08-10", "2015-08-25"),
    ("Q4 2018 selloff", "2018-10-01", "2018-12-24"),
    ("COVID crash", "2020-02-19", "2020-03-23"),
    ("COVID rebound", "2020-03-23", "2020-06-08"),
    ("2022 rate shock", "2022-01-03", "2022-10-12"),
    ("SVB / Mar 2023", "2023-03-08", "2023-03-17"),
]
# Configurations run while choosing the shipped defaults (see README). They are
# real trials on this data, so they count toward the Deflated Sharpe from the start.
BUILDER_TRIALS = 5


def _init_trials():
    with paper.db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS trials (key TEXT PRIMARY KEY, ts REAL, sr_daily REAL, sharpe REAL, source TEXT);
        CREATE TABLE IF NOT EXISTS peeks (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, key TEXT);
        """)
        if c.execute("SELECT COUNT(*) n FROM trials").fetchone()["n"] == 0:
            p = get_panel()
            for d in [dict(rebalance_days=5, band=0.02), dict(rebalance_days=21), dict(w_revert=0.0, rebalance_days=5, band=0.02),
                      dict(rebalance_days=21, band=0.04), dict(top_n=8, rebalance_days=10, band=0.03)]:
                prm = StrategyParams.from_dict(d)
                is_eq, _ = _split(simulate(p, prm)["equity"], prm.holdout_months)
                m = metrics(is_eq)
                c.execute("INSERT OR IGNORE INTO trials VALUES(?,?,?,?,?)",
                          (prm.key(), time.time(), m["sr_daily"], m["sharpe"], "builder"))


@app.on_event("startup")
def _startup():
    paper.init()
    _init_trials()


def _split(eq: pd.Series, months: int):
    boundary = eq.index[-1] - pd.DateOffset(months=months)
    return eq[:boundary], eq[boundary:]


_cache: OrderedDict = OrderedDict()


def _run(prm: StrategyParams):
    p = get_panel()
    key = (prm.key(), p.loaded_at)
    if key not in _cache:
        _cache[key] = simulate(p, prm)
        while len(_cache) > 12:
            _cache.popitem(last=False)
    return p, _cache[key]


def _series(s: pd.Series, nd=5):
    return [{"time": d.strftime("%Y-%m-%d"), "value": round(float(v), nd)} for d, v in s.items() if np.isfinite(v)]


def _clean(o):
    if isinstance(o, float):
        return None if not math.isfinite(o) else o
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


def J(o):
    return JSONResponse(_clean(o))


class BTReq(BaseModel):
    params: dict = {}
    unseal: bool = False


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/meta")
async def meta():
    p = get_panel()
    with paper.db() as c:
        n = c.execute("SELECT COUNT(*) n FROM trials").fetchone()["n"]
        peeks = c.execute("SELECT COUNT(*) n FROM peeks").fetchone()["n"]
    return J({"as_of": str(p.as_of.date()), "freshness": _fresh(p), "universe": UNIVERSE, "available": p.symbols,
              "defaults": StrategyParams().__dict__, "trials": n, "builder_trials": BUILDER_TRIALS,
              "peeks": peeks, "llm": await agents.llm_status()})


@app.post("/api/backtest")
def backtest(req: BTReq):
    prm = StrategyParams.from_dict(req.params)
    p, sim = _run(prm)
    eq = sim["equity"]
    is_eq, oos_eq = _split(eq, prm.holdout_months)
    boundary = is_eq.index[-1]
    m_is = metrics(is_eq, sim["turnover"], sim["weights"])

    with paper.db() as c:
        c.execute("INSERT OR IGNORE INTO trials VALUES(?,?,?,?,?)",
                  (prm.key(), time.time(), m_is["sr_daily"], m_is["sharpe"], "user"))
        srs = [r["sr_daily"] for r in c.execute("SELECT sr_daily FROM trials")]
        if req.unseal:
            c.execute("INSERT INTO peeks(ts,key) VALUES(?,?)", (time.time(), prm.key()))
        peeks = c.execute("SELECT COUNT(*) n FROM peeks").fetchone()["n"]
        my_peeks = c.execute("SELECT COUNT(*) n FROM peeks WHERE key=?", (prm.key(),)).fetchone()["n"]
    dsr = deflated_sharpe(m_is, srs)

    view = eq if req.unseal else is_eq
    bm = benchmarks(p, eq.index[0])
    bm_view = {k: (v if req.unseal else v[:boundary]) for k, v in bm.items()}
    costs = []
    for c_bps in (0, 2, 5, 10, 20, 40):
        s2 = simulate(p, prm, cost_bps=c_bps, comp=sim["comp"], score=sim["score"])
        costs.append({"bps": c_bps, "sharpe": metrics(_split(s2["equity"], prm.holdout_months)[0])["sharpe"]})

    w = sim["weights"].loc[view.index]
    cls = w.T.groupby(lambda s: UNIVERSE.get(s, "Other")).sum().T
    cls = cls.resample("ME").mean()
    stress = []
    for name, a, b in STRESS:
        row = {"name": name, "start": a, "end": b, "sealed": (not req.unseal) and pd.Timestamp(b) > boundary}
        if row["sealed"]:  # the window reaches into the holdout: don't leak it
            stress.append(row)
            continue
        for lbl, s in [("strategy", eq)] + list(bm.items()):
            seg = s[a:b]
            row[lbl] = float(seg.iloc[-1] / seg.iloc[0] - 1) if len(seg) > 2 else None
        stress.append(row)

    out = {
        "params": prm.__dict__, "boundary": str(boundary.date()), "sealed": not req.unseal,
        "start": str(eq.index[0].date()), "end": str(eq.index[-1].date()),
        "metrics": {"is": m_is, "oos": metrics(oos_eq, sim["turnover"], sim["weights"]) if req.unseal else None,
                    "bench_is": {k: metrics(v[:boundary]) for k, v in bm.items()},
                    "bench_oos": {k: metrics(v[boundary:]) for k, v in bm.items()} if req.unseal else None},
        "dsr": dsr, "peeks": peeks, "my_peeks": my_peeks,
        "equity": _series(view), "bench": {k: _series(v) for k, v in bm_view.items()},
        "drawdown": _series(drawdown(view)), "rolling_sharpe": _series(rolling_sharpe(view), 3),
        "monthly": monthly_table(view), "costs": costs,
        "alloc": {"dates": [d.strftime("%Y-%m-%d") for d in cls.index],
                  "classes": list(cls.columns), "values": cls.round(4).values.tolist()},
        "stress": stress,
        "returns_hist": np.histogram(view.pct_change().dropna().clip(-0.05, 0.05), bins=50, range=(-0.05, 0.05))[0].tolist(),
    }
    return J(out)


def _fresh(p):
    fr = freshness.check(p)
    st = autotrade.state()
    fr["last_job"] = st.get("freshness")            # what the 06:45 job saw, and its re-fetch attempts
    fr["alert"] = st.get("alert")
    fr["email"] = notify.configured()
    return fr


def _prices(p):
    return {s: float(p.raw_close[s].dropna().iloc[-1]) for s in p.symbols}


@app.post("/api/signals")
def signals(req: BTReq):
    prm = StrategyParams.from_dict(req.params)
    p, sim = _run(prm)
    rows = signal_sheet(p, prm, sim["comp"], sim["score"])
    acct = paper.account(_prices(p))
    plans = [trade_plan(p, r["symbol"], r["weight"], acct["equity"]) for r in rows if r["weight"] > 0]
    return J({"as_of": str(p.as_of.date()), "rows": rows, "plans": plans, "equity": acct["equity"],
              "gross": sum(r["weight"] for r in rows)})


@app.post("/api/chart/{symbol}")
def chart(symbol: str, req: BTReq):
    symbol = symbol.upper()
    prm = StrategyParams.from_dict(req.params)
    p, sim = _run(prm)
    if symbol not in p.symbols:
        raise HTTPException(404, "unknown symbol")
    f = (p.raw_close[symbol] / p.close[symbol])
    df = pd.DataFrame({"open": p.open[symbol] * f, "high": p.high[symbol] * f, "low": p.low[symbol] * f,
                       "close": p.raw_close[symbol], "volume": p.volume[symbol]}).dropna().iloc[-756:]
    c = df["close"]
    w = sim["weights"][symbol].reindex(df.index).fillna(0)
    held = w > 0.005
    marks = []
    for d, (a, b) in zip(df.index[1:], zip(held.shift(1).fillna(False).iloc[1:], held.iloc[1:])):
        if b and not a:
            marks.append({"time": d.strftime("%Y-%m-%d"), "kind": "entry"})
        elif a and not b:
            marks.append({"time": d.strftime("%Y-%m-%d"), "kind": "exit"})
    acct = paper.account(_prices(p))
    sheet = {r["symbol"]: r for r in signal_sheet(p, prm, sim["comp"], sim["score"])}
    plan = trade_plan(p, symbol, sheet.get(symbol, {}).get("weight", 0.0), acct["equity"])
    full = p.raw_close[symbol].dropna()
    return J({
        "symbol": symbol, "asset_class": UNIVERSE.get(symbol),
        "candles": [{"time": d.strftime("%Y-%m-%d"), "open": round(r.open, 4), "high": round(r.high, 4),
                     "low": round(r.low, 4), "close": round(r.close, 4)} for d, r in df.iterrows()],
        "volume": [{"time": d.strftime("%Y-%m-%d"), "value": float(v), "up": bool(cl >= o)}
                   for d, v, cl, o in zip(df.index, df["volume"], df["close"], df["open"])],
        "sma50": _series(full.rolling(50).mean().reindex(df.index), 4),
        "sma200": _series(full.rolling(200).mean().reindex(df.index), 4),
        "rsi": _series(wilder_rsi(full, 14).reindex(df.index), 2),
        "weight": _series(w, 4), "markers": marks, "plan": plan, "signal": sheet.get(symbol),
    })


@app.post("/api/debate/{symbol}")
async def debate(symbol: str, req: BTReq):
    symbol = symbol.upper()
    prm = StrategyParams.from_dict(req.params)
    p, sim = _run(prm)
    if symbol not in p.symbols:
        raise HTTPException(404, "unknown symbol")
    sheet = {r["symbol"]: r for r in signal_sheet(p, prm, sim["comp"], sim["score"])}
    wgt = sheet.get(symbol, {}).get("weight", 0.0)
    ev = evidence_pack(p, symbol, sim["comp"], sim["score"], wgt)
    plan = trade_plan(p, symbol, wgt, paper.account(_prices(p))["equity"])
    try:
        res = await agents.run_debate(ev, plan)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"agent desk failed: {e}") from e
    return J(res | {"evidence": ev})


@app.get("/api/debates")
def debates():
    return J(agents.recent_debates())


# ---------------------------------------------------------------- paper
class OrderReq(BaseModel):
    symbol: str
    side: str
    qty: int


class RebalReq(BaseModel):
    params: dict = {}
    multipliers: dict[str, float] = {}
    execute: bool = False


@app.get("/api/paper")
def paper_state():
    p = get_panel()
    fr = _fresh(p)
    if fr["level"] == "ok":  # keeps the record current if the timer missed a day; never at an old price
        paper.mark(str(p.as_of.date()), _prices(p))
    return J({"account": paper.account(_prices(p)), "freshness": fr, "orders": paper.orders(),
              "audit": paper.audit_log(), "equity": paper.equity_history(), "as_of": str(p.as_of.date()),
              "auto": autotrade.state()})


@app.get("/api/paper/track")
def paper_track(run: int | None = None):
    prm = StrategyParams()
    p, sim = _run(prm)
    is_eq, _ = _split(sim["equity"], prm.holdout_months)
    t = paper.track(run)
    return J({"run": t["run"], "current": t["current"], "runs": t["runs"],
              **track_mod.build(t["rows"], p, sim["equity"], is_eq)})


@app.post("/api/paper/auto")
def paper_auto(body: dict):
    return J(autotrade.set_enabled(bool(body.get("enabled"))))


@app.post("/api/paper/order")
def paper_order(o: OrderReq):
    p = get_panel()
    try:
        return J(paper.submit(o.symbol.upper(), o.side, o.qty, _prices(p), source="manual"))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/paper/rebalance")
def paper_rebalance(r: RebalReq):
    prm = StrategyParams.from_dict(r.params)
    p, sim = _run(prm)
    prices = _prices(p)
    acct = paper.account(prices)
    rows = signal_sheet(p, prm, sim["comp"], sim["score"])
    plans = []
    for row in rows:
        if row["weight"] <= 0:
            continue
        pl = trade_plan(p, row["symbol"], row["weight"], acct["equity"])
        mult = min(max(float(r.multipliers.get(row["symbol"], 1.0)), 0.0), 1.0)
        pl["shares"] = int(pl["shares"] * mult)
        plans.append(pl)
    orders = paper.rebalance_orders(plans, prices)
    if not r.execute:
        return J({"preview": orders})
    results = [paper.submit(o["symbol"], o["side"], o["qty"], prices, source="rebalance") | o for o in orders]
    return J({"results": results})


@app.post("/api/paper/kill")
def paper_kill(body: dict):
    p = get_panel()
    prices = _prices(p)
    paper.set_kill_switch(bool(body.get("tripped", True)), body.get("reason", "manual"))
    flattened = []
    if body.get("tripped", True) and body.get("flatten"):
        for pos in paper.account(prices)["positions"]:
            flattened.append(paper.submit(pos["symbol"], "SELL", pos["qty"], prices, source="kill-switch flatten"))
    return J({"ok": True, "flattened": flattened})


@app.post("/api/paper/shadow")
def paper_shadow(body: dict):
    paper.set_shadow(bool(body.get("on")))
    return {"ok": True}


@app.post("/api/paper/limits")
def paper_limits(body: dict):
    return J(paper.set_limits(body))


@app.post("/api/paper/reset")
def paper_reset():
    paper.reset_account()
    return {"ok": True}


@app.get("/api/risk")
def risk():
    p = get_panel()
    r = p.close.pct_change(fill_method=None).iloc[-60:]
    cols = [s for s in UNIVERSE if s in r.columns]
    corr = r[cols].corr().round(3)
    return J({"symbols": cols, "classes": [UNIVERSE[s] for s in cols], "corr": corr.values.tolist()})


def main():
    import uvicorn
    uvicorn.run("signaldesk.app:app", host=settings.host, port=settings.port, log_level="info")
