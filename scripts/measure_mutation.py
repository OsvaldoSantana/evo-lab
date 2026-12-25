"""Mutation score of the critical modules (PIT-001 section 06). Linux only.

Copies the committed tree to a disposable folder, writes the mutmut settings
there (pyproject.toml of the project is not touched) and runs:

    uv run --locked --with mutmut==3.10.0 python scripts/measure_mutation.py --output DIR

Score = detected / (total - invalid - proven equivalent). Survived, no tests,
suspicious, segfault and not checked count as undetected. A timeout counts only
if scripts/mutation_classification.json shows the loop or block it causes; an
equivalent mutant only if that file justifies it. Exits 1 below the threshold.
"""

from __future__ import annotations

import argparse
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
CLASSIFICATION = ROOT / "scripts/mutation_classification.json"
# Frozen before the first result; never changed to fit one.
CRITICAL = [
    "src/evo/domain.py",
    "src/evo/scheduler.py",
    "src/evo/ledger.py",
    "src/evo/control.py",
    "src/evo/manifest.py",
]
SEPARATE = ["src/evo/control_cli.py", "src/evo/__main__.py"]
THRESHOLD = 85.0
MUTMUT = "3.10.0"
# mutmut injects an import into the measured copy, which this test forbids.
DESELECTED = "tests/test_control.py::Boundaries::test_imports_stay_local"

SETTINGS = f"""[mutmut]
source_paths=src/
only_mutate=
{chr(10).join("    " + path for path in CRITICAL + SEPARATE)}
also_copy=
    fixtures/
    scripts/
    .gitignore
pytest_add_cli_args=
    -p
    no:cacheprovider
    --deselect={DESELECTED}
pytest_add_cli_args_test_selection=
    tests/
use_git_change_detection=false
"""

# mutmut picks its settings from pyproject.toml when it has [tool.mutmut], else setup.cfg.
EXTRACT = """
import json, sys
from pathlib import Path
from mutmut.mutation.data import SourceFileMutationData
from mutmut.mutation.diff_apply import get_diff_for_mutant
from mutmut.stats import status_by_exit_code

records = []
for name in json.loads(sys.argv[1]):
    data = SourceFileMutationData(path=Path(name))
    data.load()
    for mutant, code in sorted(data.exit_code_by_key.items()):
        status = status_by_exit_code[code]
        record = {"module": name, "id": mutant, "exit_code": code, "status": status}
        if status != "killed":
            record["diff"] = get_diff_for_mutant(mutant, path=data.path)
        records.append(record)
Path(sys.argv[2]).write_text(json.dumps(records), encoding="utf-8")
"""


def diff_key(diff: str) -> str:
    """Identify a mutant by what it changes, not by its number in one run."""
    lines = [
        line.strip() if line[0] == " " else line[0] + line[1:].strip()
        for line in diff.splitlines()
        if line[:1] in "+-" and not line.startswith(("+++", "---"))
    ]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:16]


def function_of(mutant: str) -> str:
    return mutant.rsplit("__mutmut_", 1)[0]


def classify(records: list[dict], rules: dict) -> None:
    """Attach the reviewed verdict of each undetected mutant, matched by content."""
    entries = {(entry["mutant"], entry["diff_key"]): entry for entry in rules["mutants"]}
    for record in records:
        if record["status"] == "killed":
            continue
        key = (function_of(record["id"]), diff_key(record["diff"]))
        record["diff_key"] = key[1]
        entry = entries.get(key)
        record["verdict"] = entry["verdict"] if entry else "unclassified"
        record["analysis"] = entry["analysis"] if entry else ""


def score(records: list[dict]) -> dict:
    def count(predicate) -> int:
        return sum(1 for record in records if predicate(record))

    total = len(records)
    invalid = count(lambda r: r.get("verdict") == "invalid")
    equivalent = count(lambda r: r["status"] == "survived" and r.get("verdict") == "equivalent")
    detected = count(
        lambda r: (
            r["status"] == "killed"
            or (r["status"] == "timeout" and r.get("verdict") == "timeout_detected")
        )
    )
    statuses: dict[str, int] = {}
    for record in records:
        statuses[record["status"]] = statuses.get(record["status"], 0) + 1
    raw_base, base = total - invalid, total - invalid - equivalent
    return {
        "total": total,
        "statuses": statuses,
        "detected": detected,
        "invalid": invalid,
        "equivalent": equivalent,
        "raw_score": round(100 * detected / raw_base, 2) if raw_base else None,
        "adjusted_score": round(100 * detected / base, 2) if base else None,
    }


def run(command: list[str], cwd: Path, log: Path) -> int:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTHONPATH", None)
    with log.open("w", encoding="utf-8") as stream:
        return subprocess.run(
            command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, check=False
        ).returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--keep", type=Path, help="Keep the disposable copy here for triage")
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("measured on Linux only")
    if metadata.version("mutmut") != MUTMUT:
        parser.error(f"mutmut {MUTMUT} is required")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True, check=True
    ).stdout.strip()

    with tempfile.TemporaryDirectory(prefix="evo-mutmut-") as temp:
        copy = args.keep.resolve() if args.keep else Path(temp) / "tree"
        copy.mkdir(parents=True, exist_ok=False)
        tracked = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, text=True, capture_output=True, check=True
        ).stdout.split("\0")
        for name in filter(None, tracked):
            if name.startswith("evidence/"):
                continue
            target = copy / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, target)
        (copy / "setup.cfg").write_text(SETTINGS, encoding="utf-8")

        start = time.monotonic()
        mutmut = [sys.executable, "-m", "mutmut", "run", "--max-children", str(args.workers)]
        code = run(mutmut, copy, out / "mutmut-run.log")
        seconds = round(time.monotonic() - start, 1)
        if code != 0:
            print(f"mutmut run failed with exit {code}; see {out / 'mutmut-run.log'}")
            return 1
        dump = Path(temp) / "mutants.json"
        extract = [sys.executable, "-c", EXTRACT, json.dumps(CRITICAL + SEPARATE), str(dump)]
        if run(extract, copy, out / "mutmut-extract.log") != 0:
            print(f"could not read the results; see {out / 'mutmut-extract.log'}")
            return 1
        records = json.loads(dump.read_text(encoding="utf-8"))

    rules = json.loads(CLASSIFICATION.read_text(encoding="utf-8"))
    classify(records, rules)
    modules = {
        name: score([r for r in records if r["module"] == name]) for name in CRITICAL + SEPARATE
    }
    critical = score([r for r in records if r["module"] in CRITICAL])
    passed = critical["adjusted_score"] is not None and critical["adjusted_score"] >= THRESHOLD
    report = {
        "commit": commit,
        "tool": f"mutmut {MUTMUT}",
        "python": sys.version,
        "workers": args.workers,
        "seconds": seconds,
        "critical_scope": CRITICAL,
        "reported_apart": SEPARATE,
        "deselected_in_measurement_only": DESELECTED,
        "settings": SETTINGS,
        "threshold": THRESHOLD,
        "critical": critical,
        "modules": modules,
        "unclassified": sum(r.get("verdict") == "unclassified" for r in records),
        "passed": passed,
    }
    (out / "mutation-score.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    undetected = [r for r in records if r["status"] != "killed"]
    (out / "undetected-mutants.json").write_text(
        json.dumps(undetected, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps({"critical": critical, "passed": passed}, indent=2))
    for name, result in modules.items():
        print(f"{name}: raw {result['raw_score']} adjusted {result['adjusted_score']}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
