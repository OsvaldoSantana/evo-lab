"""One nesting limit for every command: contracts/CONTROL_G01.md section 10.

An action of depth 1000 is at the boundary and one of depth 1001 is beyond it.
Depth counts the containers, lists and objects, of the action itself included.
Every value is built and written without recursion in this file, so the tests
do not depend on the stack of the test runner.
"""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import unittest

from control_worker import KILLED
from evo.control import Controller
from evo.domain import initial_state
from evo.ledger import Ledger
from evo.manifest import check_export
from evo.scheduler import replay, run_scripted
from open_files import guarded_folder

ROOT = Path(__file__).resolve().parents[1]
S = json.loads((ROOT / "fixtures/p0.json").read_text(encoding="utf-8"))
P = json.loads((ROOT / "fixtures/p0_plans.json").read_text(encoding="utf-8"))
BOUNDARY, BEYOND = 1000, 1001
SHAPES = ("lists", "objects", "mixed")
TOO_DEEP = "input JSON is nested too deeply"
REFUSED = f"EVO: {TOO_DEEP}\n"
WAIT = {"type": "WAIT"}


def action(depth: int, shape: str = "mixed") -> dict:
    """A proposal of the given depth; the kernel refuses it, and it is recorded."""
    inner: object = None
    for level in range(depth - 1):
        kind = shape if shape != "mixed" else ("lists", "objects")[level % 2]
        if kind == "lists":
            inner = [] if inner is None else [inner]
        else:
            inner = {} if inner is None else {"k": inner}
    return dict(WAIT) if depth == 1 else {"type": "WAIT", "v": inner}


def used(depth: int, shape: str = "mixed") -> dict:
    """The first turn of A01 proposes the deep action."""
    return {"A01": [action(depth, shape)]}


def unused(depth: int, shape: str = "mixed") -> dict:
    """A third round that a run of two rounds never reaches."""
    return {"A01": [dict(WAIT), dict(WAIT), action(depth, shape)]}


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def query(path: Path, sql: str, *values: object) -> list:
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql, values).fetchall()


def plant(path: Path, plans: dict, *, previous: bool = True) -> None:
    """Write other plans into a stopped run, as a record of another version.

    With `previous`, the record is the one `main` leaves: the contract without
    checkpoints and no checkpoint table. The hash is recalculated here.
    """
    with closing(sqlite3.connect(path)) as db:
        contract, text, status, epoch, position, scenario = db.execute(
            "SELECT contract,manifest,status,epoch,position,scenario"
            " FROM controls JOIN runs USING (run_id) WHERE run_id='r'"
        ).fetchone()
        manifest = {**json.loads(text), "plans": plans}
        contract = "evo-control/1" if previous else contract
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
            "UPDATE controls SET contract=?, manifest=?, control_hash=? WHERE run_id='r'",
            (contract, canonical(manifest), digest(sealed)),
        )
        if previous:
            db.execute("DROP TABLE checkpoints")
        db.commit()


class CliCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = guarded_folder(self)

    def write(self, name: str, document: object) -> Path:
        path = self.dir / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def evo(self, *args: object, script: list | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, *(script or ["-m", "evo"]), *map(str, args)],
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
            input="",
            text=True,
            capture_output=True,
            timeout=60,
        )

    def passes(self, *args: object) -> str:
        result = self.evo(*args)
        self.assertEqual(result.returncode, 0, result.stderr[-600:])
        return result.stdout

    def refused(self, *args: object) -> None:
        result = self.evo(*args)
        self.assertEqual((result.returncode, result.stderr[-600:]), (2, REFUSED))
        self.assertEqual(result.stdout, "")

    def paused(self, name: str, plans: Path, rounds: int = 2) -> Path:
        """A run left running by a lost runner, at position zero, then paused."""
        database = self.dir / name
        left = self.evo(
            "control", "start", database, "r", "--plans", plans, "--rounds", rounds, "--step"
        )
        self.assertEqual(left.returncode, 2, left.stderr[-600:])
        self.assertIn("operator input closed", left.stderr)
        self.passes("control", "pause", database, "r")
        return database

    def exports(self, database: Path, name: str) -> tuple[Path, Path]:
        plain, bound = self.dir / f"{name}.json", self.dir / f"{name}-bound.json"
        self.passes("control", "export", database, "r", plain)
        self.passes("control", "export", database, "r", bound, "--with-manifest")
        return plain, bound


class EveryCommand(CliCase):
    """N1 and N2: the same limit in every command, checked before anything is written."""

    def boundary(self, plans: Path) -> None:
        output, stored = self.dir / "demo.json", self.dir / "stored.json"
        database = self.dir / "demo.db"
        self.passes("demo", "--plans", plans, "--rounds", 2)
        self.passes("demo", "--plans", plans, "--rounds", 2, "--output", output)
        self.passes(
            "demo",
            "--plans",
            plans,
            "--rounds",
            2,
            "--database",
            database,
            "--run-id",
            "r",
            "--output",
            stored,
        )
        self.assertEqual(stored.read_bytes(), output.read_bytes())
        self.passes("replay", output)
        self.passes("ledger-check", database, "r", output)
        started = self.dir / "start.db"
        self.passes("control", "start", started, "r", "--plans", plans, "--rounds", 2)
        self.passes("control", "status", started, "r")
        _, bound = self.exports(started, "started")
        self.passes("control", "check-export", bound)
        resumed = self.paused("resumed.db", plans)
        self.passes("control", "status", resumed, "r")
        self.passes("control", "resume", resumed, "r")
        cancelled = self.paused("cancelled.db", plans)
        self.passes("control", "cancel", cancelled, "r")
        _, bound = self.exports(cancelled, "cancelled")
        self.passes("control", "check-export", bound)

    def beyond_demo_and_start(self, plans: Path) -> None:
        database, output = self.dir / "none.db", self.dir / "none.json"
        for name, args in {
            "demo": ("demo", "--plans", plans, "--rounds", 2),
            "output": ("demo", "--plans", plans, "--rounds", 2, "--output", output),
            "database": (
                "demo",
                "--plans",
                plans,
                "--rounds",
                2,
                "--database",
                database,
                "--output",
                output,
            ),
        }.items():
            with self.subTest(command=name):
                self.refused(*args)
                self.assertFalse(database.exists())
                self.assertFalse(output.exists())
        started = self.dir / "refused.db"
        self.refused("control", "start", started, "r", "--plans", plans, "--rounds", 2)
        self.assertEqual(query(started, "SELECT count(*) FROM runs"), [(0,)])
        self.assertEqual(query(started, "SELECT count(*) FROM events"), [(0,)])

    def beyond_record(self, plans: dict) -> None:
        """A stored record past the limit: no command operates it or writes to it."""
        database = self.paused("record.db", self.write("shallow.json", {}))
        plant(database, plans)
        before = database.read_bytes()
        output = self.dir / "record.json"
        for name, args in {
            "status": ("status", database, "r"),
            "pause": ("pause", database, "r"),
            "resume": ("resume", database, "r"),
            "cancel": ("cancel", database, "r"),
            "export": ("export", database, "r", output),
            "export bound": ("export", database, "r", output, "--with-manifest"),
        }.items():
            with self.subTest(command=name):
                self.refused("control", *args)
                self.assertEqual(database.read_bytes(), before)
                self.assertFalse(output.exists())

    def beyond_files(self, plans: dict) -> None:
        """Documents that are coherent in everything but the depth of an action."""
        shallow = self.write("within.json", used(BOUNDARY))
        database, saved = self.dir / "files.db", self.dir / "files.json"
        self.passes(
            "demo",
            "--plans",
            shallow,
            "--rounds",
            2,
            "--database",
            database,
            "--run-id",
            "r",
            "--output",
            saved,
        )
        started = self.dir / "files-control.db"
        self.passes("control", "start", started, "r", "--plans", shallow, "--rounds", 2)
        _, bound = self.exports(started, "files-control")
        # A rejected WAIT leaves no trace in the state, so no hash of the state changes.
        deep = plans["A01"][0]
        document = json.loads(saved.read_text(encoding="utf-8"))
        next(e for e in document["events"] if e["actor_id"] == "A01")["action"] = deep
        altered = self.write("beyond.json", document)
        envelope = json.loads(bound.read_text(encoding="utf-8"))
        envelope["manifest"]["plans"] = plans
        next(e for e in envelope["run"]["events"] if e["actor_id"] == "A01")["action"] = deep
        envelope["manifest_hash"] = digest(
            {
                "contract": envelope["contract"],
                "run_id": envelope["run_id"],
                "scenario": envelope["run"]["scenario"],
                "manifest": envelope["manifest"],
            }
        )
        resealed = self.write("beyond-bound.json", envelope)
        self.refused("replay", altered)
        self.refused("ledger-check", database, "r", altered)
        self.refused("control", "check-export", resealed)

    def apart(self, name: str) -> None:
        """Give one case a folder of its own."""
        self.dir = self.root / name
        self.dir.mkdir()

    def setUp(self) -> None:
        super().setUp()
        self.root = self.dir

    def test_the_boundary_passes_everywhere(self) -> None:
        for shape in SHAPES:
            with self.subTest(shape=shape):
                self.apart(shape)
                self.boundary(self.write("plans.json", used(BOUNDARY, shape)))

    def test_one_beyond_is_refused_everywhere(self) -> None:
        for shape in SHAPES:
            with self.subTest(shape=shape):
                self.apart(shape)
                plans = used(BEYOND, shape)
                self.beyond_demo_and_start(self.write("plans.json", plans))
                self.beyond_record(plans)
                self.beyond_files(plans)

    def test_an_action_the_run_never_uses_counts_too(self) -> None:
        self.apart("within")
        self.boundary(self.write("plans.json", unused(BOUNDARY)))
        self.apart("past")
        plans = unused(BEYOND)
        self.beyond_demo_and_start(self.write("plans.json", plans))
        self.beyond_record(plans)
        # Only the manifest of the envelope carries it; the run itself is within.
        started = self.dir / "within.db"
        shallow = self.write("shallow.json", unused(BOUNDARY))
        self.passes("control", "start", started, "r", "--plans", shallow, "--rounds", 2)
        _, bound = self.exports(started, "within")
        envelope = json.loads(bound.read_text(encoding="utf-8"))
        envelope["manifest"]["plans"] = plans
        envelope["manifest_hash"] = digest(
            {
                "contract": envelope["contract"],
                "run_id": envelope["run_id"],
                "scenario": envelope["run"]["scenario"],
                "manifest": envelope["manifest"],
            }
        )
        self.refused("control", "check-export", self.write("envelope.json", envelope))


class TerminalStates(CliCase):
    """N3: every way a run ends, with a deep action among the confirmed events."""

    def test_complete_limit_and_cancelled(self) -> None:
        complete = deepcopy(P)
        complete["A04"][1] = action(BOUNDARY)  # a WAIT in the fixture: same course
        cases = {
            "complete": (complete, 12),
            "limit": (used(BOUNDARY), 2),
            "cancelled": (used(BOUNDARY), 2),
        }
        for reason, (plans, rounds) in cases.items():
            with self.subTest(reason):
                file = self.write(f"{reason}-plans.json", plans)
                database = self.dir / f"{reason}.db"
                if reason == "cancelled":  # after the deep events: demo cancels there
                    self.passes(
                        "demo",
                        "--plans",
                        file,
                        "--rounds",
                        rounds,
                        "--stop-after",
                        6,
                        "--database",
                        database,
                        "--run-id",
                        "r",
                    )
                else:
                    self.passes(
                        "control", "start", database, "r", "--plans", file, "--rounds", rounds
                    )
                status = json.loads(self.passes("control", "status", database, "r"))
                self.assertEqual(status["status"], reason)
                plain, bound = self.exports(database, reason)
                self.passes("control", "check-export", bound)
                self.passes("replay", plain)
                self.passes("ledger-check", database, "r", plain)


class RealDeath(CliCase):
    """N4: the process that runs a boundary run dies, and the run is not lost."""

    def test_death_and_recovery(self) -> None:
        plans = self.write(
            "plans.json", {"A01": [action(BOUNDARY)], "A03": [dict(WAIT), action(BOUNDARY)]}
        )
        continuous = self.dir / "continuous.db"
        self.passes("control", "start", continuous, "r", "--plans", plans, "--rounds", 7)
        reference = self.dir / "continuous.json"
        self.passes("control", "export", continuous, "r", reference)
        worker = [str(ROOT / "tests/demo_worker.py")]
        runners = {
            "demo": ("demo", "--plans", plans, "--rounds", 7, "--run-id", "r", "--database"),
            "start": ("control", "start"),
        }
        for runner, arguments in runners.items():
            for kept in (0, 1, 4, 7, 23):
                with self.subTest(runner=runner, events=kept):
                    database = self.dir / f"{runner}-{kept}.db"
                    command = (
                        (*arguments, database)
                        if runner == "demo"
                        else (*arguments, database, "r", "--plans", plans, "--rounds", 7)
                    )
                    died = self.evo(database, "die", kept, "--", *command, script=worker)
                    self.assertEqual(died.returncode, KILLED, died.stderr[-600:])
                    status = json.loads(self.passes("control", "status", database, "r"))
                    self.assertEqual((status["status"], status["position"]), ("running", kept))
                    copy = self.dir / f"{runner}-{kept}-copy.db"
                    shutil.copyfile(database, copy)
                    self.passes("control", "cancel", copy, "r")
                    self.passes("control", "export", copy, "r", self.dir / f"{copy.stem}.json")
                    self.passes("control", "pause", database, "r")
                    self.passes("control", "resume", database, "r")
                    exported = self.dir / f"{runner}-{kept}.json"
                    self.passes("control", "export", database, "r", exported)
                    self.assertEqual(exported.read_bytes(), reference.read_bytes())


class RecordOfAnEarlierVersion(CliCase):
    """N5: `main` leaves a run it cannot execute in `running`; it is operable again."""

    def test_the_stuck_record_recovers(self) -> None:
        for name, plans in (("used", used(BOUNDARY)), ("unused", unused(BOUNDARY))):
            with self.subTest(name):
                database = self.dir / f"{name}.db"
                with closing(Controller(database, create=True)) as controller:
                    controller.start("r", S, {}, 42, 2)
                plant(database, plans)
                before = database.read_bytes()
                status = json.loads(self.passes("control", "status", database, "r"))
                self.assertEqual((status["status"], status["position"]), ("running", 0))
                self.assertEqual(database.read_bytes(), before)
                self.passes("control", "pause", database, "r")
                self.passes("control", "resume", database, "r")
                self.passes("control", "export", database, "r", self.dir / f"{name}.json")


class SmallStack(CliCase):
    """N6: nothing on the way of `demo` recurses in Python with the depth of the input."""

    def test_demo_at_the_boundary_with_a_recursion_limit_of_100(self) -> None:
        script = (
            "import sys\n"
            "from evo.__main__ import main\n"
            "sys.setrecursionlimit(100)\n"
            "sys.argv = ['evo', *sys.argv[1:]]\n"
            "raise SystemExit(main())\n"
        )
        for shape in SHAPES:
            with self.subTest(shape=shape):
                plans = self.write(f"{shape}.json", used(BOUNDARY, shape))
                result = self.evo(
                    "demo",
                    "--plans",
                    plans,
                    "--database",
                    self.dir / f"{shape}.db",
                    "--output",
                    self.dir / f"{shape}-run.json",
                    script=["-c", script],
                )
                self.assertEqual(result.returncode, 0, result.stderr[-600:])


class Library(unittest.TestCase):
    """The limit holds for `run_scripted`, `Ledger` and `Controller` too."""

    def setUp(self) -> None:
        self.dir = guarded_folder(self)

    def too_deep(self):
        return self.assertRaisesRegex(ValueError, f"^{TOO_DEEP}$")

    def test_run_scripted_and_replay(self) -> None:
        run = run_scripted(S, used(BOUNDARY), 42, 2)
        replay(run)
        self.assertEqual(canonical(run["events"][3]["action"]), canonical(action(BOUNDARY)))
        for plans in (used(BEYOND), unused(BEYOND)):
            with self.too_deep():
                run_scripted(S, plans, 42, 2)
        altered = dict(run, events=[dict(event) for event in run["events"]])
        altered["events"][3]["action"] = action(BEYOND)
        with self.too_deep():
            replay(altered)

    def test_the_ledger_takes_the_boundary_and_no_more(self) -> None:
        database = self.dir / "ledger.db"
        run = run_scripted(S, used(BOUNDARY), 42, 2)
        with closing(Ledger(database)) as ledger:
            ledger.create("r", S)
            state = initial_state(S)
            for event in run["events"][:3]:
                ledger.append("r", event, state)  # waits: the state does not change
            deep = dict(run["events"][3], action=action(BEYOND))
            before = database.read_bytes()
            with self.too_deep():
                ledger.append("r", deep, state)
            self.assertEqual(database.read_bytes(), before)
            ledger.append("r", run["events"][3], state)
            self.assertEqual(len(ledger.load("r")["events"]), 4)

    def test_controller_and_check_export(self) -> None:
        database = self.dir / "control.db"
        with closing(Controller(database, create=True)) as controller:
            for plans in (used(BEYOND), unused(BEYOND)):
                with self.too_deep():
                    controller.start("r", S, plans, 42, 2)
            self.assertEqual(query(database, "SELECT count(*) FROM runs"), [(0,)])
            controller.run(controller.start("r", S, unused(BOUNDARY), 42, 2))
            envelope = controller.export_bound("r")
        self.assertTrue(check_export(envelope)["verified"])
        altered = {**envelope, "manifest": {**envelope["manifest"], "plans": unused(BEYOND)}}
        with self.too_deep():
            check_export(altered)


if __name__ == "__main__":
    unittest.main()
