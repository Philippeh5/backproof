# Trials from trading notes: volatility targeting and a machine-learning filter

Two ideas taken from trading notes, run honestly with backproof: public data, fees and slippage paid, a split between the data
the rules were looked at on and the data they were not, and the validation battery on top. **Research only: no order was
placed.** Nothing here is advice, and the figures describe one decade of two correlated crypto markets.

## The answer first

| Idea | What the numbers say |
|---|---|
| **Volatility targeting** (10% a year, 20-day volatility) on a breakout rule | It does what it is built to do: volatility falls to 5-8% a year and the worst drawdown over the whole period from -56% to -15% on BTC and from -53% to -11% on ETH. **It does not beat the simplest alternative, the same rule at one fixed small size**: out of sample the Sharpe ratio is lower than the fixed-size control on BTC (0.44 against 0.53), on ETH (-0.21 against -0.13) and on both synthetic markets. In sample it looked better (BTC 1.21 against 0.89), which did not carry over. With a 10% target on markets this wild, the account is in the market 6-9% of the time on average: the return shrinks with it (BTC +109% over the period against +763% for the rule alone) and it does not beat buying and holding on return. |
| **Machine-learning filter** ("filtration, not prediction") on the entries of the same rule | **No evidence that it adds anything.** The threshold chosen on the training data was always 0, that is "keep every signal": on both real markets, no filter beat the unfiltered rule in sample. Forced on anyway, the filter was better out of sample on BTC (Sharpe 0.93 against 0.51, on 9 trades) and on DEMO_A (-0.49 against -0.78, 6 trades), worse on ETH (-0.42 against -0.17, 12 trades), and in a control with no edge at all it beat no filter in only 4 of 20 histories (median difference -0.31). The validation battery rejects it on both markets. |
| **The base rule itself** (Donchian 20/10) | Strong in sample on both markets, and it passes most checks. Out of sample it is positive on BTC (Sharpe 0.51, 19 trades) and **negative on ETH (-0.17, 21 trades)**: the validation of ETH is rejected on `out_of_sample`. There are far fewer than 50 trades after the split. |

**On seven markets** (BTC, ETH, SOL, BNB, XRP, ADA, LINK, same costs, each split on its own bars; section below): the base rule is
positive out of sample on 4 of 7 and above buying and holding on 3 of 7, which is no more often than on histories with no timing
information at all; the overlay lowers the drawdown on all 7 but beats its fixed-size control on 4 of 7 by 0.01 to 0.54 Sharpe, in
line with what chance gives; the filter chose "no filter" on 6 of 7 and, forced on, is worse than no filter on 5 of 7.

Why this is not a "the idea works" result: the drawdown improvement is mechanical (a smaller position loses less), the filter
never earned its place in the training period, and everything that looked good after the split rests on 9 to 21 trades.

## What was decided before any result was looked at

- **Data**: Binance public daily candles (`backproof download-data`), BTC/USDT and ETH/USDT from 2018-01-01 to 2026-11-30,
  fixed so that the run is reproducible (3,256 bars each); and the two synthetic markets `DEMO_A` and `DEMO_B` shipped with the tool.
  Note that the synthetic ones have a slowly moving drift (see `demo.py`): they trend by construction, so they are **not** a
  "no edge" control for a trend rule. The control with no timing information is described below (it is made from real bars, so it keeps their drift: read it as described there).
- **Costs**: fee 0.10% and slippage 0.05% per fill (the defaults), next-bar-open fills, long or flat only, no leverage.
- **Split**: the usual `validate` split, 70% / 30% of the bars: out of sample starts on **2024-03-29** for BTC and ETH
  (2023-10-17 for the synthetic ones). Anything chosen was chosen on the bars before that date.
- **Base rule** (`docs/essais/strategies.py`): Donchian breakout, long above the highest close of the last 20 bars and flat
  below the lowest close of the last 10. Textbook settings, picked before running anything, no search on them.
- **Strategy 1, volatility targeting**: position size = min(1, 10% / volatility of the last 20 daily returns, annualised over
  365 days), applied to the base rule's signals; the size is only changed when it moves by 5 points or more, so that daily
  wobbles do not pay fees. The engine does not lend, so the size is capped at the whole account: **the overlay can only reduce risk**.
  Compared with the rule alone, with buy and hold, and with a **control**: the same signals at one fixed size equal to the
  overlay's average size while in a position, so that "less exposure" is not mistaken for "better timing of exposure".
- **Strategy 2, ML filter**: a breakout is taken only if, at its close, a logistic regression (built into backproof, trained
  on the last 730 bars whose outcome was already known, refitted every 90 bars, so it only ever saw the past) gives a
  probability of a rise over the next 5 bars above a threshold; the exit is the rule's own. The 7 thresholds tried
  (0, 0.50, 0.52, 0.54, 0.56, 0.58, 0.60; 0 keeps every signal, the baseline) are a `grid`, chosen with `backproof optimize`
  on the bars before the split only. The model needs 730 bars before it can speak, so this strategy trades from 2020-02-19.
- **Trials counted**: `optimize` wrote each threshold tried, on each market, to the trial ledger, and `validate` deflated the
  Sharpe ratio by that count (21 here: 7 thresholds on 3 markets, which includes the synthetic one, the strictest reading).
  The volatility overlay and the base rule had no search at all (1 trial each, and the check says so); the figures below also
  give the deflated Sharpe ratio when the three variants looked at (rule, overlay, fixed-size control) are counted as three trials.

Added after seeing results, and said so: the "filter forced on" reading (the best threshold above 0, because the training
data kept choosing "no filter"), and the control with no edge (below). Both are in the tables, labelled.

## Strategy 1: volatility targeting

Out of sample (from 2024-03-29 for BTC and ETH, from 2023-10-17 for the synthetic markets). Same costs everywhere.

| Market | Strategy | Return | Volatility | Sharpe | Max drawdown | Closed trades |
|---|---|---|---|---|---|---|
| BTC | Buy and hold | -14.8% | 45% | 0.09 | -53% | 0 |
| BTC | Rule alone, full size | +29.1% | 24% | 0.51 | -23% | 19 |
| BTC | Rule + volatility target | +7.1% | 6% | 0.44 | -7% | 19 |
| BTC | Rule at a fixed 22% (control) | +7.9% | 6% | **0.53** | -5% | 19 |
| ETH | Buy and hold | -52.6% | 68% | -0.08 | -68% | 0 |
| ETH | Rule alone, full size | -28.6% | 36% | -0.17 | -53% | 21 |
| ETH | Rule + volatility target | -4.0% | 6% | -0.21 | -11% | 21 |
| ETH | Rule at a fixed 16% (control) | -2.8% | 6% | **-0.13** | -11% | 21 |
| DEMO_A | Buy and hold | -87.0% | 65% | -1.20 | -93% | 0 |
| DEMO_A | Rule alone, full size | -45.2% | 31% | -0.78 | -55% | 15 |
| DEMO_A | Rule + volatility target | -10.8% | 5% | -1.06 | -12% | 15 |
| DEMO_A | Rule at a fixed 19% (control) | -9.8% | 6% | **-0.80** | -13% | 15 |
| DEMO_B | Buy and hold | +39.6% | 62% | 0.57 | -58% | 0 |
| DEMO_B | Rule alone, full size | +53.1% | 44% | 0.69 | -32% | 18 |
| DEMO_B | Rule + volatility target | +6.8% | 8% | 0.44 | -6% | 18 |
| DEMO_B | Rule at a fixed 19% (control) | +11.7% | 9% | **0.63** | -8% | 18 |

Before the split (the data everything was looked at on), the overlay looked better than the control on the real markets:
BTC Sharpe 1.21 against 0.89, ETH 1.29 against 1.08, with a max drawdown of -15% / -9% against -56% / -48% for the rule alone. That
advantage is gone after the split on all four markets. Over the whole period the overlay returns +109% (BTC) and +94% (ETH)
against +763% and +1,678% for the rule alone and +345% / +120% for buying and holding: the "risk-adjusted" gain is paid for in
return, because a 10% target on markets of 45-85% volatility keeps the average size while in a position at 16-22% (and the
account in the market 6-9% of the time). The control, which asks for no estimate of volatility at all, does as well out of sample.

What this shows and does not show:

- The overlay delivers the **drawdown and volatility** it promises, and that is a real, usable property if a 10% volatility is what is wanted.
- It does not deliver a **better Sharpe ratio than a smaller fixed position** here: the in-sample improvement did not repeat after the split.
- Two real markets, one decade, are not enough to say that volatility targeting never helps: the result is that it did
  not help in this test, against this control (seven markets, below, say the same).

Graphs (the output of `validate`: equity, drawdown, returns by month, cost stress, random timing, noisy histories): `docs/essais/validate_VolTargetDonchian_BTCUSDT.png`.

## Strategy 2: filtration with a model

Threshold search on the bars before the split (Sharpe ratio on the training bars, then the same threshold out of sample, which
did not choose it):

| Threshold | BTC chosen on | BTC unseen | ETH chosen on | ETH unseen |
|---|---|---|---|---|
| 0 (no filter) | **0.85** | 0.51 | **1.19** | -0.17 |
| 0.50 | -0.11 | 0.93 | 1.16 | -0.42 |
| 0.52 | -0.50 | 0.56 | 1.11 | -0.77 |
| 0.54 | -0.50 | 0.60 | 1.11 | -0.53 |
| 0.56 | -0.95 | 0.86 | 0.50 | -0.38 |
| 0.58 | -0.74 | 0.86 | 0.23 | -0.93 |
| 0.60 | -0.50 | 0.00 | 0.26 | -0.27 |

The best on the training data is 0, no filter, on both real markets. A filter that cannot beat "keep everything" on the
data it is chosen on has not shown it adds anything, and the unseen columns say why one should not read them as a reason to
reverse that: on BTC they favour the filter, on ETH they do not, and each unseen figure rests on at most 21 trades.

Out of sample, the baseline against the filter **forced on** at the best threshold above 0 (added after seeing the above):

| Market | Strategy | Return | Sharpe | Max drawdown | Closed trades |
|---|---|---|---|---|---|
| BTC | Every signal (the chosen one) | +29.1% | 0.51 | -23% | 19 |
| BTC | Filtered at 0.50 | +53.5% | 0.93 | -17% | 9 |
| ETH | Every signal (the chosen one) | -28.6% | -0.17 | -53% | 21 |
| ETH | Filtered at 0.50 | -33.5% | -0.42 | -49% | 12 |
| DEMO_A | Every signal (the chosen one) | -45.2% | -0.78 | -55% | 15 |
| DEMO_A | Filtered at 0.54 | -24.0% | -0.49 | -34% | 6 |
| DEMO_B | Every signal | +53.1% | 0.69 | -32% | 18 |
| DEMO_B | Filtered at 0.6 (the best on the past, which kept 1 trade) | +17.1% | 0.65 | -14% | 1 |

On the same filtered settings, in the training period, BTC lost money (-18%, Sharpe -0.14, 10 trades) and ETH made 1,226%
(Sharpe 1.43) against 1,479% (1.47) without the filter. In favour on two markets after the split, against on two, and on BTC
the same settings had lost money before it: that is what noise looks like, and one cannot tell it from skill with 6 to 21 trades.

**A control with no timing information.** The 3,256 daily bars of BTC were drawn again one at a time, at random, 20 times (the same gaps,
ranges and volumes, so the same average drift, but no trend and no memory: nothing in the *order* of the bars for any rule or model to find), and the whole pipeline was run on each:
the threshold chosen on the bars before the split, then the Sharpe ratio after it.

| Comparison, out-of-sample Sharpe ratio | Median difference | Better in | Worst | Best |
|---|---|---|---|---|
| Filter chosen on the past, minus every signal | -0.02 | 2 of 20 | -1.25 | +0.22 |
| Filter forced on, minus every signal | -0.31 | 4 of 20 | -1.25 | +0.22 |
| Overlay, minus the rule alone | -0.04 | 8 of 20 | -0.33 | +0.26 |
| Overlay, minus the fixed-size control | -0.02 | 8 of 20 | -0.30 | +0.26 |

(In 8 of the 20 the search kept every signal, so the first row's difference is exactly zero there.) Where nothing exists to
be filtered, the filter makes things worse, and the overlay's out-of-sample Sharpe ratio is no better than its control's, which
is what both would show if their in-sample advantage came from chance.

Graphs: `docs/essais/validate_MLFilteredDonchian_BTCUSDT.png`.

## Seven markets: does it hold beyond BTC?

The same rule, overlay, filter and grid, costs and 70/30 split of each market's own bars, on BTC, ETH and five more liquid Binance spot
pairs (SOL from 2020-08, LINK from 2019-01, ADA and XRP from 2018-04/05, BNB from 2018-01; the ML filter only trades from 730 bars after the start).
Nothing was retuned for them. Full tables: [essais/multimarche-resultats.md](essais/multimarche-resultats.md); the `validate` output for each
strategy and market: [essais/multimarche-verdicts.md](essais/multimarche-verdicts.md).

**The base rule.** Out-of-sample Sharpe ratio after each market's split:

| Market | Buy and hold | Rule | Closed trades | Max drawdown |
|---|---|---|---|---|
| BTC | +0.09 | +0.51 | 19 | -23% |
| ETH | -0.08 | -0.17 | 21 | -53% |
| SOL | -0.28 | +0.70 | 13 | -35% |
| BNB | +0.17 | -0.61 | 27 | -56% |
| XRP | +0.67 | +1.24 | 16 | -41% |
| ADA | -0.02 | -0.35 | 21 | -80% |
| LINK | +0.19 | +0.17 | 22 | -46% |

Positive on 4 of 7 (BTC, SOL, XRP, LINK), above buying and holding on 3 of 7 (BTC, SOL, XRP): it does not hold across markets in the sense
of "works on all". `validate` agrees: **not rejected on 2 of 7** (BTC, SOL), rejected on the other 5 (ETH, BNB and ADA on `out_of_sample`, XRP on
`deflated_sharpe`, LINK on `random_timing`). The three gates: out of sample passes on 4 of 7, "beats buy and hold" on 5 of 7 over the whole period, 50
trades on 6 of 7 (SOL has 45). After the split there are 13 to 27 trades per market.

**Volatility targeting against its fixed-size control**, out-of-sample Sharpe ratio:

| Market | Rule | Overlay | Control | Drawdown: rule / overlay |
|---|---|---|---|---|
| BTC | +0.51 | +0.44 | +0.53 | -23% / -7% |
| ETH | -0.17 | -0.21 | -0.13 | -53% / -11% |
| SOL | +0.70 | +0.71 | +0.59 | -35% / -7% |
| BNB | -0.61 | -0.05 | -0.59 | -56% / -13% |
| XRP | +1.24 | +1.21 | +1.17 | -41% / -6% |
| ADA | -0.35 | -0.18 | -0.04 | -80% / -13% |
| LINK | +0.17 | +0.16 | +0.15 | -46% / -8% |

The drawdown falls on all 7 (to -6% to -13%): that part is reliable, and mechanical. The overlay beats the control on 4 of 7 (SOL, BNB, XRP, LINK, by +0.12, +0.54,
+0.04, +0.01) and loses on 3 (BTC, ETH, ADA, by -0.09, -0.08, -0.14); the average difference is +0.06, and BNB alone (-0.05 for the overlay against -0.59 for the control) makes up most of it. Before the split it was better than the control on 6 of 7: the advantage shrinks
out of sample, which is what one expects when part of it was luck, but it does not vanish as cleanly as it seemed on BTC and ETH alone. A fair summary: **lower
drawdown, yes; a better Sharpe ratio than a smaller fixed position, not shown** (4 of 7 is what a coin gives).

**The ML filter.** The threshold chosen on the past was 0 ("no filter") on 6 of 7 markets; LINK chose 0.54, which left 2 trades after the split (Sharpe +0.64
against +0.17 for every signal: two trades prove nothing). Forced on at the best threshold above 0, out-of-sample Sharpe ratio against every signal:

| Market | Every signal | Filter forced on | Trades with the filter |
|---|---|---|---|
| BTC | +0.51 | +0.93 | 9 |
| ETH | -0.17 | -0.42 | 12 |
| SOL | +0.70 | -0.18 | 2 |
| BNB | -0.61 | -0.83 | 15 |
| XRP | +1.24 | 0.00 | 0 |
| ADA | -0.35 | -0.82 | 4 |
| LINK | +0.17 | +0.64 | 2 |

Better on 2 of 7 (BTC and LINK, on 9 and 2 trades), worse on 5; the average is -0.37. The filter shows nothing here, in any form: not chosen by
the past, not better forced on. `validate` rejects it on 7 of 7 (always on `deflated_sharpe`, with its 49 recorded combinations; the
other failures are `out_of_sample`, `random_timing`, `overfitting`, and `perturbed_prices` for LINK).

**The control with no timing information, on seven markets** (20 histories per market made of the market's own bars drawn again one by one, so 140 in all; same
pipeline, out-of-sample Sharpe ratio; the average drift of each market is kept, so a rule that is simply long part of the time earns something):

| Comparison | Median, all 140 | Better than 0 in |
|---|---|---|
| The rule alone | +0.30 | 97 of 140 (69%) |
| The rule minus buy and hold | -0.38 | 37 of 140 (26%) |
| The overlay minus the rule | -0.02 | 63 of 140 (45%) |
| The overlay minus the fixed-size control | +0.02 | 73 of 140 (52%) |
| The filter chosen on the past minus every signal | 0.00 | 27 of 140 (19%) |
| The filter forced on minus every signal | -0.30 | 44 of 140 (31%) |

Read against the real results: the rule is positive out of sample on 4 of 7 real markets (57%), **not more often than on histories with no timing information (69%)**,
and above buying and holding on 3 of 7 (43%) against 26% for the control, a modest gap on 7 markets that move together. The overlay's 4 of 7
over its control is the 52% of the control. The forced filter's 2 of 7 is the 31%. In short, **nothing in the real results stands clearly apart from what bars
shuffled at random produce**, except the mechanical drawdown reduction. That does not prove that there is no timing information in these
markets (the test is weak with 13 to 27 trades), only that these trials did not find any.

## What the validation battery and the gates say

`backproof validate` on each strategy (the chosen threshold for the filter), same costs, default settings:

| Strategy | Market | Verdict | Failed checks | Gates: trades / beats hold / out of sample | Deflated Sharpe (trials) |
|---|---|---|---|---|---|
| Rule alone | BTC | not rejected | none | pass / pass / pass | 99.1% (1) |
| Rule alone | ETH | **rejected** | out_of_sample | pass / pass / **fail** | 99.9% (1) |
| Rule alone | DEMO_A | **rejected** | out_of_sample | pass / pass / **fail** | 98.5% (1) |
| + volatility target | BTC | not rejected | none | pass / **fail** / pass | 100.0% (1) |
| + volatility target | ETH | **rejected** | out_of_sample | pass / **fail** / **fail** | 100.0% (1) |
| + volatility target | DEMO_A | **rejected** | random_timing, out_of_sample | pass / pass / **fail** | 97.0% (1) |
| + ML filter | BTC | **rejected** | deflated_sharpe | pass / pass / pass | 23.8% (21) |
| + ML filter | ETH | **rejected** | out_of_sample, deflated_sharpe, overfitting | pass / pass / **fail** | 80.8% (21) |
| + ML filter | DEMO_A | **rejected** | random_timing, out_of_sample, deflated_sharpe, overfitting | **fail** / pass / **fail** | 75.5% (21) |

(The gates are the three new plain checks printed under the verdict; they do not change it. The trade gate counts closed
trades over the whole period: all are above 50 except the filter on DEMO_A, 37; **after the split there are only 15 to 21**.)

- **The ML filter on BTC is rejected by the trial count alone.** It is the unfiltered rule (threshold 0 was chosen), whose own
  deflated Sharpe ratio is 53% over its 7 thresholds and 24% over the 21 combinations tried on the three markets: that is
  what the ledger is for. Counting the three variants of strategy 1 as trials, the rule, the overlay and the control still
  have a deflated Sharpe above 96% on BTC and 99% on ETH in sample, but that is a statement about the *training* period.
- **The verdicts that fail, fail on the data after the split**, not on the checks that look at the training period: the
  rule is rejected on ETH because its out-of-sample Sharpe ratio is negative (-0.17), whatever it did before.
- The volatility overlay passes BTC (not rejected) while failing the plain "beats buy and hold" gate: that is expected for
  a position of 9% of the account on a market that rose, and shows why that gate is shown on its own and does not decide the verdict.
- The perturbation check places the real result inside the noisy cloud on both real markets (the real Sharpe is above 38-86% of the noisy histories) and
  the histories rebuilt from shuffled blocks have a median Sharpe of 0.5-0.7: shuffled blocks keep the decade's average drift, and a
  breakout, long in rising markets, earns a good part of its Sharpe ratio there too. This was information only.

## Sensitivity: the slippage model

`--slippage-model` on a $10,000 account changes nothing visible (BTC's daily volume is billions). On a $50 million account the
extra price paid takes the rule's out-of-sample Sharpe ratio on BTC from 0.51 to 0.28 (return +29% to +11%) and the overlay's from 0.44
to 0.32: the overlay loses less because its orders are smaller. This is a rule of thumb applied to daily candles, not a
simulation of the order book; its limits are listed in [validation.md](validation.md#the-slippage-model-optional).

## What these trials do not say

- Seven crypto markets that move together, one decade that includes one very large bull market: a small sample of regimes, and the seven are not independent draws.
- Daily bars, long or flat only, no funding costs, no leverage, an engine that fills at the next open: real execution would differ.
- 9 to 21 trades after the split: not enough to separate skill from luck. The first gate of the validation says it too.
- The out-of-sample period is no longer unseen for anyone who has read this page: choosing a rule now because of it would use it up.
- The ML model was one choice (logistic regression, 5-bar horizon, fixed windows). Another model or horizon could behave differently;
  trying them would add trials, which is what the deflated Sharpe ratio is there to charge for.

## Reproduce

```bash
bash docs/essais/run.sh /path/to/empty/workspace            # BTC, ETH and the synthetic markets
bash docs/essais/multimarche.sh /path/to/another/workspace  # the seven markets
```

Needs the network once (public candles), then runs offline: `strategies.py` (the strategies), `analyse.py` (the tables of
[essais/resultats.md](essais/resultats.md)), and the `optimize` and `validate` commands whose full output is in
[essais/verdicts.md](essais/verdicts.md). The data is not committed; the period is fixed so that the numbers come out the same.
