# Output of `backproof validate` on seven markets

The filter was validated with the threshold chosen on the past of each market; its deflated Sharpe ratio counts all 49 combinations (7 thresholds on 7 markets) tried in this study.

## donchian on BTCUSDT

**Validation of Donchian on BTCUSDT**, 2018-01-01 to 2026-11-30, parameters {'entry': 20, 'exit': 10}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+609.8%, +762.6% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 3.7% of random timings do as well (Sharpe 0.83, random median 0.32) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.72, 5% worst 0.48); the real Sharpe 0.83 is above 79% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 76% of them (median 0.54) |
| out_of_sample | PASS | from 2024-03-29: positive and not below buying and holding (Sharpe 0.51 against 0.09 for buying and holding) |
| deflated_sharpe | PASS | 99.1% probability of beating what luck gives over 1 combination(s), before 2024-03-29 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: NOT REJECTED**

Not being rejected does not show that the strategy will make money.

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 65 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +762.6% against +344.8% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2024-03-29: positive and not below buying and holding (Sharpe 0.51 against 0.09 for buying and holding) |

## donchian on ETHUSDT

**Validation of Donchian on ETHUSDT**, 2018-01-01 to 2026-11-30, parameters {'entry': 20, 'exit': 10}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+1362.9%, +1677.9% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 1.3% of random timings do as well (Sharpe 0.89, random median 0.25) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.94, 5% worst 0.71); the real Sharpe 0.89 is above 38% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 77% of them (median 0.67) |
| out_of_sample | FAIL | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.17 against -0.08 for buying and holding) |
| deflated_sharpe | PASS | 99.9% probability of beating what luck gives over 1 combination(s), before 2024-03-29 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: out_of_sample)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 65 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +1677.9% against +120.3% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.17 against -0.08 for buying and holding) |

## donchian on SOLUSDT

**Validation of Donchian on SOLUSDT**, 2020-08-11 to 2026-11-30, parameters {'entry': 20, 'exit': 10}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+10301.8%, +11805.2% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 0.3% of random timings do as well (Sharpe 1.42, random median 0.51) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 1.26, 5% worst 0.95); the real Sharpe 1.42 is above 86% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 88% of them (median 1.00) |
| out_of_sample | PASS | from 2025-01-09: positive and not below buying and holding (Sharpe 0.70 against -0.28 for buying and holding) |
| deflated_sharpe | PASS | 100.0% probability of beating what luck gives over 1 combination(s), before 2025-01-09 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: NOT REJECTED**

Not being rejected does not show that the strategy will make money.

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | FAIL | at least 50 closed trades | 45 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +11805.2% against +2096.8% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2025-01-09: positive and not below buying and holding (Sharpe 0.70 against -0.28 for buying and holding) |

## donchian on BNBUSDT

**Validation of Donchian on BNBUSDT**, 2018-01-01 to 2026-11-30, parameters {'entry': 20, 'exit': 10}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+2379.0%, +2940.1% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 4.7% of random timings do as well (Sharpe 0.93, random median 0.54) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.93, 5% worst 0.73); the real Sharpe 0.93 is above 50% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 73% of them (median 0.68) |
| out_of_sample | FAIL | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.61 against 0.17 for buying and holding) |
| deflated_sharpe | PASS | 100.0% probability of beating what luck gives over 1 combination(s), before 2024-03-29 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: out_of_sample)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 68 closed trades |
| beats_buy_and_hold | FAIL | ahead of buying and holding, fees and slippage paid by both | +2940.1% against +6454.9% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.61 against 0.17 for buying and holding) |

## donchian on XRPUSDT

**Validation of Donchian on XRPUSDT**, 2018-05-04 to 2026-11-30, parameters {'entry': 20, 'exit': 10}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+730.6%, +882.6% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 3.7% of random timings do as well (Sharpe 0.73, random median 0.21) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.66, 5% worst 0.47); the real Sharpe 0.73 is above 69% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 73% of them (median 0.50) |
| out_of_sample | PASS | from 2024-05-05: positive and not below buying and holding (Sharpe 1.24 against 0.67 for buying and holding) |
| deflated_sharpe | FAIL | 92.2% probability of beating what luck gives over 1 combination(s), before 2024-05-05 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: deflated_sharpe)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 56 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +882.6% against +5.8% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2024-05-05: positive and not below buying and holding (Sharpe 1.24 against 0.67 for buying and holding) |

## donchian on ADAUSDT

**Validation of Donchian on ADAUSDT**, 2018-04-17 to 2026-11-30, parameters {'entry': 20, 'exit': 10}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+740.5%, +903.3% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 1.3% of random timings do as well (Sharpe 0.73, random median 0.13) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.74, 5% worst 0.48); the real Sharpe 0.73 is above 48% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 76% of them (median 0.39) |
| out_of_sample | FAIL | from 2024-04-30: no positive risk-adjusted return (Sharpe -0.35 against -0.02 for buying and holding) |
| deflated_sharpe | PASS | 99.7% probability of beating what luck gives over 1 combination(s), before 2024-04-30 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: out_of_sample)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 59 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +903.3% against -39.4% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2024-04-30: no positive risk-adjusted return (Sharpe -0.35 against -0.02 for buying and holding) |

## donchian on LINKUSDT

**Validation of Donchian on LINKUSDT**, 2019-01-16 to 2026-11-30, parameters {'entry': 20, 'exit': 10}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+542.2%, +685.2% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | FAIL | 13.3% of random timings do as well (Sharpe 0.72, random median 0.46) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.77, 5% worst 0.52); the real Sharpe 0.72 is above 35% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 58% of them (median 0.63) |
| out_of_sample | WARN | from 2024-07-21: positive, but below buying and holding (Sharpe 0.17 against 0.19 for buying and holding) |
| deflated_sharpe | PASS | 98.4% probability of beating what luck gives over 1 combination(s), before 2024-07-21 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: random_timing)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 67 closed trades |
| beats_buy_and_hold | FAIL | ahead of buying and holding, fees and slippage paid by both | +685.2% against +1778.9% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2024-07-21: positive, but below buying and holding (Sharpe 0.17 against 0.19 for buying and holding) |

## voltarget on BTCUSDT

**Validation of VolTargetDonchian on BTCUSDT**, 2018-01-01 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'target': 0.1, 'window': 20, 'band': 0.05, 'periods': 365}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+98.9%, +109.5% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 1.0% of random timings do as well (Sharpe 1.02, random median 0.30) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.85, 5% worst 0.59); the real Sharpe 1.02 is above 86% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 86% of them (median 0.56) |
| out_of_sample | PASS | from 2024-03-29: positive and not below buying and holding (Sharpe 0.44 against 0.09 for buying and holding) |
| deflated_sharpe | PASS | 100.0% probability of beating what luck gives over 1 combination(s), before 2024-03-29 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: NOT REJECTED**

Not being rejected does not show that the strategy will make money.

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 65 closed trades |
| beats_buy_and_hold | FAIL | ahead of buying and holding, fees and slippage paid by both | +109.5% against +344.8% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2024-03-29: positive and not below buying and holding (Sharpe 0.44 against 0.09 for buying and holding) |

## voltarget on ETHUSDT

**Validation of VolTargetDonchian on ETHUSDT**, 2018-01-01 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'target': 0.1, 'window': 20, 'band': 0.05, 'periods': 365}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+86.6%, +93.6% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 1.3% of random timings do as well (Sharpe 0.93, random median 0.25) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.89, 5% worst 0.64); the real Sharpe 0.93 is above 62% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 79% of them (median 0.59) |
| out_of_sample | FAIL | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.21 against -0.08 for buying and holding) |
| deflated_sharpe | PASS | 100.0% probability of beating what luck gives over 1 combination(s), before 2024-03-29 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: out_of_sample)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 65 closed trades |
| beats_buy_and_hold | FAIL | ahead of buying and holding, fees and slippage paid by both | +93.6% against +120.3% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.21 against -0.08 for buying and holding) |

## voltarget on SOLUSDT

**Validation of VolTargetDonchian on SOLUSDT**, 2020-08-11 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'target': 0.1, 'window': 20, 'band': 0.05, 'periods': 365}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+116.3%, +120.6% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 0.3% of random timings do as well (Sharpe 1.37, random median 0.50) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 1.18, 5% worst 0.93); the real Sharpe 1.37 is above 90% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 89% of them (median 0.88) |
| out_of_sample | PASS | from 2025-01-09: positive and not below buying and holding (Sharpe 0.71 against -0.28 for buying and holding) |
| deflated_sharpe | PASS | 100.0% probability of beating what luck gives over 1 combination(s), before 2025-01-09 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: NOT REJECTED**

Not being rejected does not show that the strategy will make money.

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | FAIL | at least 50 closed trades | 45 closed trades |
| beats_buy_and_hold | FAIL | ahead of buying and holding, fees and slippage paid by both | +120.6% against +2096.8% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2025-01-09: positive and not below buying and holding (Sharpe 0.71 against -0.28 for buying and holding) |

## voltarget on BNBUSDT

**Validation of VolTargetDonchian on BNBUSDT**, 2018-01-01 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'target': 0.1, 'window': 20, 'band': 0.05, 'periods': 365}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+106.3%, +116.5% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 1.7% of random timings do as well (Sharpe 0.96, random median 0.48) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.92, 5% worst 0.62); the real Sharpe 0.96 is above 62% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 82% of them (median 0.62) |
| out_of_sample | FAIL | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.05 against 0.17 for buying and holding) |
| deflated_sharpe | PASS | 100.0% probability of beating what luck gives over 1 combination(s), before 2024-03-29 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: out_of_sample)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 68 closed trades |
| beats_buy_and_hold | FAIL | ahead of buying and holding, fees and slippage paid by both | +116.5% against +6454.9% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.05 against 0.17 for buying and holding) |

## voltarget on XRPUSDT

**Validation of VolTargetDonchian on XRPUSDT**, 2018-05-04 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'target': 0.1, 'window': 20, 'band': 0.05, 'periods': 365}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+66.3%, +71.6% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 2.7% of random timings do as well (Sharpe 0.77, random median 0.17) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.69, 5% worst 0.42); the real Sharpe 0.77 is above 70% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 79% of them (median 0.47) |
| out_of_sample | PASS | from 2024-05-05: positive and not below buying and holding (Sharpe 1.21 against 0.67 for buying and holding) |
| deflated_sharpe | FAIL | 94.3% probability of beating what luck gives over 1 combination(s), before 2024-05-05 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: deflated_sharpe)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 56 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +71.6% against +5.8% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2024-05-05: positive and not below buying and holding (Sharpe 1.21 against 0.67 for buying and holding) |

## voltarget on ADAUSDT

**Validation of VolTargetDonchian on ADAUSDT**, 2018-04-17 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'target': 0.1, 'window': 20, 'band': 0.05, 'periods': 365}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+96.8%, +102.2% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 1.0% of random timings do as well (Sharpe 0.86, random median 0.12) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.83, 5% worst 0.56); the real Sharpe 0.86 is above 58% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 87% of them (median 0.43) |
| out_of_sample | FAIL | from 2024-04-30: no positive risk-adjusted return (Sharpe -0.18 against -0.02 for buying and holding) |
| deflated_sharpe | PASS | 99.9% probability of beating what luck gives over 1 combination(s), before 2024-04-30 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: out_of_sample)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 59 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +102.2% against -39.4% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2024-04-30: no positive risk-adjusted return (Sharpe -0.18 against -0.02 for buying and holding) |

## voltarget on LINKUSDT

**Validation of VolTargetDonchian on LINKUSDT**, 2019-01-16 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'target': 0.1, 'window': 20, 'band': 0.05, 'periods': 365}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+44.2%, +48.3% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | FAIL | 28.6% of random timings do as well (Sharpe 0.59, random median 0.40) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.64, 5% worst 0.42); the real Sharpe 0.59 is above 34% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 51% of them (median 0.55) |
| out_of_sample | WARN | from 2024-07-21: positive, but below buying and holding (Sharpe 0.16 against 0.19 for buying and holding) |
| deflated_sharpe | PASS | 96.3% probability of beating what luck gives over 1 combination(s), before 2024-07-21 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: random_timing)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 67 closed trades |
| beats_buy_and_hold | FAIL | ahead of buying and holding, fees and slippage paid by both | +48.3% against +1778.9% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2024-07-21: positive, but below buying and holding (Sharpe 0.16 against 0.19 for buying and holding) |

## ml on BTCUSDT

**Validation of MLFilteredDonchian on BTCUSDT**, 2018-01-01 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'threshold': 0.0, 'horizon': 5, 'train': 730, 'test': 90, 'model': 'logistic'}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+368.3%, +447.4% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 4.7% of random timings do as well (Sharpe 0.76, random median 0.27) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.67, 5% worst 0.42); the real Sharpe 0.76 is above 73% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 76% of them (median 0.51) |
| out_of_sample | PASS | from 2024-03-29: positive and not below buying and holding (Sharpe 0.51 against 0.09 for buying and holding) |
| deflated_sharpe | FAIL | 10.9% probability of beating what luck gives over 49 combination(s), before 2024-03-29 (49 recorded by 7 runs of optimize, more than the 7 in the grid) |
| overfitting | PASS | the variant chosen on half the data ranks in the lower half of the other in 6% of 924 splits, and loses money there in 12% (7 variants) |

**Verdict: REJECTED** (failed: deflated_sharpe)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 52 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +447.4% against +344.8% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2024-03-29: positive and not below buying and holding (Sharpe 0.51 against 0.09 for buying and holding) |

## ml on ETHUSDT

**Validation of MLFilteredDonchian on ETHUSDT**, 2018-01-01 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'threshold': 0.0, 'horizon': 5, 'train': 730, 'test': 90, 'model': 'logistic'}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+867.3%, +1027.2% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 2.0% of random timings do as well (Sharpe 0.84, random median 0.21) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.84, 5% worst 0.58); the real Sharpe 0.84 is above 50% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 80% of them (median 0.57) |
| out_of_sample | FAIL | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.17 against -0.08 for buying and holding) |
| deflated_sharpe | FAIL | 68.2% probability of beating what luck gives over 49 combination(s), before 2024-03-29 (49 recorded by 7 runs of optimize, more than the 7 in the grid) |
| overfitting | FAIL | the variant chosen on half the data ranks in the lower half of the other in 73% of 924 splits, and loses money there in 23% (7 variants) |

**Verdict: REJECTED** (failed: out_of_sample, deflated_sharpe, overfitting)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 51 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +1027.2% against +120.3% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.17 against -0.08 for buying and holding) |

## ml on SOLUSDT

**Validation of MLFilteredDonchian on SOLUSDT**, 2020-08-11 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'threshold': 0.0, 'horizon': 5, 'train': 730, 'test': 90, 'model': 'logistic'}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+1123.2%, +1238.4% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 3.7% of random timings do as well (Sharpe 1.14, random median 0.42) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.87, 5% worst 0.55); the real Sharpe 1.14 is above 92% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 80% of them (median 0.81) |
| out_of_sample | PASS | from 2025-01-09: positive and not below buying and holding (Sharpe 0.70 against -0.28 for buying and holding) |
| deflated_sharpe | FAIL | 81.4% probability of beating what luck gives over 49 combination(s), before 2025-01-09 (49 recorded by 7 runs of optimize, more than the 7 in the grid) |
| overfitting | PASS | the variant chosen on half the data ranks in the lower half of the other in 12% of 924 splits, and loses money there in 1% (7 variants) |

**Verdict: REJECTED** (failed: deflated_sharpe)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | FAIL | at least 50 closed trades | 30 closed trades |
| beats_buy_and_hold | FAIL | ahead of buying and holding, fees and slippage paid by both | +1238.4% against +2096.8% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2025-01-09: positive and not below buying and holding (Sharpe 0.70 against -0.28 for buying and holding) |

## ml on BNBUSDT

**Validation of MLFilteredDonchian on BNBUSDT**, 2018-01-01 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'threshold': 0.0, 'horizon': 5, 'train': 730, 'test': 90, 'model': 'logistic'}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+1951.6%, +2283.7% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 2.7% of random timings do as well (Sharpe 0.92, random median 0.50) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.87, 5% worst 0.67); the real Sharpe 0.92 is above 67% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 81% of them (median 0.62) |
| out_of_sample | FAIL | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.61 against 0.17 for buying and holding) |
| deflated_sharpe | FAIL | 55.2% probability of beating what luck gives over 49 combination(s), before 2024-03-29 (49 recorded by 7 runs of optimize, more than the 7 in the grid) |
| overfitting | PASS | the variant chosen on half the data ranks in the lower half of the other in 0% of 924 splits, and loses money there in 11% (7 variants) |

**Verdict: REJECTED** (failed: out_of_sample, deflated_sharpe)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 50 closed trades |
| beats_buy_and_hold | FAIL | ahead of buying and holding, fees and slippage paid by both | +2283.7% against +6454.9% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.61 against 0.17 for buying and holding) |

## ml on XRPUSDT

**Validation of MLFilteredDonchian on XRPUSDT**, 2018-05-04 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'threshold': 0.0, 'horizon': 5, 'train': 730, 'test': 90, 'model': 'logistic'}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+1545.9%, +1761.4% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 1.0% of random timings do as well (Sharpe 0.88, random median 0.16) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.80, 5% worst 0.61); the real Sharpe 0.88 is above 78% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 89% of them (median 0.44) |
| out_of_sample | PASS | from 2024-05-05: positive and not below buying and holding (Sharpe 1.24 against 0.67 for buying and holding) |
| deflated_sharpe | FAIL | 33.4% probability of beating what luck gives over 49 combination(s), before 2024-05-05 (49 recorded by 7 runs of optimize, more than the 7 in the grid) |
| overfitting | PASS | the variant chosen on half the data ranks in the lower half of the other in 1% of 924 splits, and loses money there in 4% (7 variants) |

**Verdict: REJECTED** (failed: deflated_sharpe)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | FAIL | at least 50 closed trades | 41 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +1761.4% against +5.8% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2024-05-05: positive and not below buying and holding (Sharpe 1.24 against 0.67 for buying and holding) |

## ml on ADAUSDT

**Validation of MLFilteredDonchian on ADAUSDT**, 2018-04-17 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'threshold': 0.0, 'horizon': 5, 'train': 730, 'test': 90, 'model': 'logistic'}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+297.8%, +358.0% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | FAIL | 5.6% of random timings do as well (Sharpe 0.59, random median 0.11) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.60, 5% worst 0.36); the real Sharpe 0.59 is above 47% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 76% of them (median 0.33) |
| out_of_sample | FAIL | from 2024-04-30: no positive risk-adjusted return (Sharpe -0.35 against -0.02 for buying and holding) |
| deflated_sharpe | FAIL | 0.3% probability of beating what luck gives over 49 combination(s), before 2024-04-30 (49 recorded by 7 runs of optimize, more than the 7 in the grid) |
| overfitting | WARN | the variant chosen on half the data ranks in the lower half of the other in 5% of 924 splits, and loses money there in 43% (7 variants) |

**Verdict: REJECTED** (failed: random_timing, out_of_sample, deflated_sharpe)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | FAIL | at least 50 closed trades | 47 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +358.0% against -39.4% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2024-04-30: no positive risk-adjusted return (Sharpe -0.35 against -0.02 for buying and holding) |

## ml on LINKUSDT

**Validation of MLFilteredDonchian on LINKUSDT**, 2019-01-16 to 2026-11-30, parameters {'entry': 20, 'exit': 10, 'threshold': 0.54, 'horizon': 5, 'train': 730, 'test': 90, 'model': 'logistic'}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+68.4%, +69.9% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | FAIL | 19.3% of random timings do as well (Sharpe 0.41, random median 0.12) |
| perturbed_prices | FAIL | Sharpe stays positive on 67% of 200 noisy histories (median 0.11, 5% worst -0.28); the real Sharpe 0.41 is above 90% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 71% of them (median 0.23) |
| out_of_sample | PASS | from 2024-07-21: positive and not below buying and holding (Sharpe 0.64 against 0.19 for buying and holding) |
| deflated_sharpe | FAIL | 52.7% probability of beating what luck gives over 49 combination(s), before 2024-07-21 (49 recorded by 7 runs of optimize, more than the 7 in the grid) |
| overfitting | FAIL | the variant chosen on half the data ranks in the lower half of the other in 65% of 924 splits, and loses money there in 55% (7 variants) |

**Verdict: REJECTED** (failed: random_timing, perturbed_prices, deflated_sharpe, overfitting)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | FAIL | at least 50 closed trades | 3 closed trades |
| beats_buy_and_hold | FAIL | ahead of buying and holding, fees and slippage paid by both | +69.9% against +1778.9% for buying and holding |
| out_of_sample | PASS | positive risk-adjusted return after the split date | from 2024-07-21: positive and not below buying and holding (Sharpe 0.64 against 0.19 for buying and holding) |

