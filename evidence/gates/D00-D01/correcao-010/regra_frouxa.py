"""Loosen the new scan rule in a disposable copy and show that the tests notice.

Run at the repository root: uv run --locked python <this file>
Prints only test names: failure messages would carry the planted values into
the evidence. Exit 0 only when the untouched copy passes and every loosened
copy fails.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path.cwd()
SCANNER = "scripts/scan_g01.py"
REPRODUCED = "        if token in hashes:\n"
# name: (text in the scanner, what replaces it)
LOOSE = {
    "campo e lugar, sem valor": (REPRODUCED, "        if True:\n"),
    "qualquer hash de qualquer exemplo": (
        "        hashes = known.example(content)[field]\n",
        "        hashes = set().union(*(\n"
        "            known.example(p.read_text(encoding='utf-8'))[field]\n"
        "            for p in ROOT.glob('contracts/examples/**/*.json')\n"
        "        ))\n",
    ),
    "constantes aceitas em exemplo valido": (
        "        if at(INVALID_EXAMPLE):\n",
        "        if True:\n",
    ),
    "qualquer hexadecimal em maiusculas no invalido": (
        "if token == token.upper() and token.lower() in hashes:",
        "if token == token.upper():",
    ),
    "tudo em contracts/examples": (
        "    if field in EXAMPLE_FIELDS and at(EXAMPLE):\n",
        "    if path.startswith('contracts/examples/'):\n"
        "        return 'folder'\n"
        "    if field in EXAMPLE_FIELDS and at(EXAMPLE):\n",
    ),
    "repro sem recalcular": (" and token == known.repro:", ":"),
}


def run(name: str, change: tuple[str, str] | None) -> bool:
    with tempfile.TemporaryDirectory(prefix="evo-loose-") as temp:
        copy = Path(temp)
        tracked = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
        ).stdout.decode()
        for file in filter(None, tracked.split("\0")):
            (copy / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / file, copy / file)
        if change:
            old, new = change
            source = (copy / SCANNER).read_text(encoding="utf-8")
            if source.count(old) != 1:
                print(f"{name}: INCONCLUSIVE ({source.count(old)} matches)")
                return False
            (copy / SCANNER).write_text(source.replace(old, new), encoding="utf-8")
        done = subprocess.run(
            [sys.executable, "-m", "unittest", "tests.test_secret_rules"],
            cwd=copy,
            env={**os.environ, "PYTHONPATH": str(copy / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True,
            text=True,
            timeout=300,
        )
    failed = sorted(set(re.findall(r"^(?:FAIL|ERROR): (test_\w+)", done.stderr, re.M)))
    summary = done.stderr.strip().splitlines()[-1]
    print(f"{name}: exit {done.returncode}; {summary}")
    for test in failed:
        print(f"    {test}")
    return done.returncode == 0 if change is None else done.returncode != 0 and bool(failed)


def main() -> int:
    ok = [run("BASELINE", None), *(run(name, change) for name, change in LOOSE.items())]
    print("PASS" if all(ok) else "FAIL")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
