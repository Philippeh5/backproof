"""What an independent recomputation of the figures found."""
import json

import numpy as np
import pandas as pd
import pytest

from backproof import data, validate
from backproof.quant import overfit, regimes
from backproof.strategy import Strategy

from conftest import make_prices
from test_cli import home, run  # noqa: F401  (the command line fixture)


class Mondays(Strategy):
    """Holds from Monday's open to Tuesday's open: its positions repeat exactly every 7 bars."""

    def on_bar(self, bar):
        return 1.0 if bar.date.weekday() == 6 else 0.0


class Fridays(Strategy):
    def on_bar(self, bar):
        return 1.0 if bar.date.weekday() == 3 else 0.0


def weekly(n, edge, seed=1):
    index = pd.date_range("2018-01-01", periods=n, name="date")
    noise = np.random.default_rng(seed).normal(0, 0.01, n)
    close = 100 * np.exp(np.cumsum(np.where(index.day_of_week == 0, edge, -edge / 6) + noise))
    return make_prices(close)


def timing(cls, prices, quick):
    return validate.random_control(cls, {}, prices, quick, np.random.default_rng(0))


def test_a_repeating_rule_that_no_shift_can_beat_is_not_called_luck(quick):
    found = timing(Mondays, weekly(1491, 0.02), quick)  # 1491 = 213 weeks
    assert found["status"] == "warn" and "exact copies" in found["summary"] and found["p_value"] > 0.05
    assert timing(Mondays, weekly(1492, 0.02), quick)["status"] == "pass"


def test_a_repeating_rule_beaten_by_other_timings_still_fails(quick):
    assert timing(Fridays, weekly(1491, 0.02), quick)["status"] == "fail"


def test_repeating_positions_never_pass_by_leaving_their_copies_out(quick):
    for seed in range(12):
        assert timing(Mondays, weekly(1491, 0.0, seed), quick)["status"] != "pass"


def test_the_next_value_at_risk_uses_the_last_return(home):
    ws_data = home / "data"
    prices = pd.read_csv(ws_data / "DEMO_A.csv")
    prices.loc[len(prices) - 1, ["close", "low"]] = prices.open.iloc[-1] * 0.6
    prices.to_csv(ws_data / "CRASH.csv", index=False)
    try:
        calm, crash = (json.loads(run(home, "var", "--symbol", s, "--json")[1])["results"] for s in ("DEMO_A", "CRASH"))
    finally:
        (ws_data / "CRASH.csv").unlink()
    assert all(b["next_day"] != a["next_day"] for a, b in zip(calm, crash))
    ewma = [r for r in crash if r["method"].startswith("EWMA")]
    assert all(r["next_day"] < -0.1 for r in ewma), ewma
    returns = prices.close.pct_change().dropna()
    expected = -1.6448536269514722 * np.sqrt((returns**2).ewm(alpha=0.06, adjust=False).mean().iloc[-1])
    assert ewma[0]["next_day"] == pytest.approx(expected)
    assert "Next bar" in run(home, "var")[1]


@pytest.mark.parametrize("kind", ["one outlier", "unchanged closes"])
def test_collapsed_regimes_are_said_to_be_meaningless(home, kind):
    rng = np.random.default_rng(38)
    returns = rng.normal(0, 0.01, 1500)
    if kind == "one outlier":
        returns[700] = -0.7
    else:
        returns[rng.random(1500) < 0.3] = 0.0
    path = home / "data" / "ODD.csv"
    make_prices(100 * np.exp(np.cumsum(returns))).to_csv(path)
    try:
        code, out = run(home, "regimes", "--symbol", "ODD", "--json")
        found = json.loads(out)
        text = run(home, "regimes", "--symbol", "ODD")[1]
    finally:
        path.unlink()
    assert code == 0 and found["collapsed"] and found["turbulent_probability_now"] is None, found
    assert all(s["volatility_per_year"] > 1e-6 for s in found["states"])
    assert "do not describe" in text


def test_ordinary_regimes_are_not_flagged(home):
    found = json.loads(run(home, "regimes", "--json")[1])
    assert found["collapsed"] is False and 0 <= found["turbulent_probability_now"] <= 1


def test_a_variant_that_never_trades_does_not_lose():
    flat = np.zeros(600)
    falling = np.random.default_rng(0).normal(-0.003, 0.01, 600)
    assert overfit.pbo(np.column_stack([flat, falling]), 8)["share_unseen_loss"] == 0
