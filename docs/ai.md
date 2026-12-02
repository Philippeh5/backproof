# A strategy that learns as it goes

`AdaptiveModel` (in `strategies/ai.py` after `backproof init`, library code in `backproof.ai`) retrains a model every few bars on a
rolling window of the past, then turns the predicted probability of a rise into a position. It is the backproof version of the
adaptive-model idea of FreqAI: the model is never trained once on everything, and never sees a label before its outcome is known.

```bash
backproof backtest -s AdaptiveModel --pairs BTC/USDT ETH/USDT --timeframe 1d --stake-amount 500
backproof validate -s AdaptiveModel --symbol BTCUSDT
backproof hyperopt -s AdaptiveModel --pairs BTC/USDT ETH/USDT --epochs 50 --spaces buy
```

| Setting | Meaning |
|---|---|
| `model` | `ridge`, `logistic`, or with scikit-learn `forest`, `boosting` |
| `horizon` | the model predicts whether the price is higher this many bars later |
| `train_bars` | how many recent bars the model learns from |
| `retrain_every` | bars between two retrainings |
| `threshold` | long above this probability; with `short`, short below one minus it |

- Features are those of `backproof ml` (returns, volatility, distance to averages, range, volume), each using bars up to its own only.
- A row is used for training only when its outcome (the price `horizon` bars later) is already known, and the scaling is learnt on
  the training rows alone. `validate` runs the causality check on it like on any strategy; a test also checks that no label is used
  early.
- Subclass it to change the features (`prepare`) or the model, as with any strategy. Adaptive retraining makes a backtest slower:
  one training per `retrain_every` bars and per pair.
- It works wherever a strategy does: `backtest`, `validate`, `stress`, `backtest --pairs`, `hyperopt` and `paper`. A good result
  proves little by itself: run `validate`, and read [validation.md](validation.md).
