"""Every Python example in the documentation must run."""
import re
import shlex
from pathlib import Path

import pytest

from backproof import cli, data, multi, strategy, validate
from backproof.freqtrade_compat import IStrategy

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
            elif issubclass(cls, IStrategy):  # exits are applied by the multi-pair modes only: load it, compute its signals
                frame = data.load(ws, "DEMO_A")
                instance = cls()
                instance.prepare(frame)
                assert len(instance.wanted) == len(frame)
            else:
                assert validate.validate(cls, data.load(ws, "DEMO_A"), quick)["checks"][0]["status"] == "pass"
    finally:
        path.unlink()


def commands():
    """Every `backproof …` command shown in a shell block or between backticks."""
    found = []
    for path in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), ROOT / "src/backproof/templates/SKILL.md"]:
        text = path.read_text(encoding="utf-8")
        blocks = re.findall(r"```(?:bash|sh)\n(.*?)```", text, re.S)
        lines = [line for block in blocks for line in block.splitlines()]
        inline = re.findall(r"`(backproof [^`\n]+)`", re.sub(r"```.*?```", "", text, flags=re.S))
        lines += [c for c in inline if len(c.split()) > 2]  # "`backproof validate`" alone only names a command
        for line in lines:
            for part in line.split("&&"):
                part = part.split(" #")[0].strip()
                if part.startswith("backproof ") and not re.search(r"COMMAND|--help|…|\.\.\.", part):
                    found.append((path.name, part))
    return found


COMMANDS = commands()


def test_the_documentation_shows_commands():
    assert len(COMMANDS) > 15, COMMANDS


@pytest.mark.parametrize("source,command", COMMANDS, ids=[f"{s}: {c}"[:80] for s, c in COMMANDS])
def test_documented_command_is_accepted_by_the_parser(source, command):
    cli.build_parser().parse_args(shlex.split(command)[1:])
