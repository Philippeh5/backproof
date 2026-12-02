"""A strategy that learns as it goes: a model retrained every few bars on a rolling window of the past, with no look-ahead.

Subclass `AdaptiveModel`, or use the shipped `AdaptiveModel` strategy in `strategies/ai.py`. At each bar it may retrain on the most
recent `train_bars` rows whose label (a rise over `horizon` bars) is already known, then turns the predicted probability of a rise
into a position. The features are those of `backproof ml`. It works in every mode: `backtest`, `validate`, `backtest --pairs`,
`hyperopt` and `paper`. `validate` checks that no decision uses the future.
"""
import numpy as np

from backproof import ml
from backproof.strategy import Strategy


class AdaptiveModel(Strategy):
    """Long when the model's probability of a rise is above `threshold` (short when below 1 - threshold, if `short`)."""

    params = {"model": "ridge", "horizon": 5, "train_bars": 500, "retrain_every": 50, "threshold": 0.55, "short": False}
    grid = {"horizon": [1, 5, 10], "threshold": [0.52, 0.55, 0.6], "retrain_every": [25, 100]}

    def setup(self):
        p = self.p
        if p["model"] not in ml.MODELS:
            raise ValueError(f"model is one of {', '.join(ml.MODELS)}")
        if p["horizon"] < 1 or p["train_bars"] < 100 or p["retrain_every"] < 1 or not 0.5 <= p["threshold"] < 1:
            raise ValueError("horizon >= 1, train_bars >= 100, retrain_every >= 1 and a threshold from 0.5 to 1 are needed")
        self.model, self.last_trained, self.trainings = None, None, 0

    def prepare(self, prices):
        p = self.p
        self.x, self.y = ml.features(prices), ml.labels(prices, p["horizon"])
        self.usable = self.x.notna().all(axis=1).to_numpy()
        self.row = {date: i for i, date in enumerate(prices.index)}
        self.values = self.x.to_numpy()
        self.target = self.y.to_numpy()

    def train(self, i):
        p = self.p
        rows = np.arange(max(i - p["train_bars"], 0), i - p["horizon"] + 1)  # their labels end at bar i at the latest
        rows = rows[self.usable[rows] & ~np.isnan(self.target[rows])]
        labels = self.target[rows]
        if len(rows) < 50 or len(np.unique(labels)) < 2:
            self.model = None
            return
        data = self.values[rows]
        self.mean, self.std = data.mean(axis=0), data.std(axis=0)
        self.std[self.std == 0] = 1
        self.model = ml.make(p["model"])
        self.model.fit((data - self.mean) / self.std, labels)
        self.trainings += 1

    def on_bar(self, bar):
        i = self.row[bar.date]
        if i < ml.MEMORY + self.p["horizon"] or not self.usable[i]:
            return 0.0
        if self.last_trained is None or i - self.last_trained >= self.p["retrain_every"]:
            self.train(i)
            self.last_trained = i
        if self.model is None:
            return 0.0
        probability = float(self.model.predict(((self.values[i] - self.mean) / self.std)[None, :])[0])
        if probability > self.p["threshold"]:
            return 1.0
        return -1.0 if self.p["short"] and probability < 1 - self.p["threshold"] else 0.0
