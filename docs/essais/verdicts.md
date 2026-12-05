# Output of `backproof validate` for each strategy and market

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

## donchian on DEMO_A

**Validation of Donchian on DEMO_A**, 2019-01-01 to 2025-11-04, parameters {'entry': 20, 'exit': 10}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+127.0%, +165.7% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | PASS | 3.3% of random timings do as well (Sharpe 0.56, random median -0.13) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.41, 5% worst 0.14); the real Sharpe 0.56 is above 84% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 85% of them (median 0.15) |
| out_of_sample | FAIL | from 2023-10-17: no positive risk-adjusted return (Sharpe -0.78 against -1.20 for buying and holding) |
| deflated_sharpe | PASS | 98.5% probability of beating what luck gives over 1 combination(s), before 2023-10-17 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: out_of_sample)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 52 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +165.7% against -72.8% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2023-10-17: no positive risk-adjusted return (Sharpe -0.78 against -1.20 for buying and holding) |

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

## voltarget on DEMO_A

**Validation of VolTargetDonchian on DEMO_A**, 2019-01-01 to 2025-11-04, parameters {'entry': 20, 'exit': 10, 'target': 0.1, 'window': 20, 'band': 0.05, 'periods': 365}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+17.3%, +21.5% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | FAIL | 6.3% of random timings do as well (Sharpe 0.43, random median -0.14) |
| perturbed_prices | PASS | Sharpe stays positive on 98% of 200 noisy histories (median 0.34, 5% worst 0.08); the real Sharpe 0.43 is above 69% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 83% of them (median 0.06) |
| out_of_sample | FAIL | from 2023-10-17: no positive risk-adjusted return (Sharpe -1.06 against -1.20 for buying and holding) |
| deflated_sharpe | PASS | 97.0% probability of beating what luck gives over 1 combination(s), before 2023-10-17 (no grid declared: trials you ran elsewhere are not counted) |
| overfitting | N/A | no grid declared: there is no choice among variants to test |

**Verdict: REJECTED** (failed: random_timing, out_of_sample)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 52 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +21.5% against -72.8% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2023-10-17: no positive risk-adjusted return (Sharpe -1.06 against -1.20 for buying and holding) |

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
| deflated_sharpe | FAIL | 23.8% probability of beating what luck gives over 21 combination(s), before 2024-03-29 (21 recorded by 3 runs of optimize, more than the 7 in the grid) |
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
| deflated_sharpe | FAIL | 80.8% probability of beating what luck gives over 21 combination(s), before 2024-03-29 (21 recorded by 3 runs of optimize, more than the 7 in the grid) |
| overfitting | FAIL | the variant chosen on half the data ranks in the lower half of the other in 73% of 924 splits, and loses money there in 23% (7 variants) |

**Verdict: REJECTED** (failed: out_of_sample, deflated_sharpe, overfitting)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | PASS | at least 50 closed trades | 51 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +1027.2% against +120.3% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2024-03-29: no positive risk-adjusted return (Sharpe -0.17 against -0.08 for buying and holding) |

## ml on DEMO_A

**Validation of MLFilteredDonchian on DEMO_A**, 2019-01-01 to 2025-11-04, parameters {'entry': 20, 'exit': 10, 'threshold': 0.0, 'horizon': 5, 'train': 730, 'test': 90, 'model': 'logistic'}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+101.9%, +125.9% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | FAIL | 5.6% of random timings do as well (Sharpe 0.51, random median -0.13) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.43, 5% worst 0.18); the real Sharpe 0.51 is above 69% of them. For information, on 100 histories rebuilt from shuffled blocks of 20 bars (no trend or timing left) the real Sharpe is above 84% of them (median 0.11) |
| out_of_sample | FAIL | from 2023-10-17: no positive risk-adjusted return (Sharpe -0.78 against -1.20 for buying and holding) |
| deflated_sharpe | FAIL | 75.5% probability of beating what luck gives over 21 combination(s), before 2023-10-17 (21 recorded by 3 runs of optimize, more than the 7 in the grid) |
| overfitting | FAIL | the variant chosen on half the data ranks in the lower half of the other in 53% of 924 splits, and loses money there in 46% (7 variants) |

**Verdict: REJECTED** (failed: random_timing, out_of_sample, deflated_sharpe, overfitting)

**Gates** (a plain reading of the same run; they do not change the verdict)

| Gate | Result | Rule | What was found |
|---|---|---|---|
| min_trades | FAIL | at least 50 closed trades | 37 closed trades |
| beats_buy_and_hold | PASS | ahead of buying and holding, fees and slippage paid by both | +125.9% against -72.8% for buying and holding |
| out_of_sample | FAIL | positive risk-adjusted return after the split date | from 2023-10-17: no positive risk-adjusted return (Sharpe -0.78 against -1.20 for buying and holding) |

