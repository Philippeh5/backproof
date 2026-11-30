import numpy as np
import pandas as pd
import pytest

from backproof.workspace import Workspace, create


def make_prices(closes, opens=None):
    closes = np.asarray(closes, dtype=float)
    opens = np.concatenate([[closes[0]], closes[:-1]]) if opens is None else np.asarray(opens, dtype=float)
    return pd.DataFrame({"open": opens, "high": np.maximum(opens, closes), "low": np.minimum(opens, closes), "close": closes, "volume": 1.0},
                        index=pd.date_range("2018-01-01", periods=len(closes), name="date"))


@pytest.fixture(scope="session")
def ws(tmp_path_factory):
    root = tmp_path_factory.mktemp("userdir")
    create(root)
    return Workspace(root)


@pytest.fixture()
def quick(ws):
    return {**ws.config, "validate": {**ws.config["validate"], "random_runs": 60, "perturbations": 30}}
