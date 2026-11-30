"""Every Python example in the documentation must run."""
import re
from pathlib import Path

import pytest

from backproof import data, multi, strategy, validate

ROOT = Path(__file__).resolve().parent.parent
BLOCKS = [(path.name, i, code) for path in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
          for i, code in enumerate(re.findall(r"```python\n(.*?)```", path.read_text(encoding="utf-8"), re.S))]


@pytest.mark.parametrize("source,number,code", BLOCKS, ids=[f"{s}-{i}" for s, i, _ in BLOCKS])
def test_example_runs(ws, quick, source, number, code):
    if code.lstrip().startswith(("stop_loss", "    stop_loss")) or "class " not in code:
        pytest.skip("a fragment, not a strategy")
    if "class MyStrategy(Strategy):\n    stop_loss" in code:
        code = "from backproof.strategy import Strategy\n\n\n" + code + "\n    def on_bar(self, bar):\n        return 1.0\n"
    path = ws.strategies / f"doc_{source.split('.')[0].lower()}_{number}.py"
    path.write_text(code, "utf-8")
    try:
        found, errors = strategy.load_all(ws)
        assert path.name not in errors, errors.get(path.name)
        names = re.findall(r"^class (\w+)\(", code, re.M)
        assert names
        for name in names:
            cls = found[name]
            if cls.multi:
                frames = multi.align({s: data.load(ws, s) for s in ("DEMO_A", "DEMO_B")})
                assert multi.run(frames, cls()).equity.iloc[-1] > 0
            else:
                assert validate.validate(cls, data.load(ws, "DEMO_A"), quick)["checks"][0]["status"] == "pass"
    finally:
        path.unlink()
