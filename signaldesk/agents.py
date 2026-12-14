"""The agent desk: a bull/bear debate and an Execution Trader review.

Design taken from the source repos:
  * ML4T ch.24 (07_adversarial_debate, 04_research_agent): two advocates argue
    from a shared evidence pack over two rounds; we track the probability gap
    and call consensus when it closes. A claim with no valid citation is
    dropped; an agent that cannot support a number abstains.
  * FinceptTerminal `trading_agent`: the Execution Trader "does not predict
    direction" and outputs a plan, not a confidence. Here the plan's numbers
    are computed in code (execution.trade_plan); the LLM may only choose
    EXECUTE / REDUCE / PASS (size x1, x0.5, x0) and write the note. Its output
    is clamped to that set - it cannot move a stop or invent a size.
Every call is traced (model, latency, tokens, cost) and the debate persisted.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import time

import httpx

from .config import settings
from .paper import db

SYSTEM_BASE = (
    "You are an analyst on a systematic ETF desk. You may ONLY use the numbered facts in the "
    "evidence pack; do not use outside knowledge of news, prices or events after the as-of date. "
    "Every claim must cite one or more fact keys exactly as written (e.g. \"ret_3m\"). "
    "The forecast target is P(the ETF's total return over the next 20 trading days is > 0). "
    "Anchor on base_rate_20d and move away from it only as far as the cited evidence justifies; "
    "short-horizon returns are mostly noise, so probabilities far from the base rate need strong evidence. "
    "If the evidence cannot support a view, set \"abstain\": true. Reply with ONE JSON object and nothing else."
)

OPEN_SCHEMA = (
    '{"probability_up": <0..1>, "abstain": <bool>, "thesis": "<one sentence>", '
    '"points": [{"claim": "<short>", "evidence": ["<fact key>", ...]}], '
    '"weakest_part_of_my_case": "<one sentence>"}'
)
REBUT_SCHEMA = (
    '{"probability_up": <0..1>, "abstain": <bool>, "rebuttal": "<2 sentences>", '
    '"concede": "<the opponent point you accept, or empty>", '
    '"points": [{"claim": "<short>", "evidence": ["<fact key>", ...]}]}'
)
TRADER_SYSTEM = (
    "You are the desk's Execution Trader. You do not predict direction and you never output a confidence. "
    "The strategy and risk engine have produced a trade plan; its entry, stop, target and size are fixed "
    "and you may not change them. Read the bull/bear debate and decide only: EXECUTE (size x1), "
    "REDUCE (size x0.5) or PASS (size x0). REDUCE or PASS only for a concrete, cited reason "
    "(e.g. the debate exposes a risk the sizing ignores, or no consensus on a marginal signal). "
    'Reply with ONE JSON object: {"verdict": "EXECUTE|REDUCE|PASS", "note": "<one line, max 25 words>", '
    '"evidence": ["<fact key>", ...]}'
)


def _parse(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON object in reply")
    return json.loads(m.group(0))


async def _call(client: httpx.AsyncClient, role: str, system: str, user: str, traces: list) -> dict:
    last_err = None
    for model in (settings.llm_model, settings.llm_fallback):
        t0 = time.perf_counter()
        try:
            r = await client.post(
                f"{settings.llm_base_url}/chat/completions",
                headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                json={"model": model, "max_tokens": 3000, "temperature": 0.3,
                      "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                timeout=settings.llm_timeout,
            )
            r.raise_for_status()
            body = r.json()
            content = body["choices"][0]["message"].get("content") or ""
            parsed = _parse(content)
            traces.append({"role": role, "model": model, "ms": round((time.perf_counter() - t0) * 1000),
                           "tokens": (body.get("usage") or {}).get("total_tokens"),
                           "cost": float(r.headers.get("x-litellm-response-cost") or 0),
                           "cached": bool(r.headers.get("x-litellm-cache-key")),
                           "ok": True, "raw": content[:4000]})
            return parsed
        except Exception as e:  # noqa: BLE001 - try the fallback, then surface
            last_err = e
            traces.append({"role": role, "model": model, "ms": round((time.perf_counter() - t0) * 1000),
                           "ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"})
    raise RuntimeError(f"{role}: all models failed ({last_err})")


def _clean(side: dict, keys: set[str]) -> dict:
    """Drop uncited claims and clamp the probability (ML4T: unsupported -> abstain)."""
    pts, dropped = [], 0
    for p in side.get("points") or []:
        ev = [k for k in (p.get("evidence") or []) if k in keys]
        if ev and p.get("claim"):
            pts.append({"claim": str(p["claim"])[:240], "evidence": ev})
        else:
            dropped += 1
    prob = side.get("probability_up")
    try:
        prob = min(max(float(prob), 0.01), 0.99)
    except (TypeError, ValueError):
        prob = None
    abstain = bool(side.get("abstain")) or prob is None or not pts
    return side | {"points": pts, "dropped_uncited": dropped, "probability_up": None if abstain else prob,
                   "abstain": abstain}


def _logodds_mean(ps: list[float]) -> float:
    z = sum(math.log(p / (1 - p)) for p in ps) / len(ps)
    return 1 / (1 + math.exp(-z))


async def run_debate(evidence: dict, plan: dict) -> dict:
    keys = {f["key"] for f in evidence["facts"]}
    pack = json.dumps(evidence, indent=1)
    traces: list = []
    async with httpx.AsyncClient() as client:
        def opening(stance):
            return (f"You are the {stance.upper()} advocate for {evidence['symbol']} ({evidence['asset_class']}). "
                    f"Make the strongest honest {stance} case.\n\nEVIDENCE PACK:\n{pack}\n\nReply as: {OPEN_SCHEMA}")
        bull_o, bear_o = await asyncio.gather(
            _call(client, "bull/open", SYSTEM_BASE, opening("bull"), traces),
            _call(client, "bear/open", SYSTEM_BASE, opening("bear"), traces))
        bull_o, bear_o = _clean(bull_o, keys), _clean(bear_o, keys)

        def rebut(stance, mine, theirs):
            return (f"You are the {stance.upper()} advocate for {evidence['symbol']}. Round 2.\n\n"
                    f"EVIDENCE PACK:\n{pack}\n\nYOUR OPENING:\n{json.dumps(mine)}\n\n"
                    f"OPPONENT'S OPENING:\n{json.dumps(theirs)}\n\n"
                    "Rebut their best point, concede anything they got right, and restate your probability "
                    f"(you may move it toward theirs if their evidence is better). Reply as: {REBUT_SCHEMA}")
        bull_r, bear_r = await asyncio.gather(
            _call(client, "bull/rebut", SYSTEM_BASE, rebut("bull", bull_o, bear_o), traces),
            _call(client, "bear/rebut", SYSTEM_BASE, rebut("bear", bear_o, bull_o), traces))
        bull_r, bear_r = _clean(bull_r, keys), _clean(bear_r, keys)

        finals = [x["probability_up"] for x in (bull_r, bear_r) if x["probability_up"] is not None]
        opens = [x["probability_up"] for x in (bull_o, bear_o) if x["probability_up"] is not None]
        gap_open = abs(opens[0] - opens[1]) if len(opens) == 2 else None
        gap_final = abs(finals[0] - finals[1]) if len(finals) == 2 else None
        consensus = gap_final is not None and gap_final <= 0.10
        p_agg = _logodds_mean(finals) if finals else None
        base = next((f["value"] for f in evidence["facts"] if f["key"] == "base_rate_20d"), None)

        trader_in = (f"TRADE PLAN (fixed):\n{json.dumps(plan)}\n\nDEBATE SUMMARY:\n"
                     + json.dumps({"bull_final": bull_r, "bear_final": bear_r, "consensus": consensus,
                                   "aggregate_probability_up": p_agg, "base_rate_20d": base})
                     + f"\n\nEVIDENCE PACK:\n{pack}")
        if plan.get("signal") != "LONG":
            trader = {"verdict": "PASS", "note": f"No plan to review: {plan.get('pass_reason') or 'no position'}.",
                      "evidence": [], "size_multiplier": 0.0}
        else:
            raw = await _call(client, "execution_trader", TRADER_SYSTEM, trader_in, traces)
            v = str(raw.get("verdict", "")).upper()
            v = v if v in ("EXECUTE", "REDUCE", "PASS") else "EXECUTE"
            trader = {"verdict": v, "note": str(raw.get("note", ""))[:200],
                      "evidence": [k for k in raw.get("evidence") or [] if k in keys],
                      "size_multiplier": {"EXECUTE": 1.0, "REDUCE": 0.5, "PASS": 0.0}[v]}

    result = {
        "symbol": evidence["symbol"], "as_of": evidence["as_of"], "ts": time.time(),
        "bull": {"open": bull_o, "rebut": bull_r}, "bear": {"open": bear_o, "rebut": bear_r},
        "gap_open": gap_open, "gap_final": gap_final, "consensus": consensus,
        "p_aggregate": p_agg, "base_rate": base, "trader": trader, "plan": plan,
        "traces": traces, "cost": sum(t.get("cost") or 0 for t in traces),
        "latency_ms": sum(t["ms"] for t in traces if t["ok"]),
    }
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS debates (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, symbol TEXT, body TEXT)")
        cur = c.execute("INSERT INTO debates(ts,symbol,body) VALUES(?,?,?)", (result["ts"], result["symbol"], json.dumps(result)))
        result["id"] = cur.lastrowid
    return result


def recent_debates(limit: int = 20) -> list[dict]:
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS debates (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, symbol TEXT, body TEXT)")
        return [json.loads(r["body"]) | {"id": r["id"]}
                for r in c.execute("SELECT id, body FROM debates ORDER BY id DESC LIMIT ?", (limit,))]


async def llm_status() -> dict:
    """Read the catalogue and check our model is IN it: /v1/models answers 200 even when a name 404s."""
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(f"{settings.llm_base_url}/models",
                                 headers={"Authorization": f"Bearer {settings.llm_api_key}"}, timeout=10)
            ids = {m["id"] for m in r.json().get("data", [])}
        return {"ok": settings.llm_model in ids, "model": settings.llm_model,
                "fallback": settings.llm_fallback, "fallback_ok": settings.llm_fallback in ids,
                "catalogue_size": len(ids)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "model": settings.llm_model, "error": str(e)[:200]}
