"""A strategy that retrains a model as it goes (see backproof.ai): copy it and change the parameters, the features or the model."""
from backproof.ai import AdaptiveModel as Base


class AdaptiveModel(Base):
    """Ridge regression on price and volume features, retrained every 50 bars on the last 500 whose outcome is known."""

    params = {"model": "ridge", "horizon": 5, "train_bars": 500, "retrain_every": 50, "threshold": 0.55, "short": False}
    grid = {"horizon": [1, 5, 10], "threshold": [0.52, 0.55, 0.6], "retrain_every": [25, 100]}
