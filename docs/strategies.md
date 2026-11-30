# Writing strategies

Put `.py` files in the `strategies/` folder of your user directory. `backproof new-strategy Name` writes a template.

| Member | Role |
|---|---|
| `params` | default parameters; `--param name=value` overrides them, converted to the default's type |
| `grid` | values that `optimize`, `walk-forward` and the deflated Sharpe ratio explore (500 combinations at most) |
| `setup()` | create fresh state; raise `ValueError` for a combination that makes no sense |
| `prepare(prices)` | optional: compute indicators from the whole table. Convenient, and where look-ahead creeps in |
| `on_bar(bar)` | receives `date, open, high, low, close, volume`; returns exposure from -1 (short) to 1 (long) |

## Parameters

Raise `ValueError` in `setup()` for values that make no sense (a negative window, fast above slow): searches skip them and the
command line reports them.

## Stops and targets

```python
class MyStrategy(Strategy):
    stop_loss = 0.03      # leave 3% against the entry price
    take_profit = 0.02    # leave 2% in favour
```

The levels may also be set in `setup()` from parameters (`self.stop_loss = self.p["stop"]`), so that `optimize` can search
them. `None` or 0 switches a level off; a negative one is refused.

After a stop or target the engine stays flat until `on_bar` returns a different value than before. A gap beyond a stop fills at
the open. The entry price of a position is its first fill.

## Orders

A return value that is not a finite number (`None`, `nan`) counts as 0, flat; values beyond -1 and 1 are cut to them.

An order is sent only when the returned value changes, and filled at the next bar's open. The position is not rebalanced in
between.

Using `prepare` with pandas: compute rolling values (`prices.close.rolling(20).mean()`), keep them as a dictionary by date, read
them in `on_bar`. Anything that uses `shift(-n)`, `.mean()` of the whole column, or a scaler fitted on all rows will be rejected
by `validate`.

## Several markets

Subclass `backproof.multi.MultiStrategy` and write `on_bars(date, bars)`. Only dates present in every chosen market are used.
Return `{symbol: share}`; missing markets mean 0, negative shares are short, and the sizes are scaled to at most 1 in total.
Orders are sent when the answer changes. `grid` is used by `validate`, `optimize`, `walk-forward` and `overfit`, all of
which accept `--symbols`. `stop_loss` and
`take_profit` are refused, and `on_bar` is not used.
