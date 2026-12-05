"""The strategies of docs/essais-notes-trading.md: they must not look ahead, and each addition must do what it says."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

from backproof import data, engine, validate

PATH = Path(__file__).resolve().parent.parent / "docs" / "essais" / "strategies.py"


@pytest.fixture(scope="module")
def mine():
    spec = importlib.util.spec_from_file_location("essais_strategies", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def prices(ws):
    return data.load(ws, "DEMO_A")


def test_none_of_them_reads_the_future(mine, ws, quick, prices):
    config = {**quick, "validate": {**quick["validate"], "cut_points": 4}}
    for cls in (mine.Donchian, mine.VolTargetDonchian, mine.ConstantDonchian, mine.MLFilteredDonchian):
        found = validate.causality(cls, cls.params, prices, config, np.random.default_rng(0))
        assert found["status"] == "pass", (cls.__name__, found)


def test_the_overlay_only_reduces_risk_and_changes_size_rarely(mine, ws, prices):
    base = engine.run(prices, mine.Donchian(), **validate.costs(ws.config))
    overlay = engine.run(prices, mine.VolTargetDonchian(), **validate.costs(ws.config))
    assert (overlay.targets <= 1).all() and (overlay.targets >= 0).all()
    assert (overlay.targets[base.targets == 0] == 0).all()  # never in a position the rule is out of
    assert (overlay.targets <= base.targets + 1e-12).all()
    moves = (overlay.targets.diff().abs() > 1e-12).sum()
    assert moves < 2.5 * (base.targets.diff().abs() > 0).sum() + 50  # the band keeps daily wobbles out


def test_the_control_is_the_same_signals_at_a_fixed_size(mine, ws, prices):
    base = engine.run(prices, mine.Donchian(), **validate.costs(ws.config)).targets
    control = engine.run(prices, mine.ConstantDonchian(exposure=0.2), **validate.costs(ws.config)).targets
    assert np.allclose(control, 0.2 * base)


def test_threshold_zero_keeps_every_signal_after_the_model_has_started(mine, ws, prices):
    from backproof import ml
    _, first, _ = ml.walk_forward(prices, "logistic", 5, 730, 90, 0)
    base = engine.run(prices, mine.Donchian(), trade_from=first, **validate.costs(ws.config))
    kept = engine.run(prices, mine.MLFilteredDonchian(threshold=0.0), trade_from=first, **validate.costs(ws.config))
    strict = engine.run(prices, mine.MLFilteredDonchian(threshold=0.99), trade_from=first, **validate.costs(ws.config))
    # a position already open when the model starts is not entered: threshold 0 can only have fewer trades than the bare rule
    assert 0 < len(kept.rounds) <= len(base.rounds) + 1 and len(strict.rounds) == 0  # nothing reaches a probability of 0.99
