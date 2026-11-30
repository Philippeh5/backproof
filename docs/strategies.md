# Writing strategies

Put `.py` files in the `strategies/` folder of your user directory. `backproof new-strategy Name` writes a template.

| Member | Role |
|---|---|
| `params` | default parameters; `--param name=value` overrides them, converted to the default's type |
| `grid` | values that `optimize`, `walk-forward` and the deflated Sharpe ratio explore (500 combinations at most) |
| `setup()` | create fresh state; raise `ValueError` for a combination that makes no sense |
| `prepare(prices)` | optional: compute indicators from the whole table. Convenient, and where look-ahead creeps in |
| `on_bar(bar)` | receives `date, open, high, low, close, volume`; returns exposure from -1 (short) to 1 (long) |

An order is sent only when the returned value changes, and filled at the next bar's open. The position is not rebalanced in
between.

Using `prepare` with pandas: compute rolling values (`prices.close.rolling(20).mean()`), keep them as a dictionary by date, read
them in `on_bar`. Anything that uses `shift(-n)`, `.mean()` of the whole column, or a scaler fitted on all rows will be rejected
by `validate`.
