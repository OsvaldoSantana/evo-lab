"""Mutation score of the critical modules (PIT-001 section 06). Linux only.

Copies the committed tree to a disposable folder, writes the mutmut settings
there (pyproject.toml of the project is not touched) and runs:

    uv run --locked --with mutmut==3.10.0 python scripts/measure_mutation.py \\
        --output DIR --work WORKDIR

A full run can outlast a time limit of the machine, so it stops after
--segment-seconds with exit 3 and the same command carries on: mutmut keeps each
result and only runs what is left. WORKDIR holds the disposable copy; a segment
is refused if the code there or here is not the one the first segment copied.

Score = detected / (total - invalid - proven equivalent). Survived, no tests,
suspicious, segfault and not checked count as undetected. A timeout counts only
if the classification file shows the loop or block it causes; an equivalent
mutant only if that file justifies it. Exits 1 below the threshold.

The verdicts are a reviewed judgement, so they are an input, not part of the
measured code: --reclassify applies a new --classification to the results of a
finished run, without running a mutant again. The file is
{"mutants": [{"mutant", "diff_key", "verdict", "analysis"}]}, with verdict
equivalent, invalid, timeout_detected or accepted_gap (still undetected).
"""

from __future__ import annotations

import argparse
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from verify_g01 import without_git_variables

ROOT = Path(__file__).resolve().parents[1]
# Frozen before the first result; never changed to fit one.
CRITICAL = [
    "src/evo/domain.py",
    "src/evo/scheduler.py",
    "src/evo/ledger.py",
    "src/evo/control.py",
    "src/evo/manifest.py",
    "src/evo/jsontree.py",
    "src/evo/report.py",
    "src/evo/incidents.py",
]
SEPARATE = ["src/evo/control_cli.py", "src/evo/__main__.py"]
THRESHOLD = 85.0
MUTMUT = "3.10.0"
# mutmut injects an import into the measured copy, which this test forbids.
DESELECTED = "tests/test_control.py::Boundaries::test_imports_stay_local"
# The copy has no evidence/ and is no Git repository; neither test judges src/.
REPRO = "tests/test_secret_rules.py::Rules::test_the_repro_output_hash_is_recomputed"
IGNORED = "tests/test_git_env.py"

SETTINGS = f"""[mutmut]
source_paths=src/
only_mutate=
{chr(10).join("    " + path for path in CRITICAL + SEPARATE)}
also_copy=
    fixtures/
    contracts/
    scripts/
    .gitignore
pytest_add_cli_args=
    -p
    no:cacheprovider
    --deselect={DESELECTED}
    --deselect={REPRO}
    --ignore={IGNORED}
pytest_add_cli_args_test_selection=
    tests/
use_git_change_detection=false
"""

# Files that can change a result; a resumed run must find them unchanged.
MEASURED = (
    "src/",
    "tests/",
    "scripts/",
    "fixtures/",
    "contracts/",
    "pyproject.toml",
    "uv.lock",
    ".gitignore",
)
MARKER = "evo-mutation-work.json"
INCOMPLETE = 3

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


def git(*args: str) -> str:
    command, env = ["git", *args], without_git_variables()
    return subprocess.run(
        command, cwd=ROOT, env=env, text=True, capture_output=True, check=True
    ).stdout


def run(command: list[str], cwd: Path, log: Path, seconds: float | None = None) -> int | None:
    """Exit code of the command, or None if it was stopped after `seconds`."""
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    # The mutated sources are large; without cached bytecode every subprocess the
    # tests start would compile them again. The copy is disposable.
    env.pop("PYTHONDONTWRITEBYTECODE", None)
    with log.open("w", encoding="utf-8") as stream:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # so that its forked workers stop with it
        )
        try:
            return process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            return None
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()


def fingerprint(folder: Path, names: list[str]) -> dict[str, str]:
    return {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in names}


def prepare(work: Path) -> dict:
    """Copy the committed tree on the first segment; verify it on the next ones."""
    if git("status", "--porcelain", "--untracked-files=no", "--", *MEASURED).strip():
        raise SystemExit("commit the code first: the result is attributed to HEAD")
    # assume-unchanged and skip-worktree hide an edit from git status.
    flagged = git("ls-files", "-z", "-v", "--", *MEASURED).split("\0")
    if any(entry and not entry.startswith("H ") for entry in flagged):
        raise SystemExit("unmark the files first: the index hides edits from git status")
    tracked = [n for n in git("ls-files", "-z").split("\0") if n and not n.startswith("evidence/")]
    relevant = [n for n in tracked if n.startswith(MEASURED)]
    marker = work.parent / f"{work.name}.{MARKER}"
    if marker.exists():
        state = json.loads(marker.read_text(encoding="utf-8"))
        if fingerprint(ROOT, relevant) != state["files"]:
            raise SystemExit("the code changed since the first segment: use a new --work")
        if fingerprint(work, relevant) != state["files"]:
            raise SystemExit("the disposable copy was altered: use a new --work")
        return state

    work.mkdir(parents=True, exist_ok=False)
    for name in tracked:
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    (work / "setup.cfg").write_text(SETTINGS, encoding="utf-8")
    state = {
        "commit": git("rev-parse", "HEAD").strip(),
        "files": fingerprint(ROOT, relevant),
        "segments": [],
    }
    marker.write_text(json.dumps(state), encoding="utf-8")
    return state


def publish(out: Path, records: list[dict], run_info: dict, classification: Path | None) -> int:
    """Apply the verdicts, write the score and return the exit code of the gate."""
    rules = {"mutants": []}
    if classification:
        rules = json.loads(classification.read_text(encoding="utf-8"))
    classify(records, rules)
    modules = {
        name: score([r for r in records if r["module"] == name]) for name in CRITICAL + SEPARATE
    }
    critical = score([r for r in records if r["module"] in CRITICAL])
    passed = critical["adjusted_score"] is not None and critical["adjusted_score"] >= THRESHOLD
    report = {
        **run_info,
        "classification_sha256": (
            hashlib.sha256(classification.read_bytes()).hexdigest() if classification else None
        ),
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--work", type=Path, help="Disposable copy, kept for resume")
    parser.add_argument("--classification", type=Path)
    parser.add_argument("--reclassify", action="store_true")
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--segment-seconds", type=float, default=6600)
    args = parser.parse_args()
    out = args.output.resolve()
    results = out / "mutation-results.json"
    if args.reclassify:
        saved = json.loads(results.read_text(encoding="utf-8"))
        return publish(out, saved["mutants"], saved["run"], args.classification)
    if args.work is None:
        parser.error("--work is required to run mutants")
    if sys.platform != "linux":
        parser.error("measured on Linux only")
    if metadata.version("mutmut") != MUTMUT:
        parser.error(f"mutmut {MUTMUT} is required")
    out.mkdir(parents=True, exist_ok=True)
    work = args.work.resolve()
    state = prepare(work)

    start = time.monotonic()
    number = len(state["segments"]) + 1
    log = out / f"mutmut-run-{number}.log"
    mutmut = [sys.executable, "-m", "mutmut", "run", "--max-children", str(args.workers)]
    code = run(mutmut, work, log, args.segment_seconds)
    state["segments"].append({"seconds": round(time.monotonic() - start, 1), "exit_code": code})
    (work.parent / f"{work.name}.{MARKER}").write_text(json.dumps(state), encoding="utf-8")
    if code is None:
        print(f"segment {number} stopped at its time limit; run the same command again")
        return INCOMPLETE
    if code != 0:
        print(f"mutmut run failed with exit {code}; see {log}")
        return 1

    with tempfile.TemporaryDirectory(prefix="evo-mutmut-") as temp:
        dump = Path(temp) / "mutants.json"
        extract = [sys.executable, "-c", EXTRACT, json.dumps(CRITICAL + SEPARATE), str(dump)]
        if run(extract, work, out / "mutmut-extract.log") != 0:
            print(f"could not read the results; see {out / 'mutmut-extract.log'}")
            return 1
        records = json.loads(dump.read_text(encoding="utf-8"))

    run_info = {
        "commit": state["commit"],
        "tool": f"mutmut {MUTMUT}",
        "python": sys.version,
        "workers": args.workers,
        "segments": state["segments"],
        "critical_scope": CRITICAL,
        "reported_apart": SEPARATE,
        "deselected_in_measurement_only": [DESELECTED, REPRO, IGNORED],
        "settings": SETTINGS,
    }
    # One mutant per line: the whole run stays auditable without a huge diff.
    lines = ",\n".join(json.dumps(r, ensure_ascii=False) for r in records)
    results.write_text(
        '{"run": ' + json.dumps(run_info) + ',\n"mutants": [\n' + lines + "\n]}\n",
        encoding="utf-8",
    )
    return publish(out, records, run_info, args.classification)


if __name__ == "__main__":
    raise SystemExit(main())
