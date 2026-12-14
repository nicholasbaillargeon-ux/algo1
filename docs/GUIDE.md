# Signal Desk: User Guide

What every page does, in plain terms and in depth.

> Numbers in this guide come from a fresh run on **2026-12-14**: data through **2026-12-11**,
> default settings on the 40-fund universe, holdout sealed, all 15 tests passing at the time. They will drift as new data arrives
> and as settings change.

---

## Start here: what Signal Desk is

**Simplest terms:** Signal Desk is a control room for one trading strategy. The strategy decides which of 40 investment funds to own and how much of each. The app shows how that strategy would have done in the past, what it wants to own today, and what two AI analysts think of it. It also lets you practise trading it with $100,000 of fake money.

**In more depth:** the strategy trades only **ETFs** (exchange-traded funds). An ETF is one ticker that holds a basket of things: all US stocks (SPY), US healthcare companies (XLV), long-term US government bonds (TLT), gold (GLD), and so on. The 40 ETFs cover US stocks, factor tilts (momentum, value, quality, low volatility), international stocks including ten single countries, US sectors, bonds, credit, commodities and real estate. Spreading across these asset classes is what lets the strategy dodge some crashes.

Every trading day, at the close, the strategy scores each ETF using three questions:

1. **Trend:** has this fund been rising steadily over the last 1, 3, 6 and 12 months? Things that have been going up tend to keep going up for a while.
2. **Mean reversion:** has it dropped sharply in the last few days *while still in a long-term uptrend*? Short, sharp dips in healthy uptrends tend to bounce. It deliberately ignores dips in funds that are already in a downtrend ("don't catch a falling knife").
3. **Cross-sectional rank:** compared with the other 25 funds, where does it rank on 12-month performance?

It blends the three scores, buys the top-scoring funds, and sizes them so the whole portfolio swings about 10% a year. Calmer funds get bigger positions and jumpier funds get smaller ones. Whatever isn't invested sits in cash.

**The one rule that matters most:** the strategy decides using the *closing* price and trades at the *next morning's opening* price. It never uses information it couldn't have had at the time. A test checks this automatically: deleting the last 60 days of data must not change a single past result. It passes.

**The honest headline (2011–2024, holdout sealed):**

| | Strategy | SPY (S&P 500) | 60/40 stocks/bonds |
|---|---|---|---|
| Yearly return (CAGR) | 5.1% | 13.9% | 6.2% |
| Sharpe ratio (return per unit of risk) | 0.55 | 0.85 | 0.72 |
| Worst fall from a peak | −22.0% | −33.7% | −21.0% |

So the strategy is **safer than the S&P 500 but earns much less, and is slightly worse than a plain 60/40 portfolio**. It's a working, honest system, not a money machine. The app is built so you can see that, not hide it.

### The parts that are on every page

**The left sidebar** holds the strategy's settings. They apply to every page.

| Setting | Simplest meaning | Default |
|---|---|---|
| Trend / Mean reversion / Cross-sectional rank | How much each of the three questions counts. The coloured bar shows the mix. | 50% / 20% / 30% |
| Max holdings | The most funds it will own at once | 6 |
| Entry threshold | How good a score must be before it buys (higher = pickier) | 0.10 |
| Target volatility | How much the portfolio should swing per year | 10% |
| Max single weight | The biggest share any one fund can take | 30% |
| Max gross exposure | Total invested; 1.0× means no borrowing | 1.0× |
| Rebalance every | How often it re-checks and trades | 10 days |
| No-trade band | Skip trades smaller than this. It avoids paying fees to nudge a position slightly. | 3% |
| Cost per side | Trading cost assumed on every buy and sell | 5 bps (0.05%) |
| Holdout | How many recent months are hidden from you (see Page 1) | 24 months |
| Universe | Click a fund to exclude it. Struck-through means excluded. | all 40 |

Press **Run backtest** (or the `R` key) after changing anything. Your settings are remembered in your browser. **Reset to defaults** puts everything back.

**The status pills, top right:**
- **data:** the date of the last price bar. market-lab's data refreshes nightly at 02:15.
- **agents:** which AI model the Agent Desk uses. Green means the model is confirmed available on the AI proxy, not merely that the proxy answers.
- **trials:** how many different setting combinations have ever been tested. This matters (see Page 1).
- **holdout:** SEALED, or OPEN with a count of how many times it has been peeked at.
- **kill switch:** ARMED (normal) or TRIPPED (paper trading frozen).

**Keyboard:** `1`–`7` jump between pages and `R` runs the backtest. Hover over almost anything (chart points, heatmap cells, ⓘ icons, small coloured tags) for an explanation or exact value.

---

## Page 1 — Strategy

**Simplest terms:** the report card. If you had run this strategy since 2011, how would you have done, and how does that compare with just buying the S&P 500?

### What's on the page, top to bottom

**1. The holdout banner (the lock).**
The most recent 24 months of history are **hidden on purpose**. Here's why. If you tweak settings while watching the results, you will always find a combination that looks great on the past, because you are fitting to noise. The only fair test is data you never looked at while tweaking. So the app hides the end of the data until you're done.
- **Unseal holdout** reveals those 24 months. The app asks you to confirm, then logs it as a "peek". The banner turns amber, and every tile shows a second amber "holdout" number.
- After you peek, any further tweaking makes the hidden period useless as a test, because you've now seen it. The peek counter keeps you honest. It currently reads **1**, from a check during the build on the original 26-fund universe (holdout Sharpe was ≈0.57, close to the 0.60 in-sample there, which is a good sign). The holdout has not been opened since the country and factor funds were added.
- **Re-seal** hides the period again, but the peek stays counted.
- The thin bar shows the split: blue is the period you're tuning on, striped is the hidden period.

**2. The seven score tiles.** Each tile's small grey text shows SPY and 60/40 for comparison.

| Tile | Simplest meaning | Current value |
|---|---|---|
| **CAGR** | Average yearly growth | +5.1% |
| **Sharpe** (highlighted) | Return earned per unit of bumpiness. Above 1 is very good, around 0.5 is ordinary. | 0.55 |
| **Deflated Sharpe** | The probability the strategy is *genuinely* good rather than a lucky pick from all the settings you've tried. 95%+ is the usual bar. | 96.6% over 8 trials |
| **Max drawdown** | The worst peak-to-bottom fall you would have sat through | −22.0% |
| **Volatility** | How much it swings per year. It should sit near the target. | 9.9% (target 10%) |
| **Turnover / yr** | How much of the portfolio is traded per year, and what that costs | 4.8× a year ≈ 0.48% per year in fees |
| **Avg gross** | How invested it is on average; the rest is cash | 75% |

**More on the Deflated Sharpe.** Imagine flipping a coin 10 times: getting 8 heads is impressive. Now imagine 200 people each flipping 10 times: someone getting 8 heads is expected. Testing 200 strategy settings and keeping the best one is the second situation. This tile counts every distinct setting combination ever run (the **trials** pill) and raises the bar accordingly. On a fresh install there are six: five settings tried when choosing the defaults, plus the defaults themselves. This install shows eight, because the defaults on the old 26-fund universe and one other run from before the universe grew still count. Changing the universe counts as a new trial, the same as changing any other setting. Each new combination you run adds one. Re-running the same settings doesn't. The meter is green at 95% and above, amber from 80%, and red below.

**3. Equity curve (the main chart).** This is what $1 invested in January 2011 would have grown to. Blue is the strategy, orange is SPY, and teal is 60/40. The legend shows each line's value at the point you hover over. The **log scale** box (on by default) makes equal percentage moves look equally tall, which is the fair way to compare over 14 years. Drag to pan and scroll to zoom. If you've unsealed, the hidden period is tinted amber and marked "holdout".

**4. Allocation by asset class.** This is a stacked picture of what the strategy owned each month: US stocks, international stocks, sectors, bonds, credit, commodities and real estate. The empty space above the stack is cash. Hover to see the exact mix for any month. Use it to see the strategy *shift*, for example out of stocks in 2020 and 2022.

**5. Rolling 6-month Sharpe.** This answers "how well was it working *at that time*?". Above zero (blue) the strategy was earning more than its bumpiness justified; below zero (red) it was struggling. Every strategy has bad stretches. This chart shows how long and how deep they get.

**6. Monthly returns heatmap.** One cell per month and one row per year, with the full-year total on the right. Blue means a gain, red a loss, and a deeper colour a bigger move. Hover for the exact figure. It shows consistency at a glance: lots of pale cells with few deep red ones is what you want.

**How to use it:** change one or two settings, run, and compare. Expect most changes to make little difference, and treat a big improvement with suspicion, since the Deflated Sharpe will tell you whether it's real. When you're completely done tuning, unseal the holdout *once* for the real verdict.

---

## Page 2 — Signals & Plans

**Simplest terms:** what does the strategy want to own *right now*, and exactly how would you place each trade?

### Top tiles

| Tile | Meaning | Current |
|---|---|---|
| Gross exposure | How much of the account it wants invested | 79.1% |
| Positions | How many funds it wants (out of the max) | 6 of 6 |
| Cash | The rest, held in cash | 20.9% |
| Largest weight | The biggest single position | XLV (healthcare) 23% |
| Paper equity | The practice account's value, used to size the tickets | ≈$99,984 |

### The signal sheet (the big table)

One row per ETF, sorted best score to worst, all as of the last close. **Rows with a blue left edge are ones the strategy wants to own.** Faded rows are funds excluded in the sidebar.

| Column | Meaning |
|---|---|
| ETF | Ticker and asset class |
| Last, 1D, 1M, 12M | Latest price; change over 1 day, 1 month and 12 months (blue up, red down) |
| 3M | A tiny 3-month price chart (blue if it ended higher, red if lower) |
| **Trend / Revert / Rank** | The three scores as small bars from a centre line. Right and blue is bullish, left and red is bearish. A longer bar means a stronger signal. Hover for the number. |
| **Composite** | The blended score from −1 to +1 that the strategy ranks by |
| **Target weight** | How much of the portfolio it wants in this fund |
| ◫ ⚖ | ◫ opens this fund on the Chart page; ⚖ sends it to the Agent Desk |

**Picks as of 2026-12-11:** XLV (healthcare) 23.0%, XLP (consumer staples) 22.8%, USMV (US low-volatility stocks) 16.4%, XLE (energy) 7.4%, USO (oil) 6.3%, EWY (South Korea) 3.1%. Reading the bars explains them. Healthcare, staples and low-volatility stocks have just dipped inside a healthy uptrend (strong **Revert**), while oil, energy and Korea have some of the best 12-month records (strong **Rank**). Korea gets a small slice because it is very jumpy (63% a year), and positions shrink as volatility rises. Value (VLUE) and Taiwan (EWT) rank well too but miss the cut because their trend has turned down. Broad stocks (SPY, QQQ) score negative because their short-term trend has turned down.

### Trade tickets (Execution Trader)

One card per position the strategy wants. Each card is a complete, ready-to-place order. The rules come from FinceptTerminal's "Execution Trader" agent, but here they're **calculated in code**, so the numbers are exact and repeatable.

| Line | Meaning | How it's calculated |
|---|---|---|
| ENTRY | Buy price | Last close; the order type is "market-on-open" (buy at the next open) |
| STOP | Where you'd cut the loss | Entry − 1.5 × ATR. ATR is the fund's average daily price range over 20 days, so a jumpy fund gets a wider stop. |
| TARGET | Where you'd take profit | Entry + 2 × the stop distance: risk $1 to make $2 (R:R 2) |
| SIZE | Shares, dollars, % of account | The *smaller* of the strategy's target weight and the size that puts at most 1% of the account at risk |
| RISK | What you lose if the stop is hit | Shares × stop distance; never above 1% of the account |
| BINDS | Which limit set the size | "vol-target allocation" or "1% risk budget" |
| ADV 30D | Average dollars traded per day in this fund | Must be at least 10× your position, or the ticket says **PASS** (too illiquid to trade cleanly) |
| DESK | Shown only if the Agent Desk changed the size | e.g. "size ×0.5" |

The small bar at the top of each card is a picture of the trade: red from stop to entry (what you risk), blue from entry to target (what you aim for), and the white tick is the entry. Example: **XLV**, buy 128 shares at $179.46 ($22,971, 23.0%), stop $174.59, target $189.20, risking $624 (0.62%).

---

## Page 3 — Chart

**Simplest terms:** a close-up of one fund: its price, where the strategy bought and sold it, and today's trade plan drawn on the chart.

**Pick a fund** from the dropdown, or press ◫ on the Signals page.

### Three stacked charts that scroll and zoom together

**1. Price chart (top).** Each candle is one day. Its body runs from the open to the close (blue if the day closed higher, red if lower), and the thin wicks show the high and low. Prices here are the real traded prices, not dividend-adjusted. Also on the chart:
- **Orange line:** 50-day average price (the medium-term trend).
- **Teal line:** 200-day average price (the long-term trend). The mean-reversion signal only buys dips while the price is above this line.
- **Faint bars at the bottom:** daily trading volume.
- **▲ "in"** is where the strategy started holding the fund; **▼ "out"** is where it sold out.
- **Dashed lines** (only if the strategy wants this fund today): red is the stop and blue is the target from the trade ticket.
- The legend at the top right shows the open, high, low and close plus both averages for whichever day you hover.

**2. RSI(14), middle.** A 0–100 gauge of how hard a fund has been bought or sold lately. Above 70 is often "overheated" and below 30 "washed out". The dashed lines mark 30 and 70.

**3. Strategy weight, bottom.** How much of the portfolio the strategy held in this fund each day. Flat at 0% means not owned. Lining this up with the price chart shows *when* the strategy chose to hold it and whether that worked.

### The two cards below

- **Signal breakdown:** this fund's Trend, Mean reversion, Rank and Composite scores as bars and numbers, with a one-line reminder of what each measures, plus its target weight.
- **Trade ticket:** the same ticket as on the Signals page. If the strategy doesn't want the fund, it shows **PASS** and the reason (e.g. "strategy holds no position").

The view opens on roughly the last year. Drag left for up to 3 years of history, and scroll to zoom.

---

## Page 4 — Agent Desk

**Simplest terms:** two AI analysts argue about one fund, one making the case for (bull) and one against (bear). A third AI, the trader, then decides whether to place the strategy's trade at full size, half size, or not at all. The AIs **cannot invent numbers or change the trade plan**; they can only argue about facts they're given.

### How to use it

Pick a fund (it defaults to the strategy's biggest position), then press **Convene desk**. It makes five AI calls and takes about 10 seconds, at a cost of roughly $0.0008 per session.

### The five steps (the numbered strip)

1. **Evidence pack.** The app computes about 22 numbered facts about the fund, such as `ret_1m` (1-month return), `rsi2`, `dist_sma200` (distance from the 200-day average), `vol_20d` (recent volatility) and `base_rate_20d` (historically, how often this fund rose over any 20-day stretch). **These are the only facts the AIs may use.** They can't bring in news or outside knowledge.
2. **Opening.** The bull and the bear each write their case at the same time. Each states a probability that the fund will be **up 20 trading days from now** and backs every claim with fact keys.
3. **Rebuttal.** Each reads the other's case, rebuts its best point, **concedes** anything it got right, and restates its probability. It may move toward the other side if the evidence is better.
4. **Consensus check.** If the two final probabilities are within 10 points of each other, that's "consensus"; otherwise "no consensus".
5. **Execution Trader.** Reads the debate and the fixed trade ticket and chooses **EXECUTE** (×1), **REDUCE** (×0.5) or **PASS** (×0). It must give a reason that cites facts. It cannot move the stop, the target or the size; it can only scale the size by one of those three factors.

### Reading the results

**Bull column (blue, left) and bear column (red, right).** The big number is the final probability. Round 1 shows the opening thesis and each claim with grey **fact chips**; hover a chip to see the real value. "Weakest part of my case" is each side being made to admit its soft spot. Round 2 shows the rebuttal, the new claims, and an amber "Concedes" box.

**Badges you may see:**
- **"N uncited dropped":** claims that didn't cite a real fact key were thrown out automatically.
- **ABSTAINED:** the AI couldn't support a number, so it gave none, which is the honest answer when evidence is thin.

**The centre column:**
- **Probability gap gauge:** a 0–100 line. Blue dots are the bull and red dots the bear; a hollow dot is their opening and a filled dot their final, so you can see who moved. The dashed **"base"** line is the historical odds that this fund is up over 20 days, the "know nothing" answer. The white ◆ is the two final views blended. Note that **closing the gap means they agreed, not that they're right.**
- **Consensus pills:** the gap now versus the gap at the opening.
- **Verdict card:** EXECUTE, REDUCE or PASS, the resulting share count, the trader's one-line reason and the facts it cited. **Apply ×N to the paper rebalance** saves this sizing, so the Paper Book's rebalance uses it, and the ticket on Page 2 shows a DESK line.
- **Evidence pack:** the full list of facts the AIs were given, with values.

### The bottom cards

- **Call trace:** every AI call: role, model, time taken, tokens and cost. Green OK means it succeeded (hover to read the raw reply) and red FAIL shows the error. If the main model fails, the app tries a backup model (Qwen on the local GPU box). **CACHED** means the AI proxy replayed an earlier identical answer. That happens when you re-run the same fund on the same day, which keeps results reproducible.
- **Recent sessions:** every past debate is saved. Click a row to reopen it.

**Why it's built this way:** language models sound confident whether or not they're right. So here they can only cite facts the app has verified, unsupported claims are deleted, and their power over money is capped at "halve" or "skip". They add a second opinion without being able to override the numbers.

---

## Page 5 — Paper Book

**Simplest terms:** a practice brokerage account with $100,000 of fake money, plus the safety systems a real trading system needs. Nothing here touches a real broker.

### Top tiles

Equity (total value), Cash, Day P&L (today's gain or loss), Total P&L (since the account started) and Invested (% in positions).

### Price data warning (only when something is wrong)

**Simplest terms:** a yellow or red bar at the top of this page means some ETFs don't have the latest closing price, so the account isn't being valued or traded until they do.

- **Yellow:** some ETFs are one trading day behind. Usually Yahoo Finance was slow or rate-limited, or sent a bad price that market-lab rejected. It normally fixes itself at the next nightly download.
- **Red:** an ETF is two or more days behind, is missing entirely, or *every* ETF is behind (the nightly download failed).
- It lists each lagging ETF and its last price date, the result of the last re-download, and how long the data has been behind.
- The **data** indicator at the top right of every page shows the same thing: green, yellow or red, with "N behind".

### Live track record (big chart, under the tiles)

**Simplest terms:** how the practice account has done since it started, next to what you'd have made just buying SPY or a 60/40 mix, and next to what the backtest said to expect.

- **One point per trading day.** The 06:45 job writes down the account's value at each day's close, even with auto-rebalance off. Opening this page also writes today's point, so a missed morning gets filled in.
- **Blue, Paper book:** the account itself.
- **Orange, SPY** and **green, 60/40** (60% SPY, 40% IEF): the same starting dollars put in on the same day. Price only, no dividends, because the practice account isn't paid dividends either.
- **Purple dotted, Backtest, same dates:** what the simulator says the strategy did over exactly these days. The gap between it and the blue line is the cost of running it for real: trading at the close instead of next morning's open, whole shares, slippage, any manual trades. The backtest line does include dividends.
- **Faint purple dashed cone, Promise ±1σ:** where the in-sample backtest says the account should be about two-thirds of the time. It reaches at least three months ahead, so a young record has something to aim at.
- **The table** gives return, Sharpe, volatility and worst drawdown for each line, and **Book vs this** (blue's return minus that line's). Sharpe and vol stay blank until there are 20 daily returns. The last row is the backtest's promise: its in-sample yearly return, Sharpe, vol and worst drawdown.
- **The note underneath** says whether the account is inside the cone, a bit outside (normal luck), or more than 2σ away (worth a look if below). It also flags trading days with no point, which the line bridges.
- **Reset account doesn't erase it.** A reset ends the current run and starts a new one. A dropdown appears to look at older runs.
- Under a year, treat every number here as mostly noise. A strategy with a 0.55 Sharpe loses money in about 3 years out of 10.

### The kill switch (big panel, left)

- **ARMED (green)** is normal: orders are allowed.
- **Trip** freezes the account. After that, only orders that *reduce* risk, meaning sells of things you own, are allowed. No new buying.
- **Trip + flatten** freezes the account *and* sells everything immediately.
- **It trips itself** if the account loses 3% or more in one day. That's the most important safety feature in any automated system: when something goes badly wrong, it stops.
- **TRIPPED (red, pulsing)** shows the reason. Press **Reset** to re-arm it.

### Shadow mode (toggle, right)

When on, every order is fully checked and logged but **never filled**. Use it to watch what the system *would* do without changing the account. Shadowed orders show a purple **SHADOW** tag.

### Auto-rebalance (switch, full width)

**Simplest terms:** when it's on, the practice account follows the strategy by itself. You don't have to press anything.

- Every weekday at **06:45** (with catch-up runs at 07:45 and 08:45), after the nightly price download, a background job checks whether the newest closing price is a **decision day**. That means every 10th trading day, on exactly the same calendar the backtest uses, so the practice account trades on the same days the backtest would have.
- On a decision day it sends the orders that move the account to the **default** strategy's targets, marked **auto** in the order blotter. The settings in the left rail don't affect it, because those are for research. On other days it does nothing. If the account is completely empty, it buys straight away instead of waiting.
- Every order passes the same safety checks as a manual one. If the kill switch is tripped, its buys are rejected. In shadow mode its orders are logged but not filled. Trades smaller than the 3% no-trade band are skipped on funds already held, as in the backtest.
- It does **not** convene the Agent Desk. AI size multipliers only apply when you rebalance by hand.
- Before anything else it checks that **every one of the 40 ETFs** has the latest day's closing price. If any are behind, it downloads just those again (twice, 90 seconds apart). If they're still behind, it does nothing: no track-record point, no trades. It logs **DATA_STALE** rather than value or trade the account at an old price. It tries again at **07:45** and **08:45** (on a normal day those runs find nothing to do), always before the 09:30 open, because during trading hours Yahoo only has an unfinished price for the day.
- The card shows the last check, the next decision day, and the last automatic rebalance. The switch turns it off and on. Off is logged as **AUTO_DISABLED** in the audit log.
- Fills still use the last close ± slippage. In the backtest the trade happens at the next morning's open, so the two differ by the overnight move.

### Rebalance to strategy

**Simplest terms:** one button that makes the practice account match what the strategy wants.
- **Preview** lists the orders needed: buys, sells, quantities, prices and dollar amounts. Sells are listed first so they free up cash. The **Desk** column shows any Agent Desk size multiplier you applied.
- **Execute** sends them all. Each order still goes through every safety check.
- Fills use **the last closing price ± 0.02% slippage**, because the app has daily prices, not live quotes. The page says so.

### Manual order

Pick a fund and a quantity, then Buy or Sell. It goes through the same checks as everything else.

### Risk limits

Every order is checked against these before it can fill. Change a value and press **Save limits**; every change is logged.

| Limit | Default | Blocks… |
|---|---|---|
| Max position (% equity) | 30 | Any buy that would make one fund more than 30% of the account |
| Max order ($) | 50,000 | Any single order bigger than $50k (stops fat-finger mistakes) |
| Daily loss → kill (%) | 3 | Trips the kill switch automatically |
| Max orders / day | 60 | Runaway loops sending endless orders |
| Sim slippage bps | 2 | (not a block) How far fills land from the reference price |

Other rules always apply: no buying with money you don't have, and no selling more than you own. This book is long-only, so it never goes short. **Reset account** puts it back to $100,000 cash with no positions; orders and the audit log are kept.

### Positions

What you own: quantity, average cost, last price, value, weight, and unrealized gain or loss (what you'd make or lose if you sold now).

### Order blotter

Every order with its outcome: **FILLED** (green), **REJECTED** (red, with the reason underneath, e.g. "order notional $352,645 > limit $50,000"), **SHADOW** (purple). Hover a status to see the order's full path. Every order follows a strict sequence: NEW → ACCEPTED → FILLED, or NEW → REJECTED, or NEW → SHADOW. Any illegal jump is refused by the code itself.

### Audit log

A permanent, append-only record of *everything*: account opened, each order created, accepted, filled or rejected, limit changes, kill switch tripped or reset, shadow mode toggled. Fills are green and rejections or trips are red. Hover a row for the full detail. If anything ever looks wrong, this is where you find out what happened and when.

---

## Page 6 — Risk

**Simplest terms:** how bad could it get? It answers this from six angles: bad days, bad stretches, real crises, trading costs, the shape of daily returns, and how the funds move together. All figures are in-sample (2011–2024) while the holdout is sealed.

### Top tiles

| Tile | Simplest meaning | Value |
|---|---|---|
| **VaR 95% (1d)** | On a bad day, the 1-in-20 kind, you lose at least this much | −1.01% |
| **CVaR 95% (1d)** | On those bad days, the *average* loss | −1.58% |
| **Sortino** | Like Sharpe, but it only counts *downward* swings as risk | 0.67 |
| **Calmar** | Yearly return ÷ worst drawdown; how much you're paid per unit of pain | 0.23 |
| **Skew** | Negative means occasional big down days are likelier than big up days | −0.77 |
| **Kurtosis** | Normal = 3; higher means more extreme days than a bell curve predicts | 10.2 |

The last two say this strategy, like most, has **fat tails**: mostly quiet, with occasional sharp drops. Plan for those, not the average.

### Underwater curve

How far below its previous high the strategy was on each day. 0% means at a new high, and the deepest dip (about −22%, in March 2020) is the max drawdown. The width of each dip matters as much as its depth: it shows how long you'd have waited to get back to even.

### Cost sensitivity

The same strategy re-run at six different trading costs. The bright bar is the current setting, and the dashed orange line is SPY's Sharpe for reference.

| Cost per trade | 0 bps | 2 | **5** | 10 | 20 | 40 |
|---|---|---|---|---|---|---|
| Sharpe | 0.60 | 0.58 | **0.55** | 0.50 | 0.41 | 0.21 |

Because the strategy trades about 5× a year, costs matter. With a cheap broker and liquid ETFs (5 bps or less) it's fine. At 20 bps or more, half the edge is gone.

### Historical stress replay

How the strategy did during six real market shocks, next to SPY and 60/40. The bars and numbers are each period's total return.

| Event | Strategy | SPY |
|---|---|---|
| Aug 2015 China devaluation | −7.1% | −11.1% |
| Q4 2018 selloff | −13.6% | −19.2% |
| COVID crash (Feb–Mar 2020) | −17.7% | −33.7% |
| COVID rebound (Mar–Jun 2020) | +2.9% | +45.0% |
| 2022 rate shock | −6.5% | −24.5% |
| SVB bank stress (Mar 2023) | −3.7% | −1.9% |

**The story in one line:** it lost about half as much as the S&P 500 in crashes, and almost nothing in 2022, but it badly **missed the 2020 rebound**. That's the trade-off of a trend-following, volatility-controlled strategy: it steps aside when markets are violent, which protects you on the way down and costs you on sharp recoveries. If a window falls inside the sealed holdout, it shows as locked.

### Daily return distribution

A histogram of every daily return. Most days cluster near 0%. The **red bars** are the worst 5% of days, left of the dashed VaR line. Bars far out on the left are the fat tail. Hover any bar for its count.

### Universe correlation (60 days)

A grid showing how closely each pair of funds has moved together over the last 60 trading days. A value of **+100** (deep blue) means they move in lockstep, **0** means unrelated, and **−100** (deep red) means they move opposite. Hover any cell for the pair and the exact figure.

**Why it matters:** the strategy's risk control works by mixing funds that *don't* move together. As of this writing, US stock funds are 80–99 correlated with each other (owning several is nearly one bet), while bonds (TLT, IEF) and oil (USO) are negative against stocks, which is real diversification. When everything turns blue at once, as in a crisis, diversification disappears.

---

## Page 7 — Toolbox

**Simplest terms:** the credits page and the to-do list. It shows what was borrowed from each of the three source repos, where it lives in this app, and what's worth adding next.

### What's on the page

Three cards, one per source repo. Each lists what was taken, a blue tag naming the code module or page where it lives, and why. Each repo name links to GitHub.

**[FinceptTerminal](https://github.com/Fincept-Corporation/FinceptTerminal)** (AGPL-3.0; a C++/Qt desktop terminal with a large Python layer):
- The **Execution Trader protocol**, which became the trade tickets.
- The **IBS mean-reversion alpha**, which became part of the Revert signal.
- The **guardrails approach**, which became the Agent Desk's citation checking and capped verdicts.
- The **agent-role pattern**, which became the bull, bear and trader roles.
- The card also says what was *not* used and why. The investor-persona agents are named after real investors and built for single stocks, not ETFs. The LEAN algorithms need a separate C# engine.

**[machine-learning-for-trading, 3rd edition](https://github.com/stefan-jansen/machine-learning-for-trading)** (MIT; Stefan Jansen's book code):
- The **sealed holdout** (evidence boundary) and the **Deflated Sharpe Ratio**.
- **Decide-at-close, fill-at-next-open** backtesting.
- **Cost cliff, VaR/CVaR and crisis replay**, which became the Risk page.
- **Adversarial bull/bear debate with abstention** and **log-odds blending**, which became the Agent Desk.
- **SafeBroker and the order state machine**, which became the Paper Book.
- The **ETF case study**, which shaped the cross-asset universe.

**[awesome-quant](https://github.com/wilsonfreitas/awesome-quant)** (a curated list of 800+ quant tools):
- **TradingView Lightweight Charts**, which powers every price and line chart.
- **empyrical / quantstats** metric conventions for Sharpe, Sortino, Calmar and VaR.
- **TradingAgents**, a cross-check for the Agent Desk design.
- **vectorbt, backtesting.py and nautilus_trader**, noted as reference engines for checking this backtester's numbers in future.

### "Next tools worth wiring in"

Six clickable suggestions:

| Tool | What it would add |
|---|---|
| **Alpaca paper API** (via Lumibot or ml4t-live) | Real paper-trading fills instead of last-close simulation; needs free Alpaca paper keys |
| **skfolio / Riskfolio-Lib** | A different way to size positions (hierarchical risk parity) to compare against the current one |
| **exitkit** | 27 different exit rules to test against the fixed 1.5× ATR stop |
| **Evidence Deflator** | Checks whether an AI-informed backtest is contaminated by what the AI already "knows" from its training data |
| **quantstats tearsheets** | One-click downloadable performance report |
| **talipp** | Indicators that update tick by tick, for when daily data isn't enough |

The footer credits TradingView's charting library and the data source, and notes that this is **research and paper simulation only**.

---

## Quick glossary

| Term | Plain meaning |
|---|---|
| **ETF** | A fund that trades like a stock and holds a basket of assets |
| **Backtest** | Replaying a strategy on past prices to see how it would have done |
| **In-sample / holdout** | The period you tune on, and the hidden period you test on once at the end |
| **Sharpe ratio** | Return per unit of bumpiness; higher is better |
| **Deflated Sharpe** | Sharpe corrected for how many settings you've tried |
| **Drawdown** | Fall from the previous high |
| **Volatility** | How much returns swing, per year |
| **ATR** | A fund's typical daily price range; used to place stops |
| **bps** | Basis points; 1 bp = 0.01%, so 5 bps = 0.05% |
| **Turnover** | How much of the portfolio is traded per year |
| **VaR / CVaR** | The loss on a 1-in-20 bad day, and the average loss on those days |
| **Correlation** | How much two things move together, from −1 to +1 |
| **Kill switch** | An emergency stop that freezes trading |
| **Shadow mode** | Orders are checked and logged but never executed |
| **Paper trading** | Trading with fake money to practise |
