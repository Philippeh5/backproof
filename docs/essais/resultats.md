# Numbers of docs/essais-notes-trading.md

Output of `docs/essais/analyse.py` (run by `run.sh`), BTC/USDT and ETH/USDT daily candles 2018-01-01 to 2026-11-30 and the two synthetic markets. Identical on two complete runs.

## BTCUSDT: 3256 daily bars, 2018-01-01 to 2026-11-30; fee 0.10% and slippage 0.05% per fill; out of sample from 2024-03-29

### BTCUSDT: volatility targeting (target 10% a year, 20-bar volatility; average size while in a position 22%)

**Whole period**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | +344.8% | +18.2% | 64% | 0.59 | 0.85 | -81% | 0.22 | 0 | 100% |
| Donchian 20/10, size 1 | +762.6% | +27.4% | 38% | 0.83 | 1.30 | -56% | 0.49 | 65 | 39% |
| Donchian + volatility target | +109.5% | +8.6% | 8% | 1.02 | 1.76 | -15% | 0.58 | 65 | 9% |
| Donchian at a fixed size of 22% (control) | +88.4% | +7.4% | 9% | 0.80 | 1.24 | -15% | 0.48 | 65 | 9% |

**Before 2024-03-29 (the data the rule was looked at on)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | +428.1% | +30.6% | 70% | 0.74 | 1.06 | -81% | 0.38 | 0 | 100% |
| Donchian 20/10, size 1 | +568.3% | +35.6% | 42% | 0.93 | 1.46 | -56% | 0.64 | 46 | 41% |
| Donchian + volatility target | +95.5% | +11.3% | 9% | 1.21 | 2.14 | -15% | 0.76 | 46 | 8% |
| Donchian at a fixed size of 22% (control) | +74.5% | +9.3% | 11% | 0.89 | 1.37 | -15% | 0.61 | 46 | 9% |

**From 2024-03-29 (out of sample)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | -14.8% | -5.8% | 45% | 0.09 | 0.14 | -53% | -0.11 | 0 | 100% |
| Donchian 20/10, size 1 | +29.1% | +10.0% | 24% | 0.51 | 0.82 | -23% | 0.43 | 19 | 36% |
| Donchian + volatility target | +7.1% | +2.6% | 6% | 0.44 | 0.68 | -7% | 0.35 | 19 | 9% |
| Donchian at a fixed size of 22% (control) | +7.9% | +2.9% | 6% | 0.53 | 0.84 | -5% | 0.53 | 19 | 8% |

Deflated Sharpe ratio on the data before 2024-03-29, counting these 3 variants as trials (spread of their Sharpe ratios):

| Variant | Probability of beating luck over 3 trials |
|---|---|
| Donchian, size 1 | 97.6% |
| Donchian + volatility target | 99.8% |
| Donchian at a fixed size | 96.9% |


### BTCUSDT: machine-learning filter (logistic regression, 5-bar horizon, refitted every 90 bars on the last 730; first probability 2020-02-19)

Threshold chosen on the data before 2024-03-29 only (best Sharpe among 7 values, 0 = no filter):

| Threshold | Sharpe (chosen on) | Sharpe (unseen) | Return per year (unseen) |
|---|---|---|---|
| 0.00 | 0.85 | 0.51 | +10.0% |
| 0.50 | -0.11 | 0.93 | +17.4% |
| 0.52 | -0.50 | 0.56 | +5.9% |
| 0.54 | -0.50 | 0.60 | +6.3% |
| 0.56 | -0.95 | 0.86 | +6.5% |
| 0.58 | -0.74 | 0.86 | +6.5% |
| 0.60 | -0.50 | 0.00 | +0.0% |

Chosen: **0.0**.

Best threshold **above 0** on the same data: **0.5** (a second reading, added after seeing that the first one keeps every signal on the real markets).

**From the first probability to 2024-03-29 (chosen on)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | +636.6% | +62.7% | 68% | 1.07 | 1.54 | -77% | 0.82 | 0 | 100% |
| Donchian, every signal (baseline) | +324.0% | +42.2% | 42% | 1.05 | 1.65 | -56% | 0.76 | 33 | 44% |
| Donchian filtered at 0.0 | +324.0% | +42.2% | 42% | 1.05 | 1.65 | -56% | 0.76 | 33 | 44% |
| Donchian filtered at 0.5 (filter forced on) | -18.1% | -4.8% | 20% | -0.14 | -0.19 | -40% | -0.12 | 10 | 9% |

**From 2024-03-29 (out of sample)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | -14.8% | -5.8% | 45% | 0.09 | 0.14 | -53% | -0.11 | 0 | 100% |
| Donchian, every signal (baseline) | +29.1% | +10.0% | 24% | 0.51 | 0.82 | -23% | 0.43 | 19 | 36% |
| Donchian filtered at 0.0 | +29.1% | +10.0% | 24% | 0.51 | 0.82 | -23% | 0.43 | 19 | 36% |
| Donchian filtered at 0.5 (filter forced on) | +53.5% | +17.4% | 19% | 0.93 | 1.55 | -17% | 1.00 | 9 | 21% |

Deflated Sharpe ratio of the chosen filter (0.0): 53.4% counting the 7 thresholds of this market only, 23.8% counting all 21 combinations tried on the markets of this study.


## ETHUSDT: 3256 daily bars, 2018-01-01 to 2026-11-30; fee 0.10% and slippage 0.05% per fill; out of sample from 2024-03-29

### ETHUSDT: volatility targeting (target 10% a year, 20-bar volatility; average size while in a position 16%)

**Whole period**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | +120.3% | +9.3% | 84% | 0.53 | 0.77 | -94% | 0.10 | 0 | 100% |
| Donchian 20/10, size 1 | +1677.9% | +38.1% | 50% | 0.89 | 1.43 | -53% | 0.72 | 65 | 37% |
| Donchian + volatility target | +93.6% | +7.7% | 8% | 0.93 | 1.53 | -11% | 0.71 | 65 | 6% |
| Donchian at a fixed size of 16% (control) | +95.0% | +7.8% | 10% | 0.82 | 1.27 | -11% | 0.70 | 65 | 6% |

**Before 2024-03-29 (the data the rule was looked at on)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | +370.9% | +28.2% | 90% | 0.74 | 1.06 | -94% | 0.30 | 0 | 100% |
| Donchian 20/10, size 1 | +2390.1% | +67.4% | 55% | 1.21 | 1.95 | -48% | 1.42 | 44 | 39% |
| Donchian + volatility target | +101.6% | +11.9% | 9% | 1.29 | 2.15 | -9% | 1.38 | 44 | 6% |
| Donchian at a fixed size of 16% (control) | +100.6% | +11.8% | 11% | 1.08 | 1.68 | -10% | 1.13 | 44 | 6% |

**From 2024-03-29 (out of sample)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | -52.6% | -24.4% | 68% | -0.08 | -0.12 | -68% | -0.36 | 0 | 100% |
| Donchian 20/10, size 1 | -28.6% | -11.8% | 36% | -0.17 | -0.26 | -53% | -0.22 | 21 | 33% |
| Donchian + volatility target | -4.0% | -1.5% | 6% | -0.21 | -0.32 | -11% | -0.14 | 21 | 5% |
| Donchian at a fixed size of 16% (control) | -2.8% | -1.0% | 6% | -0.13 | -0.21 | -11% | -0.09 | 21 | 5% |

Deflated Sharpe ratio on the data before 2024-03-29, counting these 3 variants as trials (spread of their Sharpe ratios):

| Variant | Probability of beating luck over 3 trials |
|---|---|
| Donchian, size 1 | 99.8% |
| Donchian + volatility target | 99.9% |
| Donchian at a fixed size | 99.3% |


### ETHUSDT: machine-learning filter (logistic regression, 5-bar horizon, refitted every 90 bars on the last 730; first probability 2020-02-19)

Threshold chosen on the data before 2024-03-29 only (best Sharpe among 7 values, 0 = no filter):

| Threshold | Sharpe (chosen on) | Sharpe (unseen) | Return per year (unseen) |
|---|---|---|---|
| 0.00 | 1.19 | -0.17 | -11.8% |
| 0.50 | 1.16 | -0.42 | -14.2% |
| 0.52 | 1.11 | -0.77 | -19.7% |
| 0.54 | 1.11 | -0.53 | -13.0% |
| 0.56 | 0.50 | -0.38 | -9.1% |
| 0.58 | 0.23 | -0.93 | -9.7% |
| 0.60 | 0.26 | -0.27 | -2.4% |

Chosen: **0.0**.

Best threshold **above 0** on the same data: **0.5** (a second reading, added after seeing that the first one keeps every signal on the real markets).

**From the first probability to 2024-03-29 (chosen on)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | +1275.6% | +89.4% | 87% | 1.18 | 1.72 | -79% | 1.13 | 0 | 100% |
| Donchian, every signal (baseline) | +1478.8% | +95.9% | 56% | 1.47 | 2.43 | -40% | 2.41 | 30 | 44% |
| Donchian filtered at 0.0 | +1478.8% | +95.9% | 56% | 1.47 | 2.43 | -40% | 2.41 | 30 | 44% |
| Donchian filtered at 0.5 (filter forced on) | +1226.1% | +87.7% | 54% | 1.43 | 2.38 | -36% | 2.44 | 25 | 39% |

**From 2024-03-29 (out of sample)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | -52.6% | -24.4% | 68% | -0.08 | -0.12 | -68% | -0.36 | 0 | 100% |
| Donchian, every signal (baseline) | -28.6% | -11.8% | 36% | -0.17 | -0.26 | -53% | -0.22 | 21 | 33% |
| Donchian filtered at 0.0 | -28.6% | -11.8% | 36% | -0.17 | -0.26 | -53% | -0.22 | 21 | 33% |
| Donchian filtered at 0.5 (filter forced on) | -33.5% | -14.2% | 27% | -0.42 | -0.59 | -49% | -0.29 | 12 | 18% |

Deflated Sharpe ratio of the chosen filter (0.0): 93.1% counting the 7 thresholds of this market only, 80.8% counting all 21 combinations tried on the markets of this study.


## DEMO_A: 2500 daily bars, 2019-01-01 to 2025-11-04; fee 0.10% and slippage 0.05% per fill; out of sample from 2023-10-17

### DEMO_A: volatility targeting (target 10% a year, 20-bar volatility; average size while in a position 19%)

**Whole period**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | -72.8% | -17.3% | 63% | 0.01 | 0.02 | -93% | -0.19 | 0 | 100% |
| Donchian 20/10, size 1 | +165.7% | +15.4% | 40% | 0.56 | 0.85 | -67% | 0.23 | 52 | 35% |
| Donchian + volatility target | +21.5% | +2.9% | 7% | 0.43 | 0.65 | -18% | 0.16 | 52 | 7% |
| Donchian at a fixed size of 19% (control) | +34.2% | +4.4% | 8% | 0.56 | 0.85 | -19% | 0.23 | 52 | 7% |

**Before 2023-10-17 (the data the rule was looked at on)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | +105.3% | +16.2% | 62% | 0.55 | 0.83 | -83% | 0.20 | 0 | 100% |
| Donchian 20/10, size 1 | +385.2% | +39.1% | 43% | 0.98 | 1.55 | -35% | 1.12 | 37 | 41% |
| Donchian + volatility target | +36.2% | +6.7% | 8% | 0.85 | 1.31 | -9% | 0.71 | 37 | 8% |
| Donchian at a fixed size of 19% (control) | +48.7% | +8.6% | 9% | 0.95 | 1.49 | -8% | 1.10 | 37 | 8% |

**From 2023-10-17 (out of sample)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | -87.0% | -63.0% | 65% | -1.20 | -1.60 | -93% | -0.68 | 0 | 100% |
| Donchian 20/10, size 1 | -45.2% | -25.4% | 31% | -0.78 | -1.05 | -55% | -0.46 | 15 | 22% |
| Donchian + volatility target | -10.8% | -5.4% | 5% | -1.06 | -1.38 | -12% | -0.45 | 15 | 4% |
| Donchian at a fixed size of 19% (control) | -9.8% | -4.9% | 6% | -0.80 | -1.06 | -13% | -0.37 | 15 | 4% |

Deflated Sharpe ratio on the data before 2023-10-17, counting these 3 variants as trials (spread of their Sharpe ratios):

| Variant | Probability of beating luck over 3 trials |
|---|---|
| Donchian, size 1 | 98.0% |
| Donchian + volatility target | 95.9% |
| Donchian at a fixed size | 97.6% |


### DEMO_A: machine-learning filter (logistic regression, 5-bar horizon, refitted every 90 bars on the last 730; first probability 2021-02-18)

Threshold chosen on the data before 2023-10-17 only (best Sharpe among 7 values, 0 = no filter):

| Threshold | Sharpe (chosen on) | Sharpe (unseen) | Return per year (unseen) |
|---|---|---|---|
| 0.00 | 0.99 | -0.78 | -25.4% |
| 0.50 | 0.39 | -0.62 | -17.1% |
| 0.52 | 0.39 | -0.49 | -12.5% |
| 0.54 | 0.39 | -0.49 | -12.5% |
| 0.56 | 0.16 | -0.55 | -12.5% |
| 0.58 | 0.11 | -0.71 | -8.4% |
| 0.60 | -0.15 | -0.71 | -8.4% |

Chosen: **0.0**.

Best threshold **above 0** on the same data: **0.54** (a second reading, added after seeing that the first one keeps every signal on the real markets).

**From the first probability to 2023-10-17 (chosen on)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | +679.4% | +116.7% | 64% | 1.53 | 2.43 | -50% | 2.34 | 0 | 100% |
| Donchian, every signal (baseline) | +312.5% | +70.5% | 49% | 1.33 | 2.14 | -31% | 2.25 | 22 | 49% |
| Donchian filtered at 0.0 | +312.5% | +70.5% | 49% | 1.33 | 2.14 | -31% | 2.25 | 22 | 49% |
| Donchian filtered at 0.54 (filter forced on) | +32.9% | +11.3% | 28% | 0.52 | 0.78 | -28% | 0.40 | 8 | 19% |

**From 2023-10-17 (out of sample)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | -87.0% | -63.0% | 65% | -1.20 | -1.60 | -93% | -0.68 | 0 | 100% |
| Donchian, every signal (baseline) | -45.2% | -25.4% | 31% | -0.78 | -1.05 | -55% | -0.46 | 15 | 22% |
| Donchian filtered at 0.0 | -45.2% | -25.4% | 31% | -0.78 | -1.05 | -55% | -0.46 | 15 | 22% |
| Donchian filtered at 0.54 (filter forced on) | -24.0% | -12.5% | 22% | -0.49 | -0.65 | -34% | -0.37 | 6 | 8% |

Deflated Sharpe ratio of the chosen filter (0.0): 86.7% counting the 7 thresholds of this market only, 75.5% counting all 21 combinations tried on the markets of this study.


## DEMO_B: 2500 daily bars, 2019-01-01 to 2025-11-04; fee 0.10% and slippage 0.05% per fill; out of sample from 2023-10-17

### DEMO_B: volatility targeting (target 10% a year, 20-bar volatility; average size while in a position 19%)

**Whole period**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | -69.7% | -16.0% | 61% | 0.02 | 0.03 | -93% | -0.17 | 0 | 100% |
| Donchian 20/10, size 1 | +1.5% | +0.2% | 38% | 0.19 | 0.30 | -65% | 0.00 | 54 | 35% |
| Donchian + volatility target | +1.6% | +0.2% | 7% | 0.07 | 0.10 | -20% | 0.01 | 54 | 6% |
| Donchian at a fixed size of 19% (control) | +7.7% | +1.1% | 8% | 0.18 | 0.27 | -17% | 0.06 | 54 | 6% |

**Before 2023-10-17 (the data the rule was looked at on)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | -80.4% | -28.8% | 61% | -0.25 | -0.37 | -92% | -0.31 | 0 | 100% |
| Donchian 20/10, size 1 | -33.7% | -8.2% | 36% | -0.07 | -0.10 | -54% | -0.15 | 36 | 33% |
| Donchian + volatility target | -4.9% | -1.0% | 7% | -0.13 | -0.18 | -15% | -0.07 | 36 | 6% |
| Donchian at a fixed size of 19% (control) | -3.5% | -0.8% | 7% | -0.07 | -0.10 | -13% | -0.06 | 36 | 6% |

**From 2023-10-17 (out of sample)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | +39.6% | +17.7% | 62% | 0.57 | 0.88 | -58% | 0.30 | 0 | 100% |
| Donchian 20/10, size 1 | +53.1% | +23.1% | 44% | 0.69 | 1.11 | -32% | 0.72 | 18 | 39% |
| Donchian + volatility target | +6.8% | +3.3% | 8% | 0.44 | 0.67 | -6% | 0.55 | 18 | 7% |
| Donchian at a fixed size of 19% (control) | +11.7% | +5.5% | 9% | 0.63 | 1.02 | -8% | 0.68 | 18 | 7% |

Deflated Sharpe ratio on the data before 2023-10-17, counting these 3 variants as trials (spread of their Sharpe ratios):

| Variant | Probability of beating luck over 3 trials |
|---|---|
| Donchian, size 1 | 41.9% |
| Donchian + volatility target | 36.8% |
| Donchian at a fixed size | 41.6% |


### DEMO_B: machine-learning filter (logistic regression, 5-bar horizon, refitted every 90 bars on the last 730; first probability 2021-02-18)

Threshold chosen on the data before 2023-10-17 only (best Sharpe among 7 values, 0 = no filter):

| Threshold | Sharpe (chosen on) | Sharpe (unseen) | Return per year (unseen) |
|---|---|---|---|
| 0.00 | -0.62 | 0.69 | +23.1% |
| 0.50 | -0.68 | 0.42 | +9.0% |
| 0.52 | -0.53 | 0.61 | +15.5% |
| 0.54 | -0.77 | 1.03 | +28.9% |
| 0.56 | -0.80 | 0.41 | +5.4% |
| 0.58 | -0.50 | 0.41 | +5.4% |
| 0.60 | -0.34 | 0.65 | +8.0% |

Chosen: **0.6**.

Best threshold **above 0** on the same data: **0.6** (a second reading, added after seeing that the first one keeps every signal on the real markets).

**From the first probability to 2023-10-17 (chosen on)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | -86.6% | -53.1% | 56% | -1.06 | -1.46 | -92% | -0.57 | 0 | 100% |
| Donchian, every signal (baseline) | -50.9% | -23.5% | 28% | -0.83 | -1.09 | -54% | -0.44 | 19 | 27% |
| Donchian filtered at 0.6 | -13.0% | -5.1% | 10% | -0.46 | -0.54 | -24% | -0.21 | 1 | 1% |

**From 2023-10-17 (out of sample)**

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Buy and hold | +39.6% | +17.7% | 62% | 0.57 | 0.88 | -58% | 0.30 | 0 | 100% |
| Donchian, every signal (baseline) | +53.1% | +23.1% | 44% | 0.69 | 1.11 | -32% | 0.72 | 18 | 39% |
| Donchian filtered at 0.6 | +17.1% | +8.0% | 13% | 0.65 | 1.30 | -14% | 0.56 | 1 | 4% |

Deflated Sharpe ratio of the chosen filter (0.6): 8.3% counting the 7 thresholds of this market only, 5.5% counting all 21 combinations tried on the markets of this study.


## Control with no edge at all: 20 histories made of the bars of BTCUSDT drawn again one by one (no trend, no memory), same rules, same split

Difference in out-of-sample Sharpe ratio (positive = the addition helped):

| Comparison | Median | Better in | Worst | Best |
|---|---|---|---|---|
| overlay minus rule alone | -0.04 | 8 of 20 | -0.33 | +0.26 |
| overlay minus fixed size | -0.02 | 8 of 20 | -0.30 | +0.26 |
| filter chosen on the past minus every signal | -0.02 | 2 of 20 | -1.25 | +0.22 |
| filter forced on minus every signal | -0.31 | 4 of 20 | -1.25 | +0.22 |

On the past, the search kept every signal (no filter) in 8 of 20 histories.


## Sensitivity: BTCUSDT with the slippage model (impact 1) on a 50 million account, from 2024-03-29

| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |
|---|---|---|---|---|---|---|---|---|---|
| Donchian, size 1, 10,000 USD, without the model | +29.1% | +10.0% | 24% | 0.51 | 0.82 | -23% | 0.43 | 19 | 36% |
| Donchian + volatility target, 10,000 USD, without the model | +7.1% | +2.6% | 6% | 0.44 | 0.68 | -7% | 0.35 | 19 | 9% |
| Donchian, size 1, 10,000 USD, with the model | +28.8% | +9.9% | 24% | 0.51 | 0.81 | -23% | 0.43 | 19 | 36% |
| Donchian + volatility target, 10,000 USD, with the model | +7.1% | +2.6% | 6% | 0.44 | 0.68 | -7% | 0.35 | 19 | 9% |
| Donchian, size 1, 50,000,000 USD, without the model | +29.1% | +10.0% | 24% | 0.51 | 0.82 | -23% | 0.43 | 19 | 36% |
| Donchian + volatility target, 50,000,000 USD, without the model | +7.1% | +2.6% | 6% | 0.44 | 0.68 | -7% | 0.35 | 19 | 9% |
| Donchian, size 1, 50,000,000 USD, with the model | +11.1% | +4.0% | 24% | 0.28 | 0.44 | -26% | 0.16 | 19 | 36% |
| Donchian + volatility target, 50,000,000 USD, with the model | +5.0% | +1.8% | 6% | 0.32 | 0.50 | -8% | 0.23 | 19 | 9% |

