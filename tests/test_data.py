import json

import pandas as pd
import pytest

from backproof import data, demo
from backproof.quant import options
from backproof.workspace import UsageError


def test_option_download_errors_are_explained(ws):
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
