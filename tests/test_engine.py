import numpy as np
import pandas as pd
import pytest

from backproof import data, engine
from backproof.validate import Replay

from conftest import make_prices


def test_long_matches_a_hand_calculation():
    p = make_prices([105, 115, 130], opens=[100, 110, 120])
    res = engine.run(p, Replay([1, 1, 1]), cash=1000, fee=0.001, slippage=0.002)
    fill = 110 * 1.002  # decided on day 1, filled at the open of day 2
    units = 1000 / (fill * 1.001)
    assert res.equity.tolist() == pytest.approx([1000, units * 115, units * 130])
    assert res.trades == 1 and res.fees == pytest.approx(units * fill * 0.001)


def test_short_gains_when_price_falls_and_never_goes_below_zero():
    falling = make_prices([100, 100, 80], opens=[100, 100, 100])
    res = engine.run(falling, Replay([-1, -1, -1]), cash=1000, fee=0, slippage=0)
    assert res.equity.iloc[-1] == pytest.approx(1200)
    squeeze = make_prices([100, 100, 500, 600], opens=[100, 100, 100, 500])
    ruined = engine.run(squeeze, Replay([-1, -1, -1, -1]), cash=1000, fee=0, slippage=0)
    assert ruined.equity.min() == 0 and ruined.equity.iloc[-1] == 0


def test_a_decision_cannot_use_the_price_it_trades_at():
    rng = np.random.default_rng(1)
    p = make_prices(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 4000))))
    signal = (p.close > p.open).astype(float)  # known only once the bar is over
    honest = engine.metrics(engine.run(p, Replay(signal), fee=0, slippage=0).equity)["sharpe"]
    assert abs(honest) < 0.9


def test_trade_from_places_no_earlier_order():
    p = make_prices(np.linspace(100, 200, 50))
    res = engine.run(p, Replay([1] * 50), trade_from=p.index[30])
    assert res.equity.index[0] == p.index[30] and res.equity.iloc[0] == 10_000


def test_fees_only_reduce_and_drawdown_by_hand(ws):
    p = data.load(ws, "DEMO_A")
    flips = [float(i // 20 % 2) for i in range(len(p))]
    assert engine.run(p, Replay(flips), fee=0.002).equity.iloc[-1] < engine.run(p, Replay(flips), fee=0).equity.iloc[-1]
    assert engine.max_drawdown([100, 120, 90, 130, 65, 80]) == pytest.approx(-0.5)


@pytest.mark.parametrize("bad", ["../x", ".hidden", "a/b", "", "x" * 70])
def test_symbols_cannot_leave_the_data_folder(ws, bad):
    with pytest.raises(Exception, match="invalid symbol"):
        data.load(ws, bad)


def test_bad_price_files_are_explained(ws):
    (ws.data / "BAD.csv").write_text("date,open,high,low,close,volume\n2020-01-02,1,1,1,1,1\n2020-01-01,1,1,1,1,1\n")
    (ws.data / "ZERO.csv").write_text("date,open,high,low,close,volume\n2020-01-01,1,1,1,0,1\n2020-01-02,1,1,1,1,1\n")
    with pytest.raises(Exception, match="increasing"):
        data.load(ws, "BAD")
    with pytest.raises(Exception, match="positive"):
        data.load(ws, "ZERO")
    (ws.data / "BAD.csv").unlink()
    (ws.data / "ZERO.csv").unlink()
