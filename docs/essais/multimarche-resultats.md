# Seven markets: numbers of docs/essais-notes-trading.md

Output of `docs/essais/multimarche.py` (BTC, ETH, SOL, BNB, XRP, ADA, LINK; Binance public daily candles up to 2026-11-30; fee 0.10%, slippage 0.05%; each market split 70/30 on its own bars).

## The base rule, out of sample (Sharpe ratio after each market's own split)

| Market | Bars | Out of sample from | Buy and hold | Rule | Closed trades | Max drawdown | Rule above hold | Rule positive |
|---|---|---|---|---|---|---|---|---|
| BTCUSDT | 3256 | 2024-03-29 | +0.09 | +0.51 | 19 | -23% | yes | yes |
| ETHUSDT | 3256 | 2024-03-29 | -0.08 | -0.17 | 21 | -53% | no | no |
| SOLUSDT | 2303 | 2025-01-09 | -0.28 | +0.70 | 13 | -35% | yes | yes |
| BNBUSDT | 3256 | 2024-03-29 | +0.17 | -0.61 | 27 | -56% | no | no |
| XRPUSDT | 3133 | 2024-05-05 | +0.67 | +1.24 | 16 | -41% | yes | yes |
| ADAUSDT | 3150 | 2024-04-30 | -0.02 | -0.35 | 21 | -80% | no | no |
| LINKUSDT | 2876 | 2024-07-21 | +0.19 | +0.17 | 22 | -46% | no | yes |

## Volatility targeting against its fixed-size control (Sharpe ratio)

| Market | Average size while in a position | Before: rule | Before: overlay | Before: control | After: rule | After: overlay | After: control | Drawdown after: rule | Drawdown after: overlay | Overlay above control, after |
|---|---|---|---|---|---|---|---|---|---|---|
| BTCUSDT | 22% | +0.93 | +1.21 | +0.89 | +0.51 | +0.44 | +0.53 | -23% | -7% | no |
| ETHUSDT | 16% | +1.21 | +1.29 | +1.08 | -0.17 | -0.21 | -0.13 | -53% | -11% | no |
| SOLUSDT | 12% | +1.64 | +1.58 | +1.60 | +0.70 | +0.71 | +0.59 | -35% | -7% | yes |
| BNBUSDT | 19% | +1.28 | +1.31 | +0.95 | -0.61 | -0.05 | -0.59 | -56% | -13% | yes |
| XRPUSDT | 15% | +0.55 | +0.59 | +0.46 | +1.24 | +1.21 | +1.17 | -41% | -6% | yes |
| ADAUSDT | 13% | +1.08 | +1.13 | +1.03 | -0.35 | -0.18 | -0.04 | -80% | -13% | no |
| LINKUSDT | 12% | +0.89 | +0.75 | +0.73 | +0.17 | +0.16 | +0.15 | -46% | -8% | yes |

## The ML filter (Sharpe ratio; closed trades after the split in brackets)

| Market | Threshold chosen on the past (0 = none) | Best above 0 | Before: every signal | Before: filter forced | After: every signal | After: filter chosen | After: filter forced |
|---|---|---|---|---|---|---|---|
| BTCUSDT | 0.0 | 0.5 | +1.05 | -0.14 | +0.51 (19) | +0.51 (19) | +0.93 (9) |
| ETHUSDT | 0.0 | 0.5 | +1.47 | +1.43 | -0.17 (21) | -0.17 (21) | -0.42 (12) |
| SOLUSDT | 0.0 | 0.56 | +1.81 | +1.19 | +0.70 (13) | +0.70 (13) | -0.18 (2) |
| BNBUSDT | 0.0 | 0.5 | +1.61 | +0.87 | -0.61 (27) | -0.61 (27) | -0.83 (15) |
| XRPUSDT | 0.0 | 0.58 | +0.92 | +0.09 | +1.24 (16) | +1.24 (16) | +0.00 (0) |
| ADAUSDT | 0.0 | 0.52 | +1.16 | +0.23 | -0.35 (21) | -0.35 (21) | -0.82 (4) |
| LINKUSDT | 0.54 | 0.54 | +0.01 | +0.35 | +0.17 (22) | +0.64 (2) | +0.64 (2) |

## Control with no timing information: 20 histories per market, bars drawn again one by one (so 140 in all)

| Out-of-sample Sharpe ratio | Median, all | Above 0 in | Median, per market (BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT, XRPUSDT, ADAUSDT, LINKUSDT) |
|---|---|---|---|
| Rule alone | +0.30 | 97 of 140 | +0.48, +0.33, +0.62, +0.73, +0.05, +0.14, +0.43 |
| Rule minus buy and hold | -0.38 | 37 of 140 | -0.57, -0.42, -0.44, -0.48, -0.31, +0.04, -0.42 |
| Overlay minus rule | -0.02 | 63 of 140 | -0.04, -0.04, -0.08, +0.03, -0.01, +0.00, -0.05 |
| Overlay minus fixed-size control | +0.02 | 73 of 140 | -0.02, +0.01, -0.03, +0.06, +0.03, +0.03, +0.04 |
| Filter chosen on the past minus every signal | +0.00 | 27 of 140 | -0.02, +0.00, -0.00, +0.00, +0.00, -0.13, +0.00 |
| Filter forced on minus every signal | -0.30 | 44 of 140 | -0.31, -0.14, -0.51, -0.20, +0.07, -0.45, -0.51 |

