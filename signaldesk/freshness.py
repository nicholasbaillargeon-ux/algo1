"""Is every ETF's newest price the bar it should be? If not, try to fix it, then say so loudly.

The lake job (market-lab, 02:15) reports success even when some downloads fail, and the panel
loader forward-fills short gaps, so one ETF missing a day used to be invisible: the book was
valued and traded at the previous close. This module compares each ETF's newest *real* bar
(Panel.last_bar, taken before the fill) with the last NYSE session that should be in the lake.

Levels: ok; warn = some ETFs one session behind; crit = any ETF two or more sessions behind,
missing from the lake, or every ETF behind (the lake job itself failed).
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

import pandas as pd

from .config import UNIVERSE
from .sessions import last_session_before, sessions_between

# The lake job starts 02:15 (+ up to 10 min jitter) and takes ~12 min. Before this hour, last
# night's bar isn't expected yet, so the check looks one session further back.
READY_HOUR = 4
MARKETLAB = Path(os.environ.get("SD_MARKETLAB_DIR", str(Path.home() / "market-lab")))


def expected_bar(now=None) -> pd.Timestamp:
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now()
    day = now.normalize()
    if now.hour < READY_HOUR and now != day:  # a bare date means "after the lake job"
        day -= pd.Timedelta(days=1)
    return last_session_before(day)


def check(p, now=None) -> dict:
    # The bar every ETF must have: the expected session, or a newer one if any ETF already has it,
    # since the book is marked at the panel's newest bar and a lagging ETF would be valued stale.
    exp = max([expected_bar(now), *p.last_bar.values()])
    behind = []
    for s in UNIVERSE:
        lb = p.last_bar.get(s)
        if lb is None:
            behind.append({"symbol": s, "last": None, "sessions": None})
            continue
        n = sessions_between(lb, exp)
        if n > 0:
            behind.append({"symbol": s, "last": str(lb.date()), "sessions": n})
    if not behind:
        level = "ok"
    elif len(behind) == len(UNIVERSE) or any(b["sessions"] is None or b["sessions"] >= 2 for b in behind):
        level = "crit"
    else:
        level = "warn"
    syms = [b["symbol"] for b in behind]
    if level == "ok":
        summary = f"all {len(UNIVERSE)} ETFs have the {exp.date()} bar"
    elif len(behind) == len(UNIVERSE):
        summary = f"no ETF has the {exp.date()} bar: the nightly lake job probably failed"
    else:
        summary = f"{len(behind)} of {len(UNIVERSE)} ETFs lack the {exp.date()} bar: {', '.join(syms[:8])}{', …' if len(syms) > 8 else ''}"
    return {"level": level, "expected": str(exp.date()), "behind": behind, "summary": summary,
            "checked_at": time.time()}


def refetch(symbols: list[str], days: int = 10, timeout: int = 600) -> dict:
    """Re-download just these symbols through market-lab's ingest (upserts into the lake)."""
    py, script = MARKETLAB / ".venv/bin/python", MARKETLAB / "scripts/bulk_ingest.py"
    if not symbols:
        return {"ok": True, "detail": "nothing to fetch"}
    if not (py.is_file() and script.is_file()):
        return {"ok": False, "detail": f"market-lab not found at {MARKETLAB}"}
    try:
        r = subprocess.run([str(py), str(script), f"{days}d", "50", "--symbols", ",".join(symbols)],
                           cwd=MARKETLAB, capture_output=True, text=True, timeout=timeout)
        tail = (r.stdout.strip().splitlines() or [""])[-1]
        m = re.search(r"stored=(\d+)", tail)
        stored = int(m.group(1)) if m else 0
        # Exit 0 only means the script ran. A symbol Yahoo returned nothing for, or whose bars failed
        # market-lab's validation (e.g. a preliminary bar with high < open), counts as skipped.
        ok = r.returncode == 0 and stored == len(symbols)
        detail = f"stored {stored} of {len(symbols)}" + ("" if ok else " (Yahoo returned no usable bars for the rest)")
        return {"ok": ok, "stored": stored, "detail": detail if m else (tail or r.stderr.strip()[-300:])}
    except subprocess.TimeoutExpired:
        return {"ok": False, "detail": f"re-fetch timed out after {timeout}s"}


def report(fr: dict, attempts: list[dict]) -> str:
    """Plain-text body for the alert email."""
    lines = [fr["summary"].capitalize() + ".", ""]
    if fr["behind"]:
        lines.append("Behind:")
        lines += [f"  {b['symbol']:<5} newest bar {b['last'] or 'missing from the lake'}"
                  + (f"  ({b['sessions']} session{'s' if b['sessions'] != 1 else ''} behind)" if b["sessions"] else "")
                  for b in fr["behind"]]
        lines.append("")
    for i, a in enumerate(attempts, 1):
        lines.append(f"Re-fetch attempt {i}: {'ok' if a['ok'] else 'failed'} · {a['detail']}")
    lines += ["",
              "What happened: the 06:45 job skipped today's track-record mark and any rebalance, rather",
              "than value or trade the book at an old price. It will try again tomorrow morning.",
              "",
              "Check: journalctl -u marketlab-lake.service --since today",
              "Fix by hand: ~/market-lab/.venv/bin/python ~/market-lab/scripts/bulk_ingest.py 10d 50 --symbols "
              + ",".join(b["symbol"] for b in fr["behind"]),
              "then: sudo systemctl start signal-desk-autorebalance.service",
              "",
              "Dashboard: http://192.168.1.149:8140 (Paper Book tab)"]
    return "\n".join(lines)
