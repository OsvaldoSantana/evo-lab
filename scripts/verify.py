"""Single reproducible P0 gate. A non-executed mandatory check never passes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile", choices=["quick", "integration", "release"], default="integration"
    )
    parser.add_argument("--output", type=Path, default=ROOT / "evidence/gates/verification")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "src"),
        "EVO_QA_SEQUENCE_COUNT": "1000" if args.profile == "release" else "200",
    }
    records = []

    def execute(name, command):
        print(f"== {name} ==", flush=True)
        start = time.monotonic()
        try:
            result = subprocess.run(
                command, cwd=ROOT, env=env, text=True, capture_output=True, timeout=240
            )
            status = result.returncode
            output = result.stdout + result.stderr
        except (OSError, subprocess.TimeoutExpired) as e:
            status = 125
            output = f"not executed or incomplete: {e}"
        (out / f"{name}.log").write_text(output, encoding="utf-8")
        records.append(
            {
                "name": name,
                "command": command,
                "exit_code": status,
                "seconds": round(time.monotonic() - start, 3),
                "log": f"{name}.log",
            }
        )
        print(output[-2500:])
        return status == 0

    py = sys.executable
    execute("lint", [py, "-m", "ruff", "check", "src", "tests", "scripts"])
    execute("format", [py, "-m", "ruff", "format", "--check", "src", "tests", "scripts"])
    execute("typing", [py, "-m", "mypy", "src"])
    execute(
        "tests",
        [
            py,
            "-m",
            "coverage",
            "run",
            "--branch",
            "-m",
            "pytest",
            "-q",
            f"--junitxml={out / 'tests.xml'}",
        ],
    )
    covered = execute(
        "coverage_json", [py, "-m", "coverage", "json", "-o", str(out / "coverage.json")]
    )
    branch = None
    if covered:
        data = json.loads((out / "coverage.json").read_text())
        domain = data["files"].get("src/evo/domain.py", {}).get("summary", {})
        if domain.get("num_branches"):
            branch = 100 * domain["covered_branches"] / domain["num_branches"]
    records.append(
        {
            "name": "kernel_branch_threshold",
            "exit_code": 0 if branch is not None and branch >= 90 else 1,
            "value": branch,
            "minimum": 90,
        }
    )
    if args.profile == "release":
        execute(
            "selected_mutations",
            [py, "scripts/check_mutations.py", "--output", str(out / "mutation_results.json")],
        )
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, capture_output=True)
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    report = {
        "profile": args.profile,
        "commit": git.stdout.strip() if git.returncode == 0 else None,
        "tracked_changes_before_evidence": dirty.stdout.strip(),
        "python": sys.version,
        "qa_sequences": int(env["EVO_QA_SEQUENCE_COUNT"]),
        "steps_per_sequence": 30,
        "lock_sha256": hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        "checks": records,
        "passed": all(check["exit_code"] == 0 for check in records),
        "scope": "P0 scripted only; live pause/resume, LLM isolation and scientific benchmarks not homologated",
    }
    (out / "verification.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"P0 {args.profile}: {'PASS' if report['passed'] else 'FAIL'}; branch coverage {branch}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
