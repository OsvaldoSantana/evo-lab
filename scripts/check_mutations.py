"""Reproducible manual P0 mutation check; never changes the source tree.

Each listed mutation has exactly one substitution in a disposable copy of the
kernel. Run: .venv/bin/python scripts/check_mutations.py (or another Python 3.12).
Only the frozen independent reference suite is used. Equivalent or untested
mutations are not silently counted as detected; the list is scoped, not an
exhaustive mutation score. A surviving or inconclusive mutant returns nonzero.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
KERNEL = ROOT / "src/evo/domain.py"
MUTATIONS = {
    "M01_WIDTH_BOUNDARY": ("and 0 <= value[0] < width", "and 0 <= value[0] <= width"),
    "M02_DIAGONAL": (
        "if sum(abs(a - b) for a, b in zip(position, destination)) != 1:",
        "if sum(abs(a - b) for a, b in zip(position, destination)) not in (1, 2):",
    ),
    "M03_PICK_CAPACITY": ('if _carrying(state, actor_id) >= state["capacity"]:', "if False:"),
    "M04_HANDOFF_CAPACITY": ('if _carrying(state, recipient) >= state["capacity"]:', "if False:"),
    "M05_RECIPE": (
        'if Counter(item["category"] for item in selected) != task["recipe"]:',
        "if False:",
    ),
    "M06_INSPECTION": (
        'all(_ground_at(item, position) and item["inspected"] for item in selected)',
        "all(_ground_at(item, position) for item in selected)",
    ),
    "M07_SCORE": (
        'state["score"] = sum(bool(task["delivered_ids"]) for task in state["tasks"].values())',
        'state["score"] = 0',
    ),
    "M08_CUSTODY": ('if item["holder"] != actor_id:', "if False:"),
    "M09_ALIAS": ("snapshot = deepcopy(state)", "snapshot = state"),
    "M10_DESTINATION": ('if position != task["destination"]:', "if False:"),
    "M11_INSPECT_IDEMPOTENT": (
        'item["inspected"] = True',
        'item["inspected"] = not item["inspected"]',
    ),
    "M12_SCORE_VALIDATION": (
        '_require(state["score"] == completed, "Score differs from completed tasks")',
        "pass",
    ),
}
COMMAND = ["-m", "unittest", "discover", "-s", "tests", "-p", "test_reference.py"]
EVIDENCE_FILES = [
    "src/evo/domain.py",
    "tests/test_reference.py",
    "tests/reference_oracle.py",
    "fixtures/p0.json",
    "fixtures/p0_solution.json",
]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def isolated_case(name: str, source: str, old: str | None = None, new: str | None = None):
    """Return report from a single isolated baseline or mutated source."""
    if old is not None and new is not None:
        count = source.count(old)
        if count != 1:
            return {"id": name, "status": "INCONCLUSIVE", "reason": f"Substitution count: {count}"}
        changed = source.replace(old, new)
    else:
        changed = source
    patch = "\n".join(
        difflib.unified_diff(
            source.splitlines(),
            changed.splitlines(),
            fromfile="domain.py",
            tofile="mutant/domain.py",
            lineterm="",
        )
    )
    with tempfile.TemporaryDirectory(prefix="evo-p0-mutant-") as temp:
        copy = Path(temp)
        (copy / "src/evo").mkdir(parents=True)
        shutil.copy2(ROOT / "src/evo/__init__.py", copy / "src/evo/__init__.py")
        (copy / "src/evo/domain.py").write_text(changed, encoding="utf-8")
        for file in EVIDENCE_FILES[1:]:
            dest = copy / file
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(ROOT / file, dest)
        env = dict(
            os.environ,
            PYTHONPATH=str(copy / "src"),
            PYTHONDONTWRITEBYTECODE="1",
            EVO_QA_SEQUENCE_COUNT="200",
        )
        try:
            p = subprocess.run(
                [sys.executable, *COMMAND],
                cwd=copy,
                env=env,
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"id": name, "status": "INCONCLUSIVE", "reason": "timeout 90s", "diff": patch}
    full = p.stdout + "\n" + p.stderr
    ran = re.search(r"Ran (\d+) tests? in", full)
    n_tests = int(ran.group(1)) if ran else None
    failure_labels = [line for line in full.splitlines() if line.startswith(("FAIL:", "ERROR:"))]
    summary = [line for line in full.splitlines() if line.startswith(("FAILED", "OK"))]
    complete = n_tests == 8 and bool(summary)
    if not complete:
        status = "INCONCLUSIVE"
    elif name == "BASELINE":
        status = "PASS" if p.returncode == 0 else "FAIL"
    elif p.returncode != 0 and failure_labels:
        status = "DETECTED"
    elif p.returncode == 0:
        status = "SURVIVED"
    else:
        status = "INCONCLUSIVE"
    return {
        "id": name,
        "status": status,
        "returncode": p.returncode,
        "tests_executed": n_tests,
        "detected_by_first_test": failure_labels[0] if failure_labels else None,
        "failure_subcases": len(failure_labels),
        "summary": summary[-1] if summary else None,
        "diff": patch,
        "mutant_source_sha256": digest(changed.encode()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "evidence/gates/mutation_results.json"
    )
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.workers <= 8:
        parser.error("--workers deve ser 1..8")
    source = KERNEL.read_text(encoding="utf-8")
    source_sha = digest(KERNEL.read_bytes())
    baseline = isolated_case("BASELINE", source)
    entries = list(MUTATIONS.items())
    results = []
    if baseline["status"] == "PASS":
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [
                pool.submit(isolated_case, name, source, old, new) for name, (old, new) in entries
            ]
            results = [future.result() for future in futures]
    unchanged = digest(KERNEL.read_bytes()) == source_sha
    detected = sum(result["status"] == "DETECTED" for result in results)
    report = {
        "schema": "EVO-P0-manual-mutation/1",
        "python": sys.version,
        "command": ["python", *COMMAND],
        "method": "Temporary copies isolated from original kernel; exactly one targeted substitution per mutant; baseline must pass.",
        "scope": "12 selected critical mutations, not exhaustive mutmut score",
        "differential_sequences": 200,
        "steps_per_sequence": 30,
        "source_files_sha256": {
            file: digest((ROOT / file).read_bytes()) for file in EVIDENCE_FILES
        },
        "baseline": baseline,
        "mutants": results,
        "expected_mutants": len(MUTATIONS),
        "detected_count": detected,
        "source_unchanged": unchanged,
        "all_selected_detected": detected == len(MUTATIONS) and unchanged,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"Baseline: {baseline['status']} | Selected mutations detected: {detected}/{len(MUTATIONS)} | Source unchanged: {unchanged}"
    )
    for result in results:
        print(f"{result['id']}: {result['status']} (exit {result.get('returncode')})")
    return 0 if report["all_selected_detected"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
