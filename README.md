# Signal Desk

A trading-algorithm workstation built from what three repos do best:

| Source | What it contributes |
|---|---|
| [FinceptTerminal](https://github.com/Fincept-Corporation/FinceptTerminal) | the **Execution Trader** protocol (1.5×ATR stop, ≤1% risk, 2:1 target, 10× ADV liquidity gate), the IBS mean-reversion alpha, the guardrails approach to agent output |
| [machine-learning-for-trading, 3rd ed.](https://github.com/stefan-jansen/machine-learning-for-trading) | the evidence boundary (sealed holdout), the Deflated Sharpe Ratio, next-open fill protocol, cost cliff, stress replay, bull/bear adversarial debate with abstention, SafeBroker + order state machine |
| [awesome-quant](https://github.com/wilsonfreitas/awesome-quant) | TradingView Lightweight Charts, metric conventions (empyrical/quantstats), TradingAgents as a design cross-check, and the "next tools" list on the Toolbox tab |

Research and **paper simulation only**: nothing here reaches a broker.

**New here? Read the [User Guide](docs/GUIDE.md)**: what every page does, in plain terms and in depth.

## The algorithm

A long-only, cross-asset ETF allocator over 40 liquid ETFs from market-lab's Parquet lake.

1. **Signals** (each in [-1, 1], computed at the close of day *t*):
   - *Trend*: 1/3/6/12-month returns ÷ their vol-implied standard error, through tanh.
   - *Mean reversion*: 5-day oversold z-score + internal bar strength. Bullish reversion is
     only allowed above the 200-day average (buy pullbacks in uptrends, not falling knives).
   - *Cross-sectional rank*: 12-1 momentum ranked across the universe.
2. **Composite** = weighted mix → top-N above a threshold → weights ∝ score / vol, capped per name.
3. **Vol target**: scale the book to a target vol from a 60-day covariance; gross capped; rest in cash.
4. **Execution**: decide at the close, trade at the next open; a no-trade band skips small trades;
   proportional costs on traded notional.

Defaults: trend 0.5 / revert 0.2 / rank 0.3, 6 names, 10% vol, 10-day rebalance, 3% band, 5 bps.
Five configurations were run while choosing them. They are seeded into the trial log, so the
Deflated Sharpe counts them from the first page load.

**Honest result:** in-sample (2011 → Dec 2024) Sharpe ≈ 0.55, max DD ≈ −22% on the 40-fund
universe (0.59 / −20% on the original 26; the ten country and four factor ETFs did not help and were
kept anyway rather than pruned to fit). That is below SPY
buy-and-hold (0.85) and the 60/40 (0.72) on Sharpe, with about half SPY's drawdown. The edge
roughly halves at 20 bps/side. The app shows this rather than tuning it away.

## The tabs

| Tab | What it does |
|---|---|
| Strategy | KPI tiles vs SPY & 60/40, Deflated Sharpe with live trial count, log equity curve, allocation by asset class, rolling Sharpe, monthly heatmap. The last *N* months are **sealed**, and every unseal is logged as a peek. |
| Signals & Plans | today's signal sheet (trend / revert / rank bars, sparklines, target weights) and Execution Trader tickets |
| Chart | candles + SMA50/200, strategy entries/exits, ATR stop & 2R target lines, RSI, the strategy's weight over time |
| Agent Desk | bull & bear argue from a numbered evidence pack over two rounds. Uncited claims are dropped, the probability gap and log-odds aggregate are plotted against the base rate, and the Execution Trader can only EXECUTE / REDUCE / PASS (size ×1 / ×0.5 / ×0). Full call trace with cost. |
| Paper Book | SafeBroker-style simulated broker: kill switch (manual or auto on daily loss), shadow mode, position/order/daily-loss limits, explicit order state machine, append-only audit log, rebalance-to-strategy using the agent-desk multipliers, a scheduled **auto-rebalance** on the backtest's own calendar (switchable), and a **live track record** of the book against SPY, 60/40, the backtest over the same dates and the backtest's ±1σ promise |
| Risk | VaR/CVaR, underwater curve, cost sensitivity, crisis replay, return distribution, 60-day correlation matrix |
| Toolbox | what was taken from each repo and where it lives, and what to add next |

Keys: `1`–`7` switch tabs, `R` runs the backtest.

## Run

```bash
uv sync
.venv/bin/signaldesk                  # http://localhost:8140
.venv/bin/python -m pytest -q         # 29 tests: no look-ahead, next-open timing, caps, DSR, broker guards, agent hygiene, auto-rebalance, track record, data freshness
```

Config (env or `.env`, mode 600): `SD_LLM_API_KEY`, `SD_LLM_BASE_URL` (default: the homelab
LiteLLM), `SD_LLM_MODEL` (default `openrouter/deepseek/deepseek-v4-flash`), `SD_LLM_FALLBACK`
(`qwen3.8-27b`), `SD_LAKE_DIR`, `SD_DATA_DIR`, `SD_PORT`.

The header's agent pill reads the proxy's model **catalogue** and checks that the configured name is
in it. `/v1/models` answers 200 even when a model has been retired.

Deployed as `deploy/signal-desk.service` (systemd, port 8140).

**Auto-rebalance** (paper only): `deploy/signal-desk-autorebalance.timer` runs
`.venv/bin/signaldesk-autorebalance` weekdays at 06:45, after market-lab's 02:15 lake top-up. It trades
the paper book to the default strategy only on the backtest's decision bars (every `rebalance_days`
bars from the backtest's first bar), once per bar, through the same guarded broker. `--dry-run` shows
the orders; `--force` trades now.
Switch it off on the Paper Book tab.

**Track record:** the same job marks the paper book at each daily close (table `track`, one row per bar,
even with auto-rebalance off; opening the Paper Book tab also marks it, so a missed morning is filled in
while the bar is still the latest). `/api/paper/track` lines it up with SPY and 60/40 (price returns,
like the book), the default backtest over the same dates (implementation shortfall), and a ±1σ cone
from the in-sample backtest. Reset account ends the run and starts a new one; marks are never deleted.

**Data freshness** (`signaldesk/freshness.py`): market-lab's lake job exits 0 even when downloads fail,
and the panel loader forward-fills short gaps, so a single ETF missing a day used to be invisible. The
06:45 job compares every ETF's newest *real* bar (`Panel.last_bar`, taken before the fill) with the
last NYSE session that should have landed (`signaldesk/sessions.py`, rule-based holidays), or the
newest bar any ETF has, whichever is later. ETFs that are behind get re-fetched through market-lab
(`bulk_ingest.py 10d 50 --symbols ...`), twice, 90 s apart. If any are still behind, it logs
`DATA_STALE`, skips the mark and any trades, emails an alert and exits 1. It sends one email per problem
and an all-clear when the data recovers. The header data pill turns amber (one session behind) or red
(two or more, a missing ETF, or all of them), and the Paper Book tab names the ETFs. Page views don't
mark while data is behind.

Email goes over SMTP (`signaldesk/notify.py`). With Gmail, create an app password (Google Account →
Security → 2-Step Verification → App passwords) and add to `.env`:

```
SD_SMTP_USER=you@gmail.com
SD_SMTP_PASSWORD=xxxx xxxx xxxx xxxx
# SD_ALERT_TO=...   defaults to SD_SMTP_USER
```

then run `.venv/bin/signaldesk-alert-test` to check. Unconfigured is not an error: the alert is logged
as `ALERT_NOT_SENT` and the dashboard says so.

## Known limits

- Daily bars only, so paper fills are simulated at the last close ± slippage, not a live quote.
- Cash earns 0 in the backtest (understates a T-bill-funded book by the cash share × the rate).
- Before 2015 the lake has only SPY/QQQ/TLT/GLD, so 2011–2014 runs on a 4-asset universe.
- LiteLLM caches identical prompts. Re-running a debate on the same evidence replays the same
  answer, marked CACHED in the trace.
