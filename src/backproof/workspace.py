"""The user directory: configuration, strategies, data and results. Nothing is written anywhere else."""
import json
import re
import shutil
from importlib import resources
from pathlib import Path

CONFIG = "backproof.json"
DEFAULTS = {
    "symbol": "DEMO_A",
    "cash": 10000.0,
    "fee": 0.001,
    "slippage": 0.0005,
    "periods_per_year": "auto",
    "seed": 0,
    "validate": {"split": 0.7, "random_runs": 300, "perturbations": 200, "noise": 0.25, "cut_points": 8,
                 "max_p_value": 0.05, "blocks": 12, "max_overfit_probability": 0.5, "max_unseen_loss": 0.2, "min_positive_perturbations": 0.8, "min_deflated_sharpe": 0.95},
}


class UsageError(Exception):
    """Something the user can fix: shown without a traceback, exit code 2."""


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        path = self.root / CONFIG
        if not path.is_file():
            raise UsageError(f"no {CONFIG} in {self.root}: run `backproof init {root}` first, or pass --dir")
        try:
            given = json.loads(path.read_text("utf-8"))
        except ValueError as e:
            raise UsageError(f"{path} is not valid JSON: {e}") from None
        unknown = set(given) - set(DEFAULTS)
        unknown |= {f"validate.{k}" for k in set(given.get("validate", {})) - set(DEFAULTS["validate"])}
        if unknown:
            raise UsageError(f"unknown settings in {CONFIG}: {', '.join(sorted(unknown))}")
        self.config = {**DEFAULTS, **given, "validate": {**DEFAULTS["validate"], **given.get("validate", {})}}
        periods = self.config["periods_per_year"]
        if periods != "auto" and not (isinstance(periods, (int, float)) and not isinstance(periods, bool) and periods > 0):
            raise UsageError(f'{CONFIG}: periods_per_year is "auto" or a positive number of trading days per year')
        self.strategies = self.root / "strategies"
        self.data = self.root / "data"
        self.results = self.root / "results"

    def result_path(self, name, suffix):
        self.results.mkdir(exist_ok=True)
        return self.results / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', name)}.{suffix}"


def packaged(folder):
    return resources.files("backproof") / folder


def create(root):
    """New user directory with synthetic demo data and example strategies. Existing files are never overwritten."""
    root = Path(root)
    created = []
    for sub in ("strategies", "data", "results"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    wanted = [(packaged("templates") / name, root / "strategies" / name) for name in ("examples.py", "cheater.py", "portfolios.py")]
    for source, target in wanted:
        if not target.exists():
            with resources.as_file(source) as path:
                shutil.copy(path, target)
            created.append(str(target.relative_to(root)))
    from backproof import demo
    missing = {name: table for name, table in demo.files().items() if not (root / "data" / name).exists()}
    for name, table in missing.items():
        table.to_csv(root / "data" / name, index=False)
        created.append(f"data/{name}")
    if not (root / CONFIG).exists():
        (root / CONFIG).write_text(json.dumps(DEFAULTS, indent=2) + "\n", "utf-8")
        created.append(CONFIG)
    return created
