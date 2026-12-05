"""Strategies of docs/essais-notes-trading.md. Research only: no order is ever placed.

One base rule (a breakout, written before any result was looked at, with its textbook settings 20 and 10 and no search), and three things done
to it: a volatility-targeting overlay, a constant-size control with the same average size, and a machine-learning filter on its entry signals.
Copy this file into the `strategies/` folder of a workspace (`run.sh` does it).
"""
from collections import deque
from math import isnan, log, sqrt

import numpy as np

from backproof import ml
from backproof.strategy import Strategy


class Donchian(Strategy):
    """Long when the close is above the highest close of the last `entry` bars; flat when it is below the lowest close of the last `exit` bars."""

    params = {"entry": 20, "exit": 10}

    def setup(self):
        if not 0 < self.p["exit"] <= self.p["entry"]:
            raise ValueError("exit must be between 1 and entry")
        self.closes = deque(maxlen=self.p["entry"])
        self.long = False

    def step(self, bar):
        """(in a position after this bar, this bar opened it). Uses this close and the closes before it only."""
        entered = False
        history = list(self.closes)
        if len(history) == self.p["entry"]:
            if not self.long and bar.close > max(history):
                self.long = entered = True
            elif self.long and bar.close < min(history[-self.p["exit"]:]):
                self.long = False
        self.closes.append(bar.close)
        return self.long, entered

    def on_bar(self, bar):
        return 1.0 if self.step(bar)[0] else 0.0


class VolTargetDonchian(Donchian):
    """The same signals, sized so that the volatility of the position is about `target` a year (realised over `window` bars), never above 1.

    The engine does not lend: when the market is calmer than the target the size is capped at the whole account, so this can only reduce risk.
    The size changes only when it moves by `band` or more, so that small daily changes do not pay fees."""

    params = {**Donchian.params, "target": 0.10, "window": 20, "band": 0.05, "periods": 365}

    def setup(self):
        super().setup()
        self.moves = deque(maxlen=self.p["window"])
        self.last = None
        self.held = 0.0

    def on_bar(self, bar):
        long, _ = self.step(bar)
        if self.last is not None:
            self.moves.append(log(bar.close / self.last))
        self.last = bar.close
        if not long or len(self.moves) < self.p["window"]:
            self.held = 0.0
            return 0.0
        vol = float(np.std(self.moves, ddof=1)) * sqrt(self.p["periods"])
        size = 1.0 if vol <= 1e-12 else min(1.0, self.p["target"] / vol)
        if self.held == 0.0 or abs(size - self.held) >= self.p["band"]:
            self.held = size
        return self.held


class ConstantDonchian(Donchian):
    """The control of the overlay: the same signals at one fixed size, taken as the average size the overlay had while in a position."""

    params = {**Donchian.params, "exposure": 0.2}

    def on_bar(self, bar):
        return self.p["exposure"] if self.step(bar)[0] else 0.0


class MLFilteredDonchian(Donchian):
    """Filtration, not prediction: a breakout is taken only if, at its close, a model that saw the past only gives a probability of a rise over the
    next `horizon` bars above `threshold`. The exit is the rule's own. The model (logistic regression, built in) is refitted every `test` bars on the
    last `train` bars whose outcome was already known (`backproof.ml.walk_forward`). Threshold 0 keeps every signal: the unfiltered baseline,
    traded over the same period (the model needs its first `train` bars before it can say anything)."""

    params = {**Donchian.params, "threshold": 0.55, "horizon": 5, "train": 730, "test": 90, "model": "logistic"}
    grid = {"threshold": [0.0, 0.50, 0.52, 0.54, 0.56, 0.58, 0.60]}

    def setup(self):
        super().setup()
        self.at = -1
        self.taking = False

    def prepare(self, prices):
        found, _, _ = ml.walk_forward(prices, self.p["model"], self.p["horizon"], self.p["train"], self.p["test"], 0, strict=False)
        self.probability = found.to_numpy()

    def on_bar(self, bar):
        self.at += 1
        long, entered = self.step(bar)
        if not long:
            self.taking = False
        elif entered:
            p = self.probability[self.at]
            self.taking = not isnan(p) and p > self.p["threshold"]
        return 1.0 if long and self.taking else 0.0
