"""G01 benchmark, standard library only (PIT-001 section 06).

Paired cases run on the base (main 17a2fa4) and on the candidate, on the same
inputs, alternating, on this machine. Operator control has no counterpart in the
base and is recorded as a baseline. One full round is discarded as warm-up, and
each process warms up once before timing; no repetition is dropped afterwards.
A median regression of 20% or more is an alert, not a verdict.
Usage: uv run --locked python scripts/bench_g01.py --output DIR [--repetitions 7]
"""

from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time

from verify_g01 import without_git_variables

ROOT = Path(__file__).resolve().parents[1]
BASE = "17a2fa43292562ecb925967e9691609735f27844"
ALERT = 20.0
ACTORS = 4
# history label -> confirmed events. Empty plans (WAIT) never complete a run.
HISTORIES = {"short": 19, "long": 700}
POSITIONS = (1, 100, 700)
CONTROL_ROUNDS = 200  # 800 opportunities, so position 700 is still running
# operations per timed sample, chosen so that a sample is not dominated by the clock
INNER = {19: 40, 700: 2, 1: 40, 100: 10}


def scenario() -> dict:
    return json.loads((ROOT / "fixtures/p0.json").read_text(encoding="utf-8"))


def rounds_for(events: int) -> int:
    return -(-events // ACTORS)


# ----- worker side: imports evo from the PYTHONPATH chosen by the parent -----


def timed(operation, inner: int, prepare=lambda: None) -> float:
    """Seconds per operation; `prepare` runs outside the clock."""
    operation(prepare())  # warm-up, discarded
    total = 0.0
    for _ in range(inner):
        argument = prepare()
        start = time.perf_counter()
        operation(argument)
        total += time.perf_counter() - start
    return total / inner


def measure(spec: dict) -> float:
    import evo.ledger
    import evo.scheduler

    expected = Path(spec["source"]).resolve()
    if not Path(evo.ledger.__file__).resolve().is_relative_to(expected):
        raise SystemExit("wrong code under measurement")
    case, events, data = spec["case"], spec["events"], Path(spec["data"])
    inner, scratch = INNER[events], Path(spec["scratch"])

    def fresh(name: str):
        def prepare() -> Path:
            target = scratch / "work.db"
            shutil.copyfile(data / name, target)
            return target

        return prepare

    if case == "run_scripted":
        rounds = rounds_for(events)
        return timed(
            lambda _: evo.scheduler.run_scripted(scenario(), {}, 42, rounds, events), inner
        )
    if case == "replay":
        document = json.loads((data / f"run-{events}.json").read_text(encoding="utf-8"))
        return timed(lambda _: evo.scheduler.replay(document), inner)
    if case == "ledger_load":
        with evo.ledger.Ledger(data / f"ledger-{events}.db") as ledger:
            return timed(lambda _: ledger.load("r"), inner)
    if case == "ledger_append":
        document = json.loads((data / f"run-{events}.json").read_text(encoding="utf-8"))
        event, state = document["events"][-1], document["final_state"]

        def append(path: Path) -> None:
            ledger.append("r", event, state)

        def prepare() -> Path:
            nonlocal ledger
            if ledger is not None:
                ledger.close()
            path = fresh(f"ledger-{events}-minus-one.db")()
            ledger = evo.ledger.Ledger(path)
            return path

        ledger = None
        try:
            return timed(append, inner, prepare)
        finally:
            ledger.close()

    from evo.control import Controller
    from evo.manifest import check_export, parse_export

    if case == "check_export":
        file = data / f"bound-{events}.json"
        return timed(lambda _: check_export(parse_export(file.read_text(encoding="utf-8"))), inner)
    name = {
        "advance": f"running-{events - 1}.db",
        "pause": f"running-{events}.db",
        "resume": f"paused-{events}.db",
        "export": f"cancelled-{events}.db",
    }[case]

    def command(path: Path) -> None:
        if case == "advance":
            event, _ = controller.advance("r", 1)
            if event is None or event["seq"] != events:
                raise SystemExit("advance did not confirm the measured opportunity")
        else:
            getattr(controller, case)("r")

    def prepare() -> Path:
        nonlocal controller
        if controller is not None:
            controller.close()
        path = fresh(name)()
        controller = Controller(path)
        return path

    controller = None
    try:
        return timed(command, inner, prepare)
    finally:
        controller.close()


def build_base_inputs(spec: dict) -> None:
    """Run documents and ledgers, made once by the base code for both sides."""
    from evo.domain import step
    from evo.ledger import Ledger
    from evo.scheduler import run_scripted

    data = Path(spec["data"])
    for events in HISTORIES.values():
        run = run_scripted(scenario(), {}, 42, rounds_for(events), events)
        (data / f"run-{events}.json").write_text(json.dumps(run), encoding="utf-8")
        path = data / f"ledger-{events}.db"
        with Ledger(path) as ledger:
            state = ledger.create("r", scenario())
            for number, event in enumerate(run["events"], 1):
                if number == events:
                    shutil.copyfile(path, data / f"ledger-{events}-minus-one.db")
                state, _ = step(state, event["actor_id"], event["action"])
                ledger.append("r", event, state)


def build_control_inputs(spec: dict) -> None:
    from evo.control import Controller

    data = Path(spec["data"])
    path = data / "growing.db"
    with Controller(path, create=True) as controller:
        controller.start("r", scenario(), {}, 42, CONTROL_ROUNDS)
        position = 0
        for events in POSITIONS:
            for target in (events - 1, events):
                while position < target:
                    controller.advance("r", 1)
                    position += 1
                shutil.copyfile(path, data / f"running-{target}.db")
            for kind, action in (("paused", "pause"), ("cancelled", "cancel")):
                copy = data / f"{kind}-{events}.db"
                shutil.copyfile(path, copy)
                with Controller(copy) as other:
                    getattr(other, action)("r")
            with Controller(data / f"cancelled-{events}.db") as other:
                bound = other.export_bound("r")
            (data / f"bound-{events}.json").write_text(json.dumps(bound), encoding="utf-8")


# ----- parent side -----


def call(source: Path, argument: str, spec: dict) -> str:
    env = {**os.environ, "PYTHONPATH": str(source), "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), argument, json.dumps(spec)],
        env=env,
        text=True,
        capture_output=True,
        timeout=900,
    )
    if result.returncode != 0:
        raise RuntimeError(f"{spec}: {result.stderr[-1500:]}")
    return result.stdout


def summary(samples: list[float]) -> dict:
    quartiles = statistics.quantiles(samples, n=4, method="inclusive")
    return {
        "median_ms": round(1000 * statistics.median(samples), 4),
        "min_ms": round(1000 * min(samples), 4),
        "max_ms": round(1000 * max(samples), 4),
        "iqr_ms": round(1000 * (quartiles[2] - quartiles[0]), 4),
        "samples_ms": [round(1000 * value, 4) for value in samples],
    }


def hardware() -> dict:
    def field(path: str, key: str) -> str:
        try:
            for line in Path(path).read_text(encoding="utf-8").splitlines():
                if line.startswith(key):
                    return line.split(":", 1)[1].strip()
        except OSError:
            pass
        return "unknown"

    return {
        "cpu": field("/proc/cpuinfo", "model name"),
        "logical_cpus": os.cpu_count(),
        "memory": field("/proc/meminfo", "MemTotal"),
        "system": platform.platform(),
        "python": sys.version,
        "sqlite": sqlite3.sqlite_version,
    }


def extract(commit: str, target: Path) -> None:
    command, env = ["git", "archive", commit, "src"], without_git_variables()
    archive = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(target, filter="data")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=7)
    args = parser.parse_args()
    if args.repetitions < 5:
        parser.error("at least 5 repetitions")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    git = ["git", "rev-parse", "HEAD"]
    env = without_git_variables()
    commit = subprocess.run(git, cwd=ROOT, env=env, text=True, capture_output=True, check=True)

    with tempfile.TemporaryDirectory(prefix="evo-bench-") as temp:
        folder = Path(temp)
        data, scratch = folder / "data", folder / "scratch"
        data.mkdir()
        scratch.mkdir()
        extract(BASE, folder / "base")
        extract("HEAD", folder / "candidate")
        sources = {name: folder / name / "src" for name in ("base", "candidate")}
        call(sources["base"], "--build-base", {"data": str(data)})
        call(sources["candidate"], "--build-control", {"data": str(data)})

        paired = [
            (case, label, events)
            for case in ("run_scripted", "replay", "ledger_append", "ledger_load")
            for label, events in HISTORIES.items()
        ]
        alone = [
            (case, str(position), position)
            for case in ("advance", "pause", "resume", "export", "check_export")
            for position in POSITIONS
        ]
        samples: dict = {}
        for repetition in range(args.repetitions + 1):  # round 0 is warm-up
            for case, label, events in paired + alone:
                sides = ["base", "candidate"] if (case, label, events) in paired else ["candidate"]
                if repetition % 2:
                    sides.reverse()
                for side in sides:
                    spec = {
                        "case": case,
                        "events": events,
                        "data": str(data),
                        "scratch": str(scratch),
                        "source": str(sources[side]),
                    }
                    value = json.loads(call(sources[side], "--worker", spec))["seconds"]
                    if repetition:
                        samples.setdefault((case, label, side), []).append(value)
            print(f"round {repetition}/{args.repetitions}", flush=True)

    comparisons, baselines = [], []
    for case, label, events in paired:
        base, candidate = (summary(samples[case, label, s]) for s in ("base", "candidate"))
        change = 100 * (candidate["median_ms"] / base["median_ms"] - 1)
        comparisons.append(
            {
                "case": case,
                "history": label,
                "events": events,
                "base": base,
                "candidate": candidate,
                "median_change_percent": round(change, 1),
                "alert": change >= ALERT,
            }
        )
    for case, label, events in alone:
        baselines.append(
            {"case": case, "position": events, **summary(samples[case, label, "candidate"])}
        )
    report = {
        "base": BASE,
        "candidate": commit.stdout.strip(),
        "repetitions": args.repetitions,
        "warm_up": "one discarded round plus one discarded call per process",
        "alert_threshold_percent": ALERT,
        "hardware": hardware(),
        "paired": comparisons,
        "baseline_without_counterpart": baselines,
        "alerts": [f"{c['case']}/{c['history']}" for c in comparisons if c["alert"]],
    }
    (out / "benchmark.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for c in comparisons:
        print(
            f"{c['case']:14} {c['history']:5} base {c['base']['median_ms']:10.3f} ms"
            f"  candidate {c['candidate']['median_ms']:10.3f} ms"
            f"  {c['median_change_percent']:+6.1f}%{'  ALERT' if c['alert'] else ''}"
        )
    for b in baselines:
        print(f"{b['case']:14} at {b['position']:4} {b['median_ms']:10.3f} ms")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        print(json.dumps({"seconds": measure(json.loads(sys.argv[2]))}))
    elif sys.argv[1:2] == ["--build-base"]:
        build_base_inputs(json.loads(sys.argv[2]))
    elif sys.argv[1:2] == ["--build-control"]:
        build_control_inputs(json.loads(sys.argv[2]))
    else:
        raise SystemExit(main())
