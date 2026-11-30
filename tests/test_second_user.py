"""What a second first-time user found: mostly bad input that gave a wrong figure without a word."""
import json

import numpy as np
import pandas as pd
import pytest

from backproof import data, engine, multi, optimize, strategy
from backproof.workspace import UsageError, Workspace, create

from conftest import make_prices
from test_cli import home, run  # noqa: F401  (the command line fixture)


def refused(home, *args):
    code, out = run(home, *args, "--json")
    assert code == 2, (code, out)
    return json.loads(out)["error"]


def hourly(n=24 * 200, seed=3):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    return make_prices(close).set_axis(pd.date_range("2018-01-01", periods=n, freq="1h", name="date"))


@pytest.fixture()
def odd(home):
    """Extra files in the user directory, removed afterwards."""
    made = []

    def write(folder, name, content):
        path = home / folder / name
        content(path) if callable(content) else path.write_text(content)
        made.append(path)
        return path

    yield write
    for path in made:
        path.unlink(missing_ok=True)


@pytest.mark.parametrize("command", [["pairs", "DEMO_A", "HOURLY"], ["cointegration", "DEMO_A", "HOURLY"],
                                     ["portfolio", "DEMO_A", "DEMO_B", "HOURLY"], ["backtest", "-s", "CrossMomentum", "--symbols", "DEMO_A", "HOURLY"],
                                     ["validate", "-s", "CrossMomentum", "--symbols", "DEMO_A", "HOURLY"]])
def test_markets_with_different_bar_lengths_are_never_joined(home, odd, command):
    odd("data", "HOURLY.csv", lambda p: hourly().to_csv(p))
    assert "bar length" in refused(home, *command)


def test_markets_whose_timestamps_rarely_match_are_refused():
    a = make_prices(np.linspace(100, 120, 400))
    b = a.iloc[::1].copy()
    shifted = b.index.where(np.arange(len(b)) % 3 == 0, b.index + pd.Timedelta(hours=5))
    b.index = pd.DatetimeIndex(shifted.to_numpy())  # as read from a file: without the old index's frequency
    with pytest.raises(UsageError, match="common|bar length"):
        data.check_together({"A": a, "B": b})
    with pytest.raises(UsageError, match="share no period"):
        data.check_together({"EARLY": a.iloc[:100], "LATE": a.iloc[200:]})
    data.check_together({"A": a, "LATE": a.iloc[250:]})  # a shorter history is fine
    data.check_together({"A": a, "WEEKDAYS": a[a.index.day_of_week < 5]})


def test_the_same_market_twice_is_refused(home):
    assert "once" in refused(home, "pairs", "DEMO_A", "DEMO_A")


@pytest.mark.parametrize("key,value", [("cash", 0), ("cash", -5), ("fee", -0.01), ("fee", 5), ("fee", "0.1%"), ("slippage", -1), ("seed", -1),
                                       ("fee", True), ("validate.cut_points", 0), ("validate.cut_points", -3), ("validate.cut_points", 2.5),
                                       ("validate.random_runs", 0), ("validate.perturbations", 0), ("validate.noise", -1),
                                       ("validate.split", 1.5), ("validate.blocks", 7), ("validate.blocks", 40), ("validate.max_p_value", 2),
                                       ("validate.min_deflated_sharpe", -1)])
def test_settings_that_would_disable_a_check_are_refused(tmp_path, key, value):
    create(tmp_path)
    config = json.loads((tmp_path / "backproof.json").read_text())
    target = config["validate"] if key.startswith("validate.") else config
    target[key.split(".")[-1]] = value
    (tmp_path / "backproof.json").write_text(json.dumps(config))
    with pytest.raises(UsageError, match=key.split(".")[-1]):
        Workspace(tmp_path)


def finer(prices, parts=12):
    """Consistent finer bars: they go open -> high -> low -> close and reproduce each bar exactly."""
    rows, index = [], []
    step = pd.Timedelta(hours=1) / parts
    for date, bar in prices.iterrows():
        path = np.full(parts, bar.close)
        path[0], path[1], path[2] = bar.open, bar.high, bar.low
        for k in range(parts):
            first = bar.open if k == 0 else path[k - 1]
            rows.append((first, max(first, path[k]), min(first, path[k]), path[k], 1.0))
            index.append(date + k * step)
    return pd.DataFrame(rows, columns=data.COLUMNS, index=pd.DatetimeIndex(index, name="date"))


def test_detail_must_reproduce_the_bars():
    prices = hourly(500)
    full = finer(prices)
    data.check_detail(prices, full, "full")
    data.check_detail(prices, full.drop(full.index[1000:1012]), "one hour missing")
    with pytest.raises(UsageError, match="high and low"):
        data.check_detail(prices, full[full.index.minute < 10], "holey")
    shifted = full.copy()
    shifted[["open", "high", "low", "close"]] *= 1.009
    with pytest.raises(UsageError, match="high and low"):
        data.check_detail(prices, shifted, "shifted")


def test_total_return_includes_the_first_traded_bar():
    returns = pd.Series([0.10, -0.05], index=pd.date_range("2024-01-02", periods=2))
    equity = engine.compound(1000.0, returns, pd.Timestamp("2024-01-01"))
    assert engine.metrics(equity)["return"] == pytest.approx(1.10 * 0.95 - 1) and equity.iloc[0] == 1000


def test_portfolio_reports_the_whole_return(home):
    shown = json.loads(run(home, "portfolio", "DEMO_A", "DEMO_B", "--json")[1])
    from backproof.quant import portfolio
    ws = Workspace(home)
    closes = pd.concat([data.load(ws, s).close.rename(s) for s in ("DEMO_A", "DEMO_B")], axis=1, join="inner")
    daily, _ = portfolio.backtest(closes, "equal", 90, 30, ws.config["fee"] + ws.config["slippage"])
    assert shown["results"][0]["return"] == pytest.approx(float((1 + daily).prod() - 1))


def test_a_strategy_name_used_twice_is_refused(home, odd):
    odd("strategies", "zz_mine.py", "from backproof.strategy import Strategy\n\n\nclass SmaCross(Strategy):\n    def on_bar(self, bar):\n        return 0\n")
    message = refused(home, "backtest", "-s", "SmaCross")
    assert "zz_mine.py" in message and "examples.py" in message
    assert run(home, "backtest", "-s", "Momentum")[0] == 0


BAD = '''from backproof.strategy import Strategy


class Levels(Strategy):
    params = {"sl": 0.05, "tp": 0.05}

    def setup(self):
        self.stop_loss, self.take_profit = self.p["sl"], self.p["tp"]

    def on_bar(self, bar):
        return 1


class NoDecision(Strategy):
    pass


class Words(Strategy):
    def on_bar(self, bar):
        return "buy"
'''


def test_nonsense_in_a_strategy_is_explained(home, odd):
    odd("strategies", "bad.py", BAD)
    for param in ("sl=-0.1", "tp=-0.05", "sl=nan"):
        assert ("stop_loss" if param.startswith("sl") else "take_profit") in refused(home, "backtest", "-s", "Levels", "--param", param)
    assert run(home, "backtest", "-s", "Levels", "--param", "sl=0")[0] == 0  # zero switches a level off
    assert "on_bar" in refused(home, "backtest", "-s", "NoDecision")
    assert "number" in refused(home, "backtest", "-s", "Words")


PRICE = ["price", "--spot", "100", "--strike", "100", "--days", "30"]


@pytest.mark.parametrize("command", [PRICE + ["--vol", "60"], PRICE + ["--vol", "nan"], ["price", "--spot", "inf", "--strike", "1", "--days", "3", "--vol", "1"],
                                     ["price", "--spot", "nan", "--strike", "1", "--days", "3", "--vol", "1"],
                                     ["iv", "--premium", "50", "--spot", "100", "--strike", "50", "--days", "30"], ["web", "--port", "99999"],
                                     ["surface", "--file", "DEMO_A.csv"], ["backtest"], ["ml", "--horizon", "0"],
                                     ["download-data", "BTCUSDT", "--start", "2026-02-01", "--end", "2026-01-01"]])
def test_impossible_requests_exit_2_with_json(home, command):
    assert refused(home, *command)


@pytest.mark.parametrize("row", ["2020-01-02,1,inf,1,1,1", "2020-01-02,1,2,1,1,-5"])
def test_infinite_prices_and_negative_volume_are_refused(home, odd, row):
    odd("data", "BROKEN.csv", "date,open,high,low,close,volume\n2020-01-01,1,2,1,1,1\n" + row + "\n")
    assert "BROKEN" in refused(home, "backtest", "-s", "SmaCross", "--symbol", "BROKEN")


def test_one_unreadable_file_does_not_hide_the_others(home, odd):
    odd("data", "empty.csv", "")
    code, out = run(home, "list-data", "--json")
    assert code == 0 and "DEMO_A" in out
    from backproof import web
    overview = web.App(Workspace(home)).overview()
    assert any(r["symbol"] == "DEMO_A" for r in overview["data"]) and "empty.csv" in overview["errors"]


def test_a_failed_download_names_what_was_saved(tmp_path, monkeypatch, capsys):
    from backproof import cli
    from test_first_user import candle

    def answer(url):
        if "NOPE" in url:
            raise UsageError("download failed: HTTP Error 400")
        return [candle(d) for d in range(1, 4)]

    create(tmp_path)
    monkeypatch.setattr(data, "_get", answer)
    code = cli.main(["--dir", str(tmp_path), "download-data", "AAA", "NOPE", "BBB", "--start", "2024-01-01"])
    err = capsys.readouterr().err
    assert code == 2 and "saved: AAA, BBB" in err and "NOPE" in err
    assert (tmp_path / "data" / "BBB.csv").is_file()


def test_walk_forward_says_what_it_left_out(home):
    code, out = run(home, "walk-forward", "-s", "Momentum", "--train", "730", "--test", "180", "--json")
    found = json.loads(out)
    assert code == 0 and found["unused_bars"] == (2500 - 730) % 180
    assert "left out" in run(home, "walk-forward", "-s", "Momentum")[1]


def test_value_at_risk_counts_bars(home):
    text = run(home, "var")[1]
    assert "days" not in text and "bars" in text


def test_detail_without_a_level_is_mentioned(home, odd):
    odd("data", "H.csv", lambda p: hourly(600).to_csv(p))
    odd("data", "H-5m.csv", lambda p: finer(hourly(600)).to_csv(p))
    assert "changes nothing" in run(home, "backtest", "-s", "SmaCross", "--symbol", "H", "--detail", "H-5m")[1]
