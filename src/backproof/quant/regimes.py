"""Two-state Gaussian hidden Markov model (Baum-Welch), written out."""
import numpy as np
from scipy.stats import norm


def _density(x, mean, std):
    return np.maximum(norm.pdf(x[:, None], mean, std), 1e-300)


def forward(x, start, trans, mean, std):
    """Filtered probabilities P(state at t | returns up to t): uses no future information."""
    dens = _density(x, mean, std)
    alpha, scale = np.empty_like(dens), np.empty(len(x))
    state = start * dens[0]
    for t in range(len(x)):
        if t:
            state = (alpha[t - 1] @ trans) * dens[t]
        scale[t] = state.sum()
        alpha[t] = state / scale[t]
    return alpha, scale, dens


FLOOR = 1e-3  # a state's volatility is at least this share of the whole sample's: identical returns must not give zero


def fit_hmm(x, iterations=200, tol=1e-8):
    """Baum-Welch (EM). State 0 is the calm one (lowest volatility)."""
    start, trans = np.array([0.5, 0.5]), np.array([[0.95, 0.05], [0.05, 0.95]])
    mean, std = np.array([x.mean(), x.mean()]), np.array([0.5, 1.5]) * x.std()
    previous = -np.inf
    for _ in range(iterations):
        alpha, scale, dens = forward(x, start, trans, mean, std)
        beta = np.ones_like(alpha)
        for t in range(len(x) - 2, -1, -1):
            beta[t] = trans @ (dens[t + 1] * beta[t + 1]) / scale[t + 1]
        gamma = alpha * beta
        gamma /= gamma.sum(axis=1, keepdims=True)
        xi = trans * (alpha[:-1].T @ (dens[1:] * beta[1:] / scale[1:, None]))
        start, trans = gamma[0], xi / xi.sum(axis=1, keepdims=True)
        weight = gamma.sum(axis=0)
        mean = gamma.T @ x / weight
        std = np.maximum(np.sqrt((gamma * (x[:, None] - mean) ** 2).sum(axis=0) / weight), FLOOR * x.std())
        loglik = np.log(scale).sum()
        if loglik - previous < tol:
            break
        previous = loglik
    order = np.argsort(std)
    return start[order], trans[np.ix_(order, order)], mean[order], std[order]


def mean_stay(trans):
    """Expected number of consecutive days in each state: 1 / (1 - probability of staying)."""
    return 1 / np.maximum(1 - np.diag(trans), 1e-12)


def collapsed(x, start, trans, mean, std):
    """True when a state describes almost no bar of `x` or only identical returns: it is then not a market regime."""
    share = forward(x, start, trans, mean, std)[0].mean(axis=0)
    return bool((share < 0.01).any() or (std <= 2 * FLOOR * x.std()).any())
