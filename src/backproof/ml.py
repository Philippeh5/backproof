"""Machine learning, walk-forward, without looking ahead.

At each step a model is trained on past rows whose labels were already known, then predicts the following period. A label looks
`horizon` bars ahead, so the last `horizon` rows before each test period are left out of training (purging).
Ridge and logistic regression are built in; random forest and gradient boosting need scikit-learn (`pip install scikit-learn`).
"""
import numpy as np
import pandas as pd

from backproof import engine
from backproof.validate import Replay, costs, periods_of
from backproof.workspace import UsageError

MODELS = ("ridge", "logistic", "forest", "boosting")
MEMORY = 50  # bars a feature row looks back on, itself included (the longest window below)


def features(prices):
    """Every column at row t uses bars up to t only."""
    close, ret = prices.close, np.log(prices.close).diff()
    vol = ret.rolling(20).std()
    volume = np.log1p(prices.volume)
    spread = volume.rolling(20).std()
    # a constant volume (missing in many files) carries no information: 0, not a division by zero that would drop the row
    volume_z = ((volume - volume.rolling(20).mean()) / spread).mask(spread == 0, 0.0)
    out = pd.DataFrame({
        "ret_1": ret, "ret_5": ret.rolling(5).sum(), "ret_20": ret.rolling(20).sum(),
        "volatility_20": vol, "volatility_ratio": ret.rolling(5).std() / vol,
        "to_mean_10": close / close.rolling(10).mean() - 1, "to_mean_50": close / close.rolling(50).mean() - 1,
        "range": (prices.high - prices.low) / close, "body": (prices.close - prices.open) / close,
        "volume_z": volume_z,
    })
    return out.replace([np.inf, -np.inf], np.nan)


def labels(prices, horizon):
    """1 if the price is higher `horizon` bars later. Unknown (NaN) for the last rows."""
    later = prices.close.shift(-horizon)
    return (later > prices.close).astype(float).where(later.notna())


class Ridge:
    def __init__(self, penalty=10.0):
        self.penalty = penalty

    def fit(self, x, y):
        a = np.column_stack([np.ones(len(x)), x])
        reg = self.penalty * np.eye(a.shape[1])
        reg[0, 0] = 0
        self.w = np.linalg.solve(a.T @ a + reg, a.T @ y)

    def predict(self, x):
        return np.clip(np.column_stack([np.ones(len(x)), x]) @ self.w, 0, 1)


class Logistic(Ridge):
    """Newton's method (iteratively reweighted least squares) with the same penalty."""

    def fit(self, x, y):
        a = np.column_stack([np.ones(len(x)), x])
        reg = self.penalty * np.eye(a.shape[1])
        reg[0, 0] = 1e-9
        w = np.zeros(a.shape[1])
        for _ in range(50):
            p = 1 / (1 + np.exp(-np.clip(a @ w, -30, 30)))
            step = np.linalg.solve((a * (p * (1 - p))[:, None]).T @ a + reg, a.T @ (p - y) + reg @ w)
            w -= step
            if np.abs(step).max() < 1e-8:
                break
        self.w = w

    def predict(self, x):
        return 1 / (1 + np.exp(-np.clip(np.column_stack([np.ones(len(x)), x]) @ self.w, -30, 30)))


class Sklearn:
    def __init__(self, kind, seed):
        try:
            from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
        except ImportError:
            raise UsageError(f"model {kind!r} needs scikit-learn: pip install scikit-learn") from None
        self.model = (RandomForestClassifier(n_estimators=100, max_depth=4, min_samples_leaf=30, random_state=seed, n_jobs=1) if kind == "forest"
                      else HistGradientBoostingClassifier(max_depth=3, max_iter=80, learning_rate=0.05, min_samples_leaf=30, random_state=seed))

    def fit(self, x, y):
        self.model.fit(x, y)

    def predict(self, x):
        return self.model.predict_proba(x)[:, list(self.model.classes_).index(1)]


def make(name, seed=0):
    if name not in MODELS:
        raise UsageError(f"unknown model {name!r}: choose among {', '.join(MODELS)}")
    return Ridge() if name == "ridge" else Logistic() if name == "logistic" else Sklearn(name, seed)


def walk_forward(prices, name, horizon=5, train=730, test=90, seed=0, strict=True):
    """Probability of a rise for every bar from the first test period on, and the training rows used each time.

    `strict=False` is for a strategy that computes this inside `prepare`, where the validation checks hand it shorter histories: with too
    little data it returns no probability (NaN) instead of raising, and a last test period cut short is still predicted."""
    if horizon < 1 or train < 100 or test < 5:
        raise UsageError("need horizon >= 1, train >= 100 and test >= 5")
    x, y = features(prices), labels(prices, horizon)
    usable = x.notna().all(axis=1).to_numpy()
    if not usable.any():
        if not strict:
            return pd.Series(np.nan, index=prices.index), None, []
        raise UsageError("no bar has all its features: check the data for constant prices")
    first = int(np.argmax(usable)) + train
    if not strict and first >= len(prices):  # a shorter history than the full one: the same models for the bars it has, none before the first test period
        return pd.Series(np.nan, index=prices.index), None, []
    if strict and first + test > len(prices):
        raise UsageError(f"not enough data: need more than {first + test} bars, got {len(prices)}")
    probability = pd.Series(np.nan, index=prices.index)
    folds = []
    for start in range(first, len(prices), test):
        rows = np.arange(max(start - train, 0), start - horizon)  # purged: their labels end before `start`
        rows = rows[usable[rows] & y.iloc[rows].notna().to_numpy()]
        target = y.iloc[rows].to_numpy()
        block = np.arange(start, min(start + test, len(prices)))
        block = block[usable[block]]
        if not len(block):
            continue
        if len(rows) < 50 or len(np.unique(target)) < 2:
            probability.iloc[block] = 0.5
        else:
            train_x = x.iloc[rows].to_numpy()
            mean, std = train_x.mean(axis=0), train_x.std(axis=0)
            std[std == 0] = 1
            model = make(name, seed)
            model.fit((train_x - mean) / std, target)  # scaling learnt on the training rows only
            probability.iloc[block] = model.predict((x.iloc[block].to_numpy() - mean) / std)
        folds.append({"test_start": int(start), "last_label_end": int(rows[-1] + horizon) if len(rows) else None, "rows": int(len(rows))})
    return probability, prices.index[first], folds


def evaluate(prices, name, config, horizon=5, train=730, test=90, threshold=0.55, allow_short=False):
    if not 0.5 <= threshold < 1:
        raise UsageError("threshold must be between 0.5 and 1")
    probability, start, _ = walk_forward(prices, name, horizon, train, test, config["seed"])
    p = probability.fillna(0.5)
    positions = (p > threshold).astype(float) - (float(allow_short) * (p < 1 - threshold))
    result = engine.run(prices, Replay(positions), trade_from=start, **costs(config))
    periods = periods_of(prices, config)
    metrics = engine.metrics(result.equity, periods)
    truth = labels(prices, horizon).loc[start:]
    known = truth.notna()
    accuracy = float(((probability.loc[start:][known] > 0.5) == (truth[known] == 1)).mean())
    base = float(max(truth[known].mean(), 1 - truth[known].mean()))
    held = result.targets.to_numpy()
    p_value, median = None, None
    if np.ptp(held) > 0:  # same positions, shifted in time
        rng = np.random.default_rng(config["seed"])
        tail, runs = prices.loc[start:], config["validate"]["random_runs"]
        margin = max(len(held) // 20, 1)
        same = engine.metrics(engine.run(tail, Replay(held), **costs(config)).equity, periods)["sharpe"]
        others = np.array([engine.metrics(engine.run(tail, Replay(np.roll(held, s)), **costs(config)).equity, periods)["sharpe"]
                           for s in rng.integers(margin, len(held) - margin, runs)])
        p_value, median = float((1 + (others >= same).sum()) / (1 + runs)), float(np.median(others))
    return {"model": name, "from": str(start.date()), "trades": result.trades, "exposure": float(np.abs(held).mean()), "accuracy": accuracy,
            "accuracy_of_always_guessing_the_majority": base, "p_value": p_value, "random_median_sharpe": median, **metrics}, result.equity
