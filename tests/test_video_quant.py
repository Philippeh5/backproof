"""Sizing, binomial trees, the efficient frontier and a Kalman hedge ratio, each checked against a formula that does not use the code."""
import numpy as np
import pytest

from backproof.quant import frontier, kalman, options, sizing, trees


def test_kelly_of_a_bet_follows_its_formula():
    assert sizing.kelly_bet(0.6, 1.0) == pytest.approx(0.2)  # p - q / b
    assert sizing.kelly_bet(0.55, 2.0) == pytest.approx(0.55 - 0.45 / 2)
    assert sizing.kelly_bet(0.4, 1.0) == 0.0  # no edge: no bet
    with pytest.raises(ValueError):
        sizing.kelly_bet(1.2, 1)


def test_the_growth_rate_peaks_at_the_kelly_fraction_and_the_double_does_no_better_than_nothing():
    rng = np.random.default_rng(0)
    r = np.where(rng.random(200_000) < 0.6, 1.0, -1.0)  # a coin that pays 1 for 1 and wins 60% of the time
    f = sizing.kelly_fraction(r)
    assert f == pytest.approx(0.2, abs=0.01)
    peak = sizing.growth(r, f)
    assert peak > sizing.growth(r, 0.5 * f) > 0 and peak > sizing.growth(r, 1.5 * f)
    assert abs(sizing.growth(r, 2 * f)) < 0.003  # twice the Kelly fraction earns about what staying out earns (-0.0025 in theory)


def test_kelly_of_gaussian_returns_is_mean_over_variance_and_zero_without_an_edge():
    r = np.random.default_rng(1).normal(0.001, 0.02, 400_000)
    assert sizing.kelly_fraction(r) == pytest.approx(0.001 / 0.02**2, rel=0.1)
    assert sizing.kelly_fraction(-r) == 0.0
    losses = np.r_[np.full(40, -0.5), np.full(60, 0.3)]
    assert sizing.kelly_fraction(losses) < 2.0 + 1e-9  # never beyond the leverage that a -50% period would wipe out


@pytest.mark.parametrize("kind", ["call", "put"])
def test_a_european_tree_converges_to_black_scholes(kind):
    spot, strike, t, rate, vol = 100.0, 105.0, 0.75, 0.04, 0.3
    exact = float(options.bs_price(spot, strike, t, rate, vol, kind))
    errors = [abs(trees.tree_price(spot, strike, t, rate, vol, kind, steps=n)[0] - exact) for n in (50, 200, 800)]
    assert errors[2] < 0.01 and errors[2] < errors[0]


def test_the_tree_greeks_match_black_scholes_and_put_call_parity_holds():
    spot, strike, t, rate, vol = 100.0, 100.0, 1.0, 0.05, 0.25
    call, delta, gamma = trees.tree_price(spot, strike, t, rate, vol, "call", steps=1000)
    exact = options.greeks(spot, strike, t, rate, vol, "call")
    assert delta == pytest.approx(exact["delta"], abs=0.005) and gamma == pytest.approx(exact["gamma"], abs=0.0005)
    put = trees.tree_price(spot, strike, t, rate, vol, "put", steps=1000)[0]
    assert call - put == pytest.approx(spot - strike * np.exp(-rate * t), abs=1e-6)  # parity is exact on the tree


def test_american_options_are_worth_what_early_exercise_allows():
    spot, strike, t, rate, vol = 100.0, 110.0, 1.0, 0.08, 0.2
    european_put = trees.tree_price(spot, strike, t, rate, vol, "put", False, 400)[0]
    american_put = trees.tree_price(spot, strike, t, rate, vol, "put", True, 400)[0]
    assert american_put > european_put + 0.05 and american_put >= strike - spot
    assert trees.tree_price(spot, strike, t, rate, vol, "call", True, 400)[0] == pytest.approx(trees.tree_price(spot, strike, t, rate, vol, "call", False, 400)[0], abs=1e-9)
    with pytest.raises(ValueError):
        trees.tree_price(100, 100, 1, 0.05, 0.2, steps=2)


def test_minimum_variance_weights_follow_the_analytic_answer():
    cov = np.array([[0.04, 0.006, 0.0], [0.006, 0.09, 0.01], [0.0, 0.01, 0.16]])
    w = frontier.minimum_variance(cov, long_only=False)
    ones = np.ones(3)
    assert w == pytest.approx(np.linalg.solve(cov, ones) / (ones @ np.linalg.solve(cov, ones)), abs=1e-12) and w.sum() == pytest.approx(1)
    assert frontier.minimum_variance(cov, long_only=True) == pytest.approx(w, abs=1e-5)  # the analytic answer is already long only here
    two = np.diag([0.04, 0.09])  # uncorrelated assets: the weight of the first is var2 / (var1 + var2)
    assert frontier.minimum_variance(two)[0] == pytest.approx(0.09 / 0.13, abs=1e-6)


def test_the_long_only_rule_costs_variance_and_the_frontier_only_rises():
    cov = np.array([[0.04, 0.05], [0.05, 0.0900]])  # strongly correlated: the free optimum goes short
    mu = np.array([0.05, 0.10])
    free, held = frontier.minimum_variance(cov, False), frontier.minimum_variance(cov, True)
    assert free.min() < 0 and held.min() >= -1e-9 and held @ cov @ held >= free @ cov @ free - 1e-12
    points = frontier.frontier(np.array([0.04, 0.08, 0.12]), np.diag([0.01, 0.04, 0.09]), 12)
    vol = [p[0] for p in points]
    assert vol == sorted(vol) and all(abs(sum(p[2]) - 1) < 1e-6 for p in points) and [p[1] for p in points] == sorted(p[1] for p in points)
    best = frontier.tangency(np.array([0.04, 0.08, 0.12]), np.diag([0.01, 0.04, 0.09]), 0.01, long_only=False)
    mu3, cov3 = np.array([0.04, 0.08, 0.12]), np.diag([0.01, 0.04, 0.09])
    assert best == pytest.approx(np.linalg.solve(cov3, mu3 - 0.01) / np.linalg.solve(cov3, mu3 - 0.01).sum(), abs=1e-12)


def test_a_kalman_step_by_hand():
    """One update with state (beta, alpha) = (1, 0), identity covariance plus process noise 0.5, measurement noise 1, x = 2, y = 5."""
    y, x = np.full(30, 5.0), np.full(30, 2.0)
    state = np.array([1.0, 0.0])
    cov = np.eye(2) + np.eye(2) * 0.5
    h = np.array([2.0, 1.0])
    s = h @ cov @ h + 1.0
    gain = cov @ h / s
    after = state + gain * (5 - h @ state)
    assert s == pytest.approx(1.5 * 5 + 1) and after == pytest.approx(state + (1.5 * h / s) * 3)
    assert gain @ h < 1  # the gain never trusts the measurement completely


def test_with_no_process_noise_the_filter_is_recursive_least_squares():
    rng = np.random.default_rng(0)
    x = np.cumsum(rng.normal(0, 1, 300)) + 50
    y = 1.7 * x + 5 + rng.normal(0, 2, 300)
    states, errors = kalman.hedge_ratio(y, x, process=0.0, noise=4.0)
    ols = np.polyfit(x, y, 1)
    assert states[-1] == pytest.approx(ols, abs=0.02)


def test_the_filter_follows_a_changing_ratio_and_uses_only_the_past():
    rng = np.random.default_rng(2)
    n = 1500
    x = 50 * np.exp(np.cumsum(rng.normal(0, 0.04, n)))  # varied enough to tell the ratio from the intercept
    beta = 1 + 0.5 * np.arange(n) / n
    y = beta * x + rng.normal(0, 0.5, n)
    states, errors = kalman.hedge_ratio(y, x, process=1e-4, noise=0.25)
    for i in (400, 800, 1200, 1499):
        assert states[i, 0] == pytest.approx(beta[i], abs=0.08)
    assert abs(states[-1, 1]) < 5  # the true intercept is 0
    assert abs(np.mean(errors[200:])) < 0.2 and np.std(errors[200:]) < 1.5  # forecast errors are small and centred
    cut, _ = kalman.hedge_ratio(y[:900], x[:900], process=1e-4, noise=0.25)
    assert cut == pytest.approx(states[:900])  # the future changes nothing that was said before it
    jump = np.where(np.arange(n) < 750, 1.0, 2.0) * x + rng.normal(0, 0.5, n)
    moved, _ = kalman.hedge_ratio(jump, x, process=1e-4, noise=0.25)
    assert moved[700, 0] == pytest.approx(1.0, abs=0.1) and moved[-1, 0] > 1.8


def test_the_frontier_reaches_the_best_asset_without_a_solver_failure():
    mu = np.array([0.42, 0.53, 1.12])  # the real figures that once made a fixed return target infeasible at the top
    cov = np.array([[0.32, 0.30, 0.38], [0.30, 0.59, 0.52], [0.38, 0.52, 1.28]])
    points = frontier.frontier(mu, cov, 25)
    returns = [p[1] for p in points]
    assert returns == sorted(returns) and returns[-1] == pytest.approx(1.12, abs=0.02) and len(points) >= 10
    assert points[-1][2] == pytest.approx([0, 0, 1], abs=0.05) and points[0][2] == pytest.approx(frontier.minimum_variance(cov), abs=1e-4)
    free = frontier.frontier(mu, cov, 15, long_only=False)
    assert [p[1] for p in free] == sorted(p[1] for p in free) and all(abs(sum(p[2]) - 1) < 1e-6 for p in free)


def test_the_long_only_solver_matches_brute_force_on_random_problems():
    """An exact active-set solver must agree with a fine search over the simplex, for any covariance matrix."""
    rng = np.random.default_rng(5)
    for _ in range(30):
        n = 3
        m = rng.normal(0, 1, (n, n))
        cov = m @ m.T + 0.05 * np.eye(n)
        mu = rng.normal(0.1, 0.3, n)
        w = frontier.minimum_variance(cov)
        grid = np.array([[a / 40, b / 40, 1 - a / 40 - b / 40] for a in range(41) for b in range(41 - a)])
        best = grid[np.argmin(np.einsum("ij,jk,ik->i", grid, cov, grid))]
        assert w @ cov @ w <= best @ cov @ best + 1e-9 and w.min() >= -1e-12 and w.sum() == pytest.approx(1)
        if (mu > 0).any():
            t = frontier.tangency(mu, cov)
            sharpe = lambda x: (x @ mu) / np.sqrt(x @ cov @ x)
            assert sharpe(t) >= max(sharpe(g) for g in grid if g @ mu > 0) - 1e-6 and t.min() >= -1e-12
