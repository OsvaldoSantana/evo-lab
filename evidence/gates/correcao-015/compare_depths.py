"""What each command accepts, by depth of an action: base against candidate.

Three parts, for N8 and N5 of EVO-PROMPT-015 and the table of ADR-006. A depth
here is the number of nested lists inside the action's `v`; the action itself
adds one container.

1. N8: at 1, 493, 496, 982 and 990 lists, every invocation the base ends with
   exit 0 must end with exit 0 in the candidate, with the same stdout and the
   same output file. Records written by the base are also operated by both.
2. N5: records that the base `control start` leaves stuck in `running` at 494,
   495, 700 and 982 lists are recovered by the candidate.
3. The deepest action each command of the base accepts, and of the candidate.

Usage: python compare_depths.py --base DIR --candidate DIR
"""

from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

DEPTHS = (1, 493, 496, 982, 990)
STUCK = (494, 495, 700, 982)
CEILING = 1100  # searched between 0 and this
WAIT = {"type": "WAIT"}
FIXTURE = Path(__file__).resolve().parents[3] / "fixtures"


def nested(lists: int) -> object:
    value: object = 0
    for _ in range(lists):
        value = [value] if value != 0 else []
    return {"type": "WAIT", "v": value}


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


class Side:
    def __init__(self, source: str, work: Path) -> None:
        self.source = Path(source).resolve()
        self.work = work
        work.mkdir(parents=True, exist_ok=True)

    def run(self, *args: object, stdin: str = "") -> tuple[int, str, str]:
        result = subprocess.run(
            [sys.executable, "-m", "evo", *map(str, args)],
            cwd=self.source,
            env={**os.environ, "PYTHONPATH": str(self.source / "src")},
            input=stdin,
            text=True,
            capture_output=True,
            timeout=300,
        )
        return result.returncode, result.stdout, result.stderr


class Tally:
    """Invocations the base accepted, and what differed in the candidate."""

    def __init__(self) -> None:
        self.accepted = self.refused = self.newly = 0
        self.differences: list[str] = []

    def compare(self, name: str, base: tuple, candidate: tuple, files: tuple = ()) -> None:
        if base[0] != 0:
            self.refused += 1
            self.newly += candidate[0] == 0
            return
        self.accepted += 1
        if candidate[0] != 0:
            self.differences.append(f"{name}: base exit 0, candidate {candidate[0]} {candidate[2]}")
        elif candidate[1] != base[1]:
            self.differences.append(f"{name}: stdout differs")
        elif files:
            left, right = files
            if left.read_bytes() != right.read_bytes():
                self.differences.append(f"{name}: output file differs")


def write(path: Path, document: object) -> Path:
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def variants(lists: int) -> dict:
    complete = json.loads((FIXTURE / "p0_plans.json").read_text(encoding="utf-8"))
    complete["A04"][1] = nested(lists)
    return {
        "used": ({"A01": [nested(lists)]}, 2),
        "unused": ({"A01": [WAIT, WAIT, nested(lists)]}, 2),
        "complete": (complete, 12),
    }


def both_on_a_copy(
    tally: Tally, name: str, base: Side, candidate: Side, database: Path, *command: str
) -> None:
    """The same command on two copies of one database; outputs must agree."""
    results, files = [], []
    for side in (base, candidate):
        copy = side.work / "copy.db"
        shutil.copyfile(database, copy)
        output = side.work / "copy-out.json"
        output.unlink(missing_ok=True)
        arguments = ["control", command[0], copy, "r"]
        if command[0] == "export":
            arguments += [output, *command[1:]]
        results.append(side.run(*arguments))
        files.append(output)
    exported = tuple(files) if command[0] == "export" else ()
    tally.compare(name, results[0], results[1], exported)


def depth_of_each_command(base: Side, candidate: Side, lists: int, tally: Tally) -> None:
    for variant, (plans, rounds) in variants(lists).items():
        runs = {}
        for side in (base, candidate):
            folder = side.work / f"{variant}-{lists}"
            folder.mkdir()
            file = write(folder / "plans.json", plans)
            options = ["--plans", file, "--rounds", rounds]
            record = {"folder": folder}
            record["demo"] = side.run("demo", *options)
            record["demo --output"] = side.run("demo", *options, "--output", folder / "o.json")
            record["demo --database"] = side.run(
                "demo",
                *options,
                "--database",
                folder / "d.db",
                "--run-id",
                "r",
                "--output",
                folder / "p.json",
            )
            record["control start"] = side.run("control", "start", folder / "c.db", "r", *options)
            record["control status"] = side.run("control", "status", folder / "c.db", "r")
            for name, extra, output in (
                ("control export", [], "e.json"),
                ("control export --with-manifest", ["--with-manifest"], "b.json"),
            ):
                record[name] = side.run(
                    "control", "export", folder / "c.db", "r", folder / output, *extra
                )
            record["control check-export"] = side.run("control", "check-export", folder / "b.json")
            record["replay"] = side.run("replay", folder / "p.json")
            record["ledger-check"] = side.run(
                "ledger-check", folder / "d.db", "r", folder / "p.json"
            )
            side.run("control", "start", folder / "s.db", "r", *options, "--step", stdin="\n\n\n")
            runs[side] = record
        label = f"{variant} {lists}"
        outputs = {
            "demo --output": "o.json",
            "demo --database": "p.json",
            "control export": "e.json",
            "control export --with-manifest": "b.json",
        }
        started = runs[base]["control start"][0] == 0
        for command in (c for c in runs[base] if c != "folder"):
            # A start the base could not finish leaves another record: compared below.
            if not started and command.startswith("control ") and command != "control start":
                continue
            files = ()
            if command in outputs:
                files = tuple(runs[s]["folder"] / outputs[command] for s in (base, candidate))
            tally.compare(
                f"{label}: {command}", runs[base][command], runs[candidate][command], files
            )
        # The record the base left after three turns, or stuck at the start.
        left = runs[base]["folder"] / "s.db"
        if not left.exists():
            continue
        for command in (("status",), ("pause",), ("cancel",)):
            both_on_a_copy(
                tally, f"{label}: base record, {command[0]}", base, candidate, left, *command
            )
        paused = base.work / "paused.db"
        shutil.copyfile(left, paused)
        if base.run("control", "pause", paused, "r")[0] == 0:
            both_on_a_copy(
                tally, f"{label}: base record, resume", base, candidate, paused, "resume"
            )
        cancelled = base.work / "cancelled.db"
        shutil.copyfile(left, cancelled)
        if base.run("control", "cancel", cancelled, "r")[0] == 0:
            for command in (("export",), ("export", "--with-manifest")):
                both_on_a_copy(
                    tally, f"{label}: base record, export", base, candidate, cancelled, *command
                )


def stuck_records(base: Side, candidate: Side) -> list[str]:
    lines = []
    for lists in STUCK:
        folder = base.work / f"stuck-{lists}"
        folder.mkdir()
        plans = write(folder / "plans.json", {"A01": [nested(lists)]})
        database = folder / "c.db"
        started = base.run("control", "start", database, "r", "--plans", plans, "--rounds", 2)
        base_status = base.run("control", "status", database, "r")[0]
        before = database.read_bytes()
        code, out, _ = candidate.run("control", "status", database, "r")
        status = json.loads(out) if code == 0 else {}
        untouched = database.read_bytes() == before
        codes = [
            candidate.run("control", "pause", database, "r")[0],
            candidate.run("control", "resume", database, "r")[0],
            candidate.run("control", "export", database, "r", folder / "e.json")[0],
        ]
        lines.append(
            f"{lists:4} lists | base start exit {started[0]}, base status exit {base_status} | "
            f"candidate status exit {code} ({status.get('status')}, position "
            f"{status.get('position')}), bytes unchanged {untouched} | "
            f"pause, resume, export exit {codes}"
        )
    return lines


# ----- deepest accepted -----


def plant(database: Path, plans: dict, action: object) -> None:
    """Put a deep action into a shallow controlled record, without the code under test."""
    with closing(sqlite3.connect(database)) as db:
        contract, text, status, epoch, position, scenario = db.execute(
            "SELECT contract,manifest,status,epoch,position,scenario"
            " FROM controls JOIN runs USING (run_id)"
        ).fetchone()
        manifest = {**json.loads(text), "plans": plans}
        sealed = {
            "contract": contract,
            "run_id": "r",
            "scenario": json.loads(scenario),
            "manifest": manifest,
            "status": status,
            "epoch": epoch,
            "position": position,
        }
        db.execute(
            "UPDATE controls SET manifest=?, control_hash=?",
            (canonical(manifest), digest(sealed)),
        )
        for seq, data in db.execute("SELECT seq,event FROM events").fetchall():
            event = json.loads(data)
            if event["actor_id"] == "A01" and event["round"] == 1:
                event["action"] = action
                db.execute("UPDATE events SET event=? WHERE seq=?", (canonical(event), seq))
        db.commit()


def accepts(side: Side, command: str, lists: int, folder: Path) -> bool:
    deep = nested(lists)
    plans = {"A01": [deep]}
    if command.endswith("(unused)"):
        plans = {"A01": [WAIT, WAIT, deep]}
        command = command[: -len(" (unused)")]
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    file = write(folder / "plans.json", plans)
    options = ["--plans", file, "--rounds", 2]
    if command == "demo":
        return side.run("demo", *options)[0] == 0
    if command == "demo --output":
        return side.run("demo", *options, "--output", folder / "o.json")[0] == 0
    if command == "demo --database":
        return side.run("demo", *options, "--database", folder / "d.db")[0] == 0
    if command == "control start":
        return side.run("control", "start", folder / "c.db", "r", *options)[0] == 0
    # Rejected like the deep action, so only the content of the recorded action changes.
    empty = write(folder / "shallow.json", {"A01": [nested(1)]})
    shallow = ["--plans", empty, "--rounds", 2]
    database = folder / "r.db"
    if command in ("replay", "ledger-check", "control check-export"):
        side.run("control", "start", database, "r", *shallow)
        side.run("control", "export", database, "r", folder / "b.json", "--with-manifest")
        envelope = json.loads((folder / "b.json").read_text(encoding="utf-8"))
        run = envelope["run"]
        next(e for e in run["events"] if e["actor_id"] == "A01")["action"] = deep
        if command == "replay":
            return side.run("replay", write(folder / "v1.json", run))[0] == 0
        if command == "control check-export":
            envelope["manifest"]["plans"] = plans
            envelope["manifest_hash"] = digest(
                {
                    "contract": envelope["contract"],
                    "run_id": envelope["run_id"],
                    "scenario": run["scenario"],
                    "manifest": envelope["manifest"],
                }
            )
            return side.run("control", "check-export", write(folder / "c.json", envelope))[0] == 0
        plant(database, plans, deep)
        return side.run("ledger-check", database, "r", write(folder / "v1.json", run))[0] == 0
    # Operator commands, on a record that already holds the action as a confirmed event.
    action = command.split()[1]
    if action in ("pause", "cancel", "resume"):
        side.run("control", "start", database, "r", *shallow, "--step", stdin="\n\n\n\n\n")
        if action == "resume":
            side.run("control", "pause", database, "r")
    else:
        side.run("control", "start", database, "r", *shallow)
    plant(database, plans, deep)
    arguments = ["control", action, database, "r"]
    if action == "export":
        arguments.append(folder / "e.json")
        if command.endswith("--with-manifest"):
            arguments.append("--with-manifest")
    return side.run(*arguments)[0] == 0


COMMANDS = (
    "demo",
    "demo --output",
    "demo --database",
    "control start",
    "demo (unused)",
    "demo --database (unused)",
    "control start (unused)",
    "control status",
    "control pause",
    "control resume",
    "control cancel",
    "control export",
    "control export --with-manifest",
    "control check-export",
    "replay",
    "ledger-check",
)


def deepest(side: Side, command: str) -> int:
    """Largest number of lists accepted, assuming acceptance is monotonic."""
    low, high = 0, CEILING
    while high - low > 1:
        middle = (low + high) // 2
        if accepts(side, command, middle, side.work / "deepest"):
            low = middle
        else:
            high = middle
    return low


def commit(source: Path) -> str:
    command = ["git", "-C", str(source), "rev-parse", "--short", "HEAD"]
    return subprocess.run(command, text=True, capture_output=True, check=True).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--candidate", required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        base = Side(args.base, Path(temp) / "base")
        candidate = Side(args.candidate, Path(temp) / "candidate")
        print(f"base {commit(base.source)} | candidate {commit(candidate.source)}")
        print(f"Python {sys.version.split()[0]}; depths are nested lists inside v")
        print("\n== N8: nothing the base accepted is refused or changed ==")
        tally = Tally()
        for lists in DEPTHS:
            depth_of_each_command(base, candidate, lists, tally)
        print(
            f"base exit 0: {tally.accepted} invocations; candidate differs in "
            f"{len(tally.differences)}. base refused: {tally.refused}, of which the "
            f"candidate accepts {tally.newly}."
        )
        for difference in tally.differences:
            print("DIFFERENCE", difference[:200])
        print("\n== N5: records the base leaves stuck ==")
        for line in stuck_records(base, candidate):
            print(line)
        print("\n== Deepest accepted (nested lists inside v) ==")
        print(f"{'command':34}{'base':>6}{'candidate':>11}")
        limits = {}
        for command in COMMANDS:
            limits[command] = (deepest(base, command), deepest(candidate, command))
            print(f"{command:34}{limits[command][0]:6}{limits[command][1]:11}", flush=True)
    lowered = [name for name, (old, new) in limits.items() if new < old]
    print("\ncommands where the candidate accepts less than the base:", lowered or "none")
    return 1 if tally.differences or lowered else 0


if __name__ == "__main__":
    raise SystemExit(main())
