"""Paper trading must tell the same story as the backtest, and never rewrite a trade it has already told."""
import numpy as np
import pandas as pd
import pytest

from backproof import paper, trades
from backproof.strategy import Strategy
from backproof.workspace import UsageError

from test_hyperopt import RULES, Toy, frames as make_frames


def rules(**kw):
    return RULES._replace(**kw)


def maker(cls=Toy, **attrs):
    klass = type("Variant", (cls,), attrs) if attrs else cls
    return lambda pair: klass()


def test_the_paper_story_is_the_backtest_story():
    frames = make_frames()
    story = paper.cycle(frames, maker(stoploss=-0.05, minimal_roi={"0": 0.1}), rules(), None)
    direct = trades.run(frames, maker(stoploss=-0.05, minimal_roi={"0": 0.1}), rules(), None)
    assert [t.profit for t in direct.trades] == [t["profit"] for t in story["closed"]] and len(story["closed"]) > 5
    assert story["equity"] == pytest.approx(direct.equity.iloc[-1]) and story["as_of"] == str(frames["A/B"].index[-1])


@pytest.mark.parametrize("cuts", [(150, 220, 300, 400), (101, 102, 103, 250, 399)])
def test_a_trade_that_has_been_told_is_never_rewritten_as_candles_arrive(cuts):
    full = make_frames(n=400)
    previous = []
    for cut in cuts:
        story = paper.cycle({p: f.iloc[:cut] for p, f in full.items()}, maker(stoploss=-0.05, trailing_stop=True), rules(), None)
        closed = story["closed"]
        assert closed[:len(previous)] == previous  # earlier trades come first and are unchanged
        previous = closed
    assert len(previous) > 5


def test_only_new_trades_are_reported_and_a_repeated_cycle_reports_nothing():
    frames = make_frames()
    first = paper.cycle(frames, maker(), rules(), None)
    again = paper.cycle(frames, maker(), rules(), None, [paper.key(t) for t in first["closed"]])
    assert first["new_closed"] == first["closed"] and again["new_closed"] == [] and again["closed"] == first["closed"]
    shorter = paper.cycle({p: f.iloc[:300] for p, f in frames.items()}, maker(), rules(), None)
    later = paper.cycle(frames, maker(), rules(), None, [paper.key(t) for t in shorter["closed"]])
    assert later["new_closed"] == later["closed"][len(shorter["closed"]):]


def test_a_missing_bar_or_a_late_pair_changes_nothing_that_was_decided():
    frames = make_frames()
    holey = {p: f.drop(f.index[[100, 101, 220]]) if p == "A/B" else f.iloc[40:] for p, f in frames.items()}
    story = paper.cycle(holey, maker(), rules(), None)
    assert story["closed"] and all(pd.Timestamp(t["entered"]) in holey[t["pair"]].index for t in story["closed"])  # trades happen on bars that exist


def test_since_keeps_earlier_bars_for_the_strategy_but_trades_start_there():
    frames = make_frames()
    story = paper.cycle(frames, maker(), rules(), frames["A/B"].index[200])
    assert story["closed"] and min(pd.Timestamp(t["entered"]) for t in story["closed"]) > frames["A/B"].index[200]


def test_an_unlimited_stake_is_refused_and_the_file_is_written_whole(tmp_path):
    with pytest.raises(UsageError, match="stake amount"):
        paper.cycle(make_frames(), maker(), rules(stake="unlimited"), None)
    story = paper.cycle(make_frames(), maker(), rules(), None)
    paper.save(tmp_path / "p.json", story)
    assert paper.read(tmp_path / "p.json")["as_of"] == story["as_of"] and not list(tmp_path.glob(".part-*"))
    (tmp_path / "bad.json").write_text("{not json")
    assert paper.read(tmp_path / "bad.json") is None and paper.read(tmp_path / "nothing.json") is None


def test_the_story_counts_the_bars_the_strategy_had_before_the_start():
    frames = make_frames()
    story = paper.cycle(frames, maker(), rules(), frames["A/B"].index[250])
    assert story["bars_before_since"] == {"A/B": 250, "C/D": 250}
    assert paper.cycle(frames, maker(), rules(), None)["bars_before_since"] == {"A/B": 400, "C/D": 400}
