"""Writes one CloudFormation file with the job's code inside it.

    python aws/build.py            # writes dist/sector-signals.yaml

Lambda runs a single index.py here, so the modules are joined into one. Their imports of each other are dropped.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from sector_signals.sources import ALL_SERIES  # noqa: E402

MODULES = ["sector_signals/sources.py", "sector_signals/store.py", "sector_signals/collect.py", "aws/handler.py"]
OWN_IMPORT = re.compile(r"^from (__future__|\.\w+|sector_signals\.\w+) import .*\n", re.M)


def code() -> str:
    parts = [f"# ----- {name} -----\n" + OWN_IMPORT.sub("", (ROOT / name).read_text()) for name in MODULES]
    return "from __future__ import annotations\n\n" + "\n\n".join(parts)


def template() -> str:
    lines = code().splitlines()
    block = "\n".join(" " * 10 + line if line.strip() else "" for line in lines)
    out = (ROOT / "aws/template.yaml").read_text().replace('ZipFile: "@@CODE@@"', "ZipFile: |\n" + block)
    out = out.replace("@@SERIES@@", ",".join(ALL_SERIES))
    if "@@" in out or not out.isascii():
        raise SystemExit("the template did not take the code, or holds characters a console upload may garble")
    return out


if __name__ == "__main__":
    target = ROOT / "dist/sector-signals.yaml"
    target.parent.mkdir(exist_ok=True)
    target.write_text(template())
    print(target, len(template()), "bytes")
