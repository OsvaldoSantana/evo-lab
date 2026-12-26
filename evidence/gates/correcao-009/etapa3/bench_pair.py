"""Paired benchmark of the round checkpoint: base 9af46a2 against the candidate.

Two checkouts, each building its own databases with its own code (the base
cannot operate a checkpointed record). One worker process per side and per
round, order alternated, the first round discarded. Empty plans (WAIT) never
complete a run; four actors, so event N closes a round when N is a multiple of
4: N = 100 and 700 close, N + 1 does not.

Usage: python bench_pair.py --base DIR --candidate DIR --output DIR [--repetitions 7]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import resource
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time

SIZES = (100, 700)
INNER = {100: 9, 700: 5}  # samples per case inside one worker; its median is kept
WARM_LIMIT, LIMIT = 20.0, 35.0
PLANS: dict = {}


# ----- worker side: evo comes from the PYTHONPATH of the checkout under test -----


def checkout_guard(source: str) -> None:
    import evo

    if not Path(evo.__file__).resolve().is_relative_to(Path(source).resolve()):
        raise SystemExit("wrong code under measurement")


def scenario(source: str) -> dict:
    return json.loads((Path(source) / "fixtures/p0.json").read_text(encoding="utf-8"))


def build(spec: dict) -> dict:
    """Databases at positions N-1 and N, made once per side."""
    from evo.control import Controller

    data = Path(spec["data"])
    database = data / "work.db"
    sizes = {}
    with Controller(database, create=True) as controller:
        controller.start("r", scenario(spec["source"]), PLANS, 42, 200)
        for position in range(1, max(SIZES) + 1):
            controller.advance("r", 1)
            for size in SIZES:
                if position in (size - 1, size):
                    shutil.copyfile(database, data / f"at-{position}.db")
                    if position == size:
                        sizes[str(size)] = database.stat().st_size
    return sizes


def measure(spec: dict) -> dict:
    """Milliseconds: the median of this process's samples for every case."""
    from evo.control import Controller

    data, scratch = Path(spec["data"]), Path(spec["scratch"]) / "sample.db"
    results: dict = {}

    def sample(size: int, position: int, warm: bool, operation: str) -> float:
        shutil.copyfile(data / f"at-{position}.db", scratch)
        with Controller(scratch) as controller:
            if warm:
                controller.status("r")
            start = time.perf_counter()
            if operation == "advance":
                event, _ = controller.advance("r", 1)
            else:
                event = controller.status("r")
            elapsed = time.perf_counter() - start
        if event is None:
            raise SystemExit("the measured opportunity was not confirmed")
        return 1000 * elapsed

    cases = {
        "advance_closing": lambda size: (size - 1, "advance"),
        "advance_open": lambda size: (size, "advance"),
        "status": lambda size: (size, "status"),
    }
    for size in SIZES:
        for name, choose in cases.items():
            position, operation = choose(size)
            for warm in (False, True):
                sample(size, position, warm, operation)  # warm-up of this process
                values = [sample(size, position, warm, operation) for _ in range(INNER[size])]
                label = f"{name}_{size}_{'warm' if warm else 'cold'}"
                results[label] = statistics.median(values)
    return results


def memory(spec: dict) -> int:
    """Peak resident memory (KiB) of a fresh process doing one status."""
    from evo.control import Controller

    scratch = Path(spec["scratch"]) / "memory.db"
    shutil.copyfile(Path(spec["data"]) / f"at-{spec['size']}.db", scratch)
    with Controller(scratch) as controller:
        controller.status("r")
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


# ----- parent side -----


def environment(source: str) -> dict:
    return {**os.environ, "PYTHONPATH": str(Path(source) / "src"), "PYTHONHASHSEED": "0"}


def worker(mode: str, spec: dict):
    result = subprocess.run(
        [sys.executable, __file__, "--worker", mode, json.dumps(spec)],
        env=environment(spec["source"]),
        cwd=spec["source"],
        text=True,
        capture_output=True,
        timeout=900,
    )
    if result.returncode != 0:
        raise SystemExit(f"worker {mode} failed: {result.stderr[-2000:]}")
    return json.loads(result.stdout)


DEMOS = {
    "demo_database": (),
    "demo_database_100": ("--rounds", "25"),
    "demo_database_700": ("--rounds", "175"),
}


def demo(source: str, scratch: Path, name: str) -> tuple[float, int]:
    """Milliseconds and database bytes of one whole `demo --database` process."""
    database = scratch / "demo.db"
    database.unlink(missing_ok=True)
    options = list(DEMOS[name])
    if options:
        plans = scratch / "empty.json"
        plans.write_text("{}", encoding="utf-8")
        options += ["--plans", str(plans)]
    command = [sys.executable, "-m", "evo", "demo", "--database", str(database), *options]
    start = time.perf_counter()
    result = subprocess.run(
        command, cwd=source, env=environment(source), text=True, capture_output=True, timeout=900
    )
    elapsed = time.perf_counter() - start
    if result.returncode != 0:
        raise SystemExit(f"demo failed: {result.stderr[-2000:]}")
    return 1000 * elapsed, database.stat().st_size


def commit(source: str) -> str:
    command = ["git", "-C", source, "rev-parse", "HEAD"]
    return subprocess.run(command, text=True, capture_output=True, check=True).stdout.strip()


def describe(values: list[float]) -> dict:
    quartiles = statistics.quantiles(values, n=4)
    return {
        "median": round(statistics.median(values), 3),
        "min": round(min(values), 3),
        "max": round(max(values), 3),
        "iqr": round(quartiles[2] - quartiles[0], 3),
        "samples": [round(value, 3) for value in values],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=7)
    args = parser.parse_args()
    if args.repetitions < 5:
        parser.error("at least 5 repetitions")
    sides = {
        "base": str(Path(args.base).resolve()),
        "candidate": str(Path(args.candidate).resolve()),
    }
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    load_before = os.getloadavg()

    with tempfile.TemporaryDirectory() as temp:
        specs, sizes = {}, {}
        for side, source in sides.items():
            data, scratch = Path(temp) / side / "data", Path(temp) / side / "scratch"
            data.mkdir(parents=True)
            scratch.mkdir()
            specs[side] = {"source": source, "data": str(data), "scratch": str(scratch)}
            sizes[side] = worker("build", specs[side])

        samples: dict = {side: {} for side in sides}
        demo_sizes: dict = {side: {} for side in sides}
        for round_no in range(args.repetitions + 1):  # round 0 is discarded
            order = list(sides) if round_no % 2 == 0 else list(sides)[::-1]
            measured = {}
            for side in order:
                measured[side] = worker("measure", specs[side])
            for name in DEMOS:
                for side in order:
                    elapsed, size = demo(sides[side], Path(specs[side]["scratch"]), name)
                    measured[side][name] = elapsed
                    demo_sizes[side][name] = size
            if round_no:
                for side in sides:
                    for case, value in measured[side].items():
                        samples[side].setdefault(case, []).append(value)
            print(f"round {round_no} done", flush=True)

        peaks = {
            side: {
                str(size): worker("memory", {**specs[side], "size": size}) for size in SIZES
            }
            for side in sides
        }

    cases = {}
    for case in samples["base"]:
        base, candidate = (describe(samples[side][case]) for side in ("base", "candidate"))
        delta = round(100 * (candidate["median"] / base["median"] - 1), 1)
        limit = WARM_LIMIT if case.endswith("_warm") else LIMIT
        cases[case] = {
            "base_ms": base,
            "candidate_ms": candidate,
            "delta_percent": delta,
            "limit_percent": limit,
            "over_limit": delta > limit,
        }
    report = {
        "base": commit(sides["base"]),
        "candidate": commit(sides["candidate"]),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "cpus": os.cpu_count(),
        "load_average_before": [round(value, 2) for value in load_before],
        "repetitions": args.repetitions,
        "cases": cases,
        "database_bytes": {"controlled": sizes, "demo": demo_sizes},
        "peak_rss_kib_of_one_status": peaks,
    }
    (out / "bench-pair.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{'case':34}{'base ms':>10}{'cand ms':>10}{'delta':>9}  limit")
    for case, record in cases.items():
        flag = "  OVER" if record["over_limit"] else ""
        print(
            f"{case:34}{record['base_ms']['median']:10.3f}"
            f"{record['candidate_ms']['median']:10.3f}{record['delta_percent']:+8.1f}%"
            f"{record['limit_percent']:6.0f}%{flag}"
        )
    print("database bytes", report["database_bytes"])
    print("peak rss KiB", peaks)
    return 1 if any(record["over_limit"] for record in cases.values()) else 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        mode, spec = sys.argv[2], json.loads(sys.argv[3])
        checkout_guard(spec["source"])
        print(json.dumps({"build": build, "measure": measure, "memory": memory}[mode](spec)))
    else:
        raise SystemExit(main())
