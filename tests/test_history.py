"""What the length of the history allows to say (A1), the return against the worst fall (A3), alpha and beta (A4), and the count of looks (A2)."""
import numpy as np
import pandas as pd
import pytest
from scipy.stats import kurtosis, norm, skew

from backproof import trials, validate
from backproof.quant import stats
from backproof.workspace import Workspace, create


def daily(n=1500, mean=0.0006, sd=0.01, seed=1):
    return np.random.default_rng(seed).normal(mean, sd, n)


def test_the_sharpe_interval_follows_the_formula_and_narrows_with_more_data():
    r = daily()
    found = stats.sharpe_interval(r, 365)
    sr = r.mean() / r.std(ddof=1)
    error = np.sqrt((1 - skew(r) * sr + (kurtosis(r, fisher=False) - 1) / 4 * sr**2) / (len(r) - 1))
    z = norm.ppf(0.975)
    assert found["sharpe"] == pytest.approx(sr * np.sqrt(365)) and found["years"] == pytest.approx(1500 / 365)
    assert found["low"] == pytest.approx((sr - z * error) * np.sqrt(365)) and found["high"] == pytest.approx((sr + z * error) * np.sqrt(365))
    wider, narrower = stats.sharpe_interval(r, 365), stats.sharpe_interval(np.tile(r, 4), 365)
    assert (narrower["high"] - narrower["low"]) == pytest.approx((wider["high"] - wider["low"]) / 2, rel=0.02)  # four times the data, half the width
    assert stats.sharpe_interval(r[:10], 365) is None and stats.sharpe_interval(np.zeros(100), 365) is None


def test_the_years_needed_to_tell_a_sharpe_ratio_from_zero():
    r = daily()
    sr = r.mean() / r.std(ddof=1)
    needed = stats.min_track_record(r, 365)
    spread = 1 - skew(r) * sr + (kurtosis(r, fisher=False) - 1) / 4 * sr**2
    assert needed == pytest.approx((1 + spread * (norm.ppf(0.95) / sr) ** 2) / 365)
    assert stats.min_track_record(r - 0.5 * r.mean(), 365) > needed  # a smaller Sharpe ratio needs more years
    assert stats.min_track_record(-r, 365) is None  # never, when it is not above 0
    # at that length, the lower end of a one-sided 95% (a two-sided 90%) interval sits at zero: the two functions agree
    cut = np.tile(r, int(np.ceil(needed * 365 / len(r))))[: round(needed * 365)]
    assert abs(stats.sharpe_interval(cut, 365, level=0.90)["low"]) < 0.25 * abs(stats.sharpe_interval(cut, 365)["sharpe"])


def test_alpha_and_beta_recover_what_was_built_in():
    rng = np.random.default_rng(2)
    market = rng.normal(0.0005, 0.02, 2000)
    exposed = 0.5 * market + rng.normal(0, 0.003, 2000)  # half the market and nothing else
    skilled = 0.5 * market + 0.0008 + rng.normal(0, 0.003, 2000)  # the same plus 0.08% a day
    plain, better = stats.alpha_beta(exposed, market, 365), stats.alpha_beta(skilled, market, 365)
    assert plain["beta"] == pytest.approx(0.5, abs=0.02) and better["beta"] == pytest.approx(0.5, abs=0.02)
    assert abs(plain["t_alpha"]) < 3 and better["alpha_year"] == pytest.approx(0.0008 * 365, abs=0.15) and better["t_alpha"] > 5
    exact = stats.alpha_beta(0.3 * market + 0.001, market, 365)  # no noise at all: the line is exact
    assert exact["beta"] == pytest.approx(0.3) and exact["alpha_year"] == pytest.approx(0.365) and exact["explained"] == pytest.approx(1.0)
    assert stats.alpha_beta(market, np.zeros(2000), 365) is None


def test_the_figures_are_written_in_words():
    equity = pd.Series(10_000 * np.cumprod(1 + daily()), index=pd.date_range("2019-01-01", periods=1500))
    market = pd.Series(10_000 * np.cumprod(1 + daily(seed=5)), index=equity.index)
    text = validate.figures_text(validate.track_figures(equity, 365, market, np.ones(1500)))
    assert "interval" in text and "years" in text and "beta" in text and "in a position 100% of the time" in text and "indicative" in text
    losing = pd.Series(10_000 * np.cumprod(1 - np.abs(daily(mean=0.001, seed=7))), index=equity.index)
    assert "no length of history would show it" in validate.figures_text(validate.track_figures(losing, 365))


def test_the_exposure_sentence_needs_an_asset_that_explains_something_and_few_trades_are_warned():
    base = {"sharpe": {"sharpe": 0.3, "low": -0.4, "high": 1.0, "level": 0.95}, "years": 6.8, "years_needed": 20.0}
    flat = {**base, "alpha_beta": {"beta": 0.02, "alpha_year": 0.01, "t_alpha": 0.5, "explained": 0.001}, "time_in_position": 0.01}
    exposed = {**base, "alpha_beta": {"beta": 0.6, "alpha_year": 0.01, "t_alpha": 0.5, "explained": 0.7}, "time_in_position": 0.9}
    assert "Alpha cannot be told from 0." in validate.figures_text(flat) and "exposure" not in validate.figures_text(flat)
    assert "largely what the exposure to the asset explains" in validate.figures_text(exposed)
    assert "Warning: only 12 closed trades" in validate.figures_text({**base, "trades": 12}) and "Warning" not in validate.figures_text({**base, "trades": 40})
    assert validate.years(1.0) == "1.0 year" and validate.years(1.04) == "1.0 year" and validate.years(6.8) == "6.8 years" and validate.years(0.5) == "0.5 years"


def test_the_return_against_the_worst_fall_gate():
    assert validate.gate_return_drawdown(0.60, -0.30, 2.0)[0] is True  # exactly twice
    assert validate.gate_return_drawdown(0.59, -0.30, 2.0)[0] is False
    assert validate.gate_return_drawdown(-0.05, -0.01, 2.0)[0] is False  # a loss never passes
    assert validate.gate_return_drawdown(0.60, -0.30, 3.0)[0] is False and "worst drawdown of -30%" in validate.gate_return_drawdown(0.6, -0.3, 2.0)[1]


def test_the_track_record_gate_needs_enough_years(ws):
    config = ws.config
    long = pd.Series(10_000 * np.cumprod(1 + daily(3000, 0.0012, 0.01, 4)), index=pd.date_range("2015-01-01", periods=3000))
    short = long.iloc[:200]
    later = {"status": "pass", "sharpe": 1.0, "summary": "x"}
    assert {g["gate"]: g for g in validate.judge_gates(config, 80, 0.5, 0.1, later, equity=long, periods=365)}["track_record"]["status"] == "pass"
    gate = {g["gate"]: g for g in validate.judge_gates(config, 80, 0.5, 0.1, later, equity=short, periods=365)}["track_record"]
    assert gate["status"] == "fail" and "needed" in gate["found"]
    few = {g["gate"]: g for g in validate.judge_gates(config, 12, 0.5, 0.1, later, equity=long, periods=365)}["track_record"]  # a long history but 12 trades
    assert few["status"] == "fail" and "too few" in few["found"]
    config_floor = {**config, "validate": {**config["validate"], "min_track_record_years": 20.0}}
    assert {g["gate"]: g for g in validate.judge_gates(config_floor, 80, 0.5, 0.1, later, equity=long, periods=365)}["track_record"]["status"] == "fail"


def test_a_quick_run_is_not_a_different_look(ws):
    from backproof import commands
    quick = type("W", (), {"config": {**ws.config, "validate": {**ws.config["validate"], "random_runs": 60, "perturbations": 30}}})
    full = type("W", (), {"config": ws.config})
    assert commands.looking_settings(quick, {"a": 1}) == commands.looking_settings(full, {"a": 1})
    stricter = type("W", (), {"config": {**ws.config, "validate": {**ws.config["validate"], "max_p_value": 0.01}}})
    assert commands.looking_settings(stricter, {"a": 1}) != commands.looking_settings(full, {"a": 1})  # a threshold changed after seeing the result is one


def test_the_report_line_names_the_real_file_and_survives_another_drive(tmp_path, monkeypatch):
    import os
    from backproof import commands
    create(tmp_path)
    ws = Workspace(tmp_path)
    key = "validate_" + "X" * 100  # longer than 80 characters
    out = {"failed": [], "summary": "s"}
    _, text, _ = commands.finish_validation(ws, key, dict(out), "body", None, quiet=True)
    assert f"show-report {ws.result_path(key, 'md').stem}`" in text and "X" * 100 in text
    monkeypatch.setattr(os.path, "relpath", lambda *a, **k: (_ for _ in ()).throw(ValueError("path is on mount 'C:', start on mount 'D:'")))
    _, text, _ = commands.finish_validation(ws, key, dict(out), "body", None, quiet=True)
    assert "Report written to " + str(ws.result_path(key, "md")) in text


def test_looks_are_counted_per_data_and_replays_do_not_count(tmp_path):
    create(tmp_path)
    ws = Workspace(tmp_path)
    from backproof import data
    one, other = data.load(ws, "DEMO_A"), data.load(ws, "DEMO_B")
    a, b = trials.fingerprint(one), trials.fingerprint(other)
    assert a != b and a == trials.fingerprint(data.load(ws, "DEMO_A")) and trials.fingerprint({"x": one}) != a
    first = trials.look(ws, "S", a, {"fast": 5})
    assert first["distinct"] == 1 and first["runs"] == 1
    again = trials.look(ws, "S", a, {"fast": 5})  # the same command again
    assert again["distinct"] == 1 and again["runs"] == 2
    changed = trials.look(ws, "S", a, {"fast": 6})
    assert changed["distinct"] == 2 and changed["runs"] == 3
    assert trials.look(ws, "S", b, {"fast": 5})["distinct"] == 1  # other data: a fresh count
    assert trials.journal(ws, "S")["looks"][a]["distinct"] == 2 and trials.recorded(ws, "S") is None  # looks are not trials
    trials.record(ws, "S", {trials.key_of({"fast": 5}): 0.4}, "optimize")
    assert trials.recorded(ws, "S")["count"] == 1 and trials.journal(ws, "S")["looks"][a]["runs"] == 3
