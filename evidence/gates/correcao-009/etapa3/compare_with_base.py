"""T8, T11 and T12 of EVO-PROMPT-009-A: the candidate against the code of 9af46a2.

The test suite runs in copies without Git, so it builds a previous record by
SQL. Here the previous code itself writes it, from a checkout of the base.
Only real CLI processes and SQLite files are compared.

Usage: python compare_with_base.py --base DIR --candidate DIR
"""

from __future__ import annotations

import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f" ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def process(source: Path, *args: object, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, *map(str, args)],
        cwd=source,
        env={**os.environ, "PYTHONPATH": str(source / "src")},
        input=stdin,
        text=True,
        capture_output=True,
        timeout=120,
    )


def evo(source: Path, *args: object) -> subprocess.CompletedProcess:
    return process(source, "-m", "evo", *args)


def query(path: Path, sql: str) -> list:
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql).fetchall()


def records(path: Path) -> list:
    return [
        query(path, "SELECT * FROM runs ORDER BY run_id"),
        query(path, "SELECT * FROM events ORDER BY run_id, seq"),
    ]


def has_table(path: Path) -> bool:
    return bool(query(path, "SELECT 1 FROM sqlite_master WHERE name='checkpoints'"))


PAUSED_AT = """
import json, sys
from evo.control import Controller
S = json.load(open("fixtures/p0.json"))
P = json.load(open("fixtures/p0_plans.json"))
with Controller(sys.argv[1], create=True) as controller:
    claim = controller.start("r", S, P, 42, 12)
    for _ in range(int(sys.argv[2])):
        controller.advance("r", claim["epoch"])
    controller.pause("r")
"""


def demo_is_unchanged(base: Path, candidate: Path, temp: Path) -> None:
    variants = {
        "default": (),
        "stop-after 0": ("--stop-after", 0),
        "stop-after 6": ("--stop-after", 6),
        "stop-after 8": ("--stop-after", 8),
        "stop-after 40": ("--stop-after", 40),
        "rounds 2": ("--rounds", 2),
        "rounds 2 stop-after 8": ("--rounds", 2, "--stop-after", 8),
        "negative seed": ("--seed", -42),
        "large seed": ("--seed", 2**80),
    }
    for number, (name, options) in enumerate(variants.items()):
        sides = {}
        for side, source in (("base", base), ("candidate", candidate)):
            database, output = temp / f"{side}-{number}.db", temp / f"{side}-{number}.json"
            ran = evo(
                source,
                "demo",
                *options,
                "--database",
                database,
                "--run-id",
                "r",
                "--output",
                output,
            )
            checked = evo(source, "ledger-check", database, "r", output)
            sides[side] = (
                ran.returncode, ran.stdout, ran.stderr, output.read_bytes(),
                records(database), checked.returncode, checked.stdout,
            )  # fmt: skip
        ran_fine = sides["candidate"][0] == 0 and sides["candidate"][5] == 0
        check(
            f"T11 demo {name}: stdout, output, runs and events, ledger-check",
            sides["base"] == sides["candidate"] and ran_fine,
        )


def control_is_unchanged(base: Path, candidate: Path, temp: Path) -> None:
    for number, options in enumerate(((), ("--rounds", 2), ("--seed", -42))):
        sides = {}
        for side, source in (("base", base), ("candidate", candidate)):
            database = temp / f"c-{side}-{number}.db"
            started = evo(source, "control", "start", database, "r", *options)
            outputs = [started.returncode, started.stdout]
            outputs.append(evo(source, "control", "status", database, "r").stdout)
            for name, extra in (("v1", ()), ("bound", ("--with-manifest",))):
                target = temp / f"c-{side}-{number}-{name}.json"
                outputs.append(
                    evo(source, "control", "export", database, "r", target, *extra).returncode
                )
                outputs.append(target.read_bytes())
            sides[side] = outputs
        check(
            f"T12 control {' '.join(map(str, options)) or 'default'}: event lines, status, "
            "v1 export, envelope and manifest_hash",
            sides["base"] == sides["candidate"] and sides["candidate"][0] == 0,
        )


def previous_records(base: Path, candidate: Path, temp: Path) -> None:
    original = temp / "previous.db"
    made = process(base, "-c", PAUSED_AT, original, 5)
    check("T8 the base wrote a paused run", made.returncode == 0, made.stderr[-300:])
    contract = "SELECT contract FROM controls WHERE run_id='r'"
    check(
        "T8 it is a previous record without the table",
        query(original, contract) == [("evo-control/1",)] and not has_table(original),
    )

    def copy(name: str) -> Path:
        path = temp / f"{name}.db"
        path.write_bytes(original.read_bytes())
        return path

    reading = copy("reading")
    old = evo(base, "control", "status", reading, "r")
    new = evo(candidate, "control", "status", reading, "r")
    check(
        "T8 status: same output, not one byte changed",
        (old.stdout, new.returncode) == (new.stdout, 0)
        and reading.read_bytes() == original.read_bytes(),
        new.stderr,
    )

    ends = {}
    for side, source in (("base", base), ("candidate", candidate)):
        path = copy(f"resume-{side}")
        ran = evo(source, "control", "resume", path, "r")
        target = temp / f"resume-{side}.json"
        evo(source, "control", "export", path, "r", target)
        before = path.read_bytes()
        status = evo(source, "control", "status", path, "r")
        second = temp / f"resume-{side}-again.json"
        evo(source, "control", "export", path, "r", second)
        check(
            f"T8 {side}: status and export of the finished run change no byte",
            path.read_bytes() == before and status.returncode == 0,
        )
        ends[side] = (ran.returncode, ran.stdout, target.read_bytes(), records(path))
        if side == "candidate":
            check(
                "T8 candidate finished it without creating the table",
                not has_table(path) and query(path, contract) == [("evo-control/1",)],
            )
    check(
        "T8 resume to the end: same lines, export and records as the base",
        ends["base"] == ends["candidate"] and ends["base"][0] == 0,
    )

    cancelled = copy("cancel")
    answer = evo(candidate, "control", "cancel", cancelled, "r")
    paused_again = evo(candidate, "control", "status", cancelled, "r")
    check(
        "T8 cancel works without creating the table",
        answer.returncode == 0
        and '"cancelled"' in paused_again.stdout
        and not has_table(cancelled),
        answer.stderr,
    )

    mixed = copy("mixed")
    evo(candidate, "control", "start", mixed, "new")
    with closing(sqlite3.connect(mixed)) as db:
        db.execute("INSERT INTO checkpoints VALUES ('r', 4, 'h', 's', 'g')")
        db.commit()
    spurious = evo(candidate, "control", "status", mixed, "r")
    check(
        "T8 a row for the previous record is refused",
        (spurious.returncode, spurious.stderr)
        == (2, "EVO: Checkpoints differ from the closed rounds\n"),
        spurious.stderr,
    )

    rollback = temp / "rollback.db"
    evo(candidate, "control", "start", rollback, "r")
    refused = evo(base, "control", "status", rollback, "r")
    target = temp / "rollback.json"
    evo(candidate, "control", "export", rollback, "r", target)
    read = evo(base, "ledger-check", rollback, "r", target)
    check(
        "rollback: the base refuses to operate a checkpointed record",
        (refused.returncode, refused.stderr) == (2, "EVO: Unsupported control contract\n"),
        refused.stderr,
    )
    check(
        "rollback: the base still reads its ledger (ledger-check)",
        read.returncode == 0,
        read.stderr,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    base, candidate = args.base.resolve(), args.candidate.resolve()
    for name, source in (("base", base), ("candidate", candidate)):
        head = subprocess.run(
            ["git", "-C", str(source), "rev-parse", "HEAD"],
            text=True, capture_output=True, check=True,
        ).stdout.strip()  # fmt: skip
        print(f"{name}: {head}")
    with tempfile.TemporaryDirectory() as temp:
        demo_is_unchanged(base, candidate, Path(temp))
        control_is_unchanged(base, candidate, Path(temp))
        previous_records(base, candidate, Path(temp))
    print(f"{'PASS' if not FAILURES else 'FAIL'}: {len(FAILURES)} failures")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
