"""Run each open mutant of the two CLI modules against the process tests.

Adapted from correcao-009/etapa3/mutation/check_cli_mutants.py: mutmut activates
a mutant by module name, and the tests start `python -m evo`, where the mutant
never runs. Here each diff is applied to a disposable copy and the tests run on it.

Usage, from the repository root:
    uv run --locked python evidence/gates/correcao-015/mutation/check_cli_mutants.py \\
        --undetected FILE --output FILE
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[4]
TARGETS = ("src/evo/__main__.py", "src/evo/control_cli.py")
TESTS = [
    f"tests/test_{name}.py"
    for name in ("checkpoint_processes", "cli_refusals", "nesting", "demo_operator", "utf16")
] + ["tests/test_control.py"]


def apply(source: str, diff: str) -> str:
    """Replace each hunk's old block, which must occur exactly once."""
    hunks: list[tuple[list[str], list[str]]] = []
    for line in diff.splitlines():
        if line.startswith(("---", "+++")):
            continue
        if line.startswith("@@"):
            hunks.append(([], []))
        elif hunks:
            mark, text = line[:1], line[1:]
            if mark in (" ", "-"):
                hunks[-1][0].append(text)
            if mark in (" ", "+"):
                hunks[-1][1].append(text)
    for old, new in hunks:
        before, after = "\n".join(old), "\n".join(new)
        if source.count(before) != 1:
            raise ValueError("hunk does not match exactly once")
        source = source.replace(before, after)
    return source


def run(record: dict) -> dict:
    with tempfile.TemporaryDirectory() as temp:
        copy = Path(temp)
        for name in ("src", "tests", "fixtures", "scripts", "contracts"):
            shutil.copytree(ROOT / name, copy / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(ROOT / "pyproject.toml", copy / "pyproject.toml")
        if record["diff"] is not None:
            target = copy / record["module"]
            target.write_text(apply(target.read_text("utf-8"), record["diff"]), encoding="utf-8")
        command = [sys.executable, "-m", "pytest", "-q", "-x", "--tb=no", "-p", "no:cacheprovider"]
        try:
            result = subprocess.run(
                [*command, *TESTS],
                cwd=copy,
                env={**os.environ, "PYTHONPATH": str(copy / "src")},
                text=True,
                capture_output=True,
                timeout=300,
            )
        except subprocess.TimeoutExpired:
            return {"id": record["id"], "result": "TIMEOUT", "by": ""}
    failed = [line for line in result.stdout.splitlines() if line.startswith(("FAILED", "SUBFAIL"))]
    outcome = {0: "SURVIVED", 1: "DETECTED"}.get(result.returncode, f"EXIT {result.returncode}")
    return {"id": record["id"], "result": outcome, "by": failed[0] if failed else ""}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--undetected", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    records = [
        record
        for record in json.loads(args.undetected.read_text(encoding="utf-8"))
        if record["module"] in TARGETS and record.get("verdict") == "unclassified"
    ]
    control = run({"id": "no mutation", "diff": None})
    if control["result"] != "SURVIVED":
        raise SystemExit(f"the tests fail without a mutation: {control}")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(run, records))
    args.output.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    for result in results:
        print(result["result"], result["id"].rsplit(".", 1)[-1], result["by"][:110])
    detected = sum(result["result"] == "DETECTED" for result in results)
    print(f"{detected}/{len(results)} detected by the process tests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
