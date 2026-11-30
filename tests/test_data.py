import json
from datetime import datetime, timezone

import pandas as pd
import pytest

from backproof import data, demo
from backproof.quant import options
from backproof.workspace import UsageError


def candle(day):
    t = int(datetime(2024, 1, day, tzinfo=timezone.utc).timestamp() * 1000)
    return [t, "10", "12", "9", "11", "100", t + 86_399_999]


def test_download_keeps_completed_candles_only(ws, monkeypatch):
    still_open = [4_000_000_000_000, "1", "1", "1", "1", "1", 4_000_086_399_999]
    monkeypatch.setattr(data, "_get", lambda url: [candle(1), candle(2), still_open])
    out = data.download(ws, "testusdt", "2024-01-01")
    assert out["rows"] == 2 and out["kept_from_before"] == 0 and data.load(ws, "TESTUSDT").close.tolist() == [11.0, 11.0]
    (ws.data / "TESTUSDT.csv").unlink()


def test_download_errors_are_explained(ws, monkeypatch):
    monkeypatch.setattr(data, "_get", lambda url: [])
    with pytest.raises(UsageError, match="no candles"):
        data.download(ws, "NOPE")
    with pytest.raises(UsageError, match="BTC or ETH"):
        data.download_options(ws, "DOGE")


def test_option_download_feeds_the_surface(ws, monkeypatch):
    chain = demo.option_chain()
    monkeypatch.setattr(data, "_get", lambda url: {"result": json.loads(chain.to_json(orient="records"))})
    out = data.download_options(ws, "BTC")
    points = options.smile_points(pd.read_csv(ws.data / out["file"]))
    assert out["quotes"] == len(chain) and len(points) > 20
    (ws.data / out["file"]).unlink()


def test_demo_data_is_reproducible_and_the_smile_is_recovered(ws):
    a, b = demo.files(), demo.files()
    for name in a:
        pd.testing.assert_frame_equal(a[name], b[name])
    points = options.smile_points(a["demo_options.csv"])
    assert (abs(points[:, 2] - points[:, 3]) < 0.01).all()
    assert len(data.load(ws, "DEMO_A")) == demo.BARS


def test_periods_setting_is_checked(tmp_path):
    from backproof.workspace import Workspace
    for bad in ('"daily"', "0", "-5", "true"):
        (tmp_path / "backproof.json").write_text('{"periods_per_year": ' + bad + "}")
        with pytest.raises(UsageError, match="periods_per_year"):
            Workspace(tmp_path)
    (tmp_path / "backproof.json").write_text('{"periods_per_year": 252}')
    assert Workspace(tmp_path).config["periods_per_year"] == 252
