"""Checkpoints seen from real processes: concurrent starts, abrupt death and demo.

contracts/CONTROL_G01.md sections 9.2 and 9.3.
"""

from __future__ import annotations

from contextlib import closing, redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

from control_worker import KILLED
from evo.__main__ import main as cli
from evo.control import Controller
from evo.ledger import Ledger
from evo.scheduler import run_scripted
from open_files import guarded_folder

ROOT = Path(__file__).resolve().parents[1]
S = json.loads((ROOT / "fixtures/p0.json").read_text(encoding="utf-8"))
P = json.loads((ROOT / "fixtures/p0_plans.json").read_text(encoding="utf-8"))


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def query(path: Path, sql: str, *values: object) -> list:
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql, values).fetchall()


def execute(path: Path, sql: str) -> None:
    with closing(sqlite3.connect(path)) as db:
        db.execute(sql)
        db.commit()


def event_ids(path: Path, run_id: str = "r") -> list:
    sql = "SELECT event_id FROM checkpoints WHERE run_id=? ORDER BY event_id"
    return [row[0] for row in query(path, sql, run_id)]


def everything(path: Path) -> list:
    """The four records an opportunity writes, without the epoch of its runner."""
    return [
        query(path, "SELECT * FROM events ORDER BY seq"),
        query(path, "SELECT * FROM runs"),
        query(path, "SELECT status,position FROM controls"),
        query(path, "SELECT * FROM checkpoints ORDER BY event_id"),
    ]


def environment() -> dict:
    return {**os.environ, "PYTHONPATH": str(ROOT / "src")}


class ProcessCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = guarded_folder(self)
        self.db = self.dir / "lab.db"

    def open(self, path: Path | None = None, **kwargs) -> Controller:
        controller = Controller(path or self.db, **kwargs)
        self.addCleanup(controller.close)
        return controller

    def evo(self, *args: object) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "evo", *map(str, args)],
            cwd=ROOT,
            env=environment(),
            text=True,
            capture_output=True,
            timeout=60,
        )


class ConcurrentStarts(ProcessCase):
    def test_eight_processes_create_one_table(self) -> None:
        """T6: every start decides about the table under the write lock."""
        command = [sys.executable, "-m", "evo", "control", "start", str(self.db)]
        processes = [
            subprocess.Popen(
                [*command, f"r{number}"],
                cwd=ROOT,
                env=environment(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
            )
            for number in range(8)
        ]
        outcomes = [
            (process.communicate(timeout=120)[1], process.returncode) for process in processes
        ]
        self.assertEqual([code for _, code in outcomes], [0] * 8, outcomes)
        found = query(self.db, "SELECT type,name FROM sqlite_master WHERE name='checkpoints'")
        self.assertEqual(found, [("table", "checkpoints")])
        controller = self.open()
        for number in range(8):
            with self.subTest(run=number):
                self.assertEqual(controller.status(f"r{number}")["status"], "complete")
                self.assertEqual(event_ids(self.db, f"r{number}"), [4, 8, 12, 16])


class AbruptDeath(ProcessCase):
    """T9: the event that closes a round and its row survive together or not at all."""

    def worker(self, path: Path, point: str, skip: int) -> None:
        script = ROOT / "tests/checkpoint_worker.py"
        result = subprocess.run(
            [sys.executable, str(script), str(path), "r", "advance", point, str(skip)],
            cwd=ROOT,
            env=environment(),
            text=True,
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, KILLED, result.stderr)

    def paused_run(self, path: Path) -> None:
        with closing(Controller(path, create=True)) as controller:
            controller.start("r", S, P)
            controller.pause("r")

    def test_death_around_the_row(self) -> None:
        continuous = self.dir / "continuous.db"
        with closing(Controller(continuous, create=True)) as controller:
            controller.run(controller.start("r", S, P))
        whole = everything(continuous)
        for closing_seq in (4, 8):
            for point, kept in (("state", False), ("checkpoint", False), ("after", True)):
                with self.subTest(event=closing_seq, point=point):
                    path = self.dir / f"{closing_seq}-{point}.db"
                    self.paused_run(path)
                    self.worker(path, point, closing_seq - 1)
                    position = closing_seq if kept else closing_seq - 1
                    controller = self.open(path)
                    answer = controller.status("r")
                    self.assertEqual(answer["position"], position)
                    self.assertEqual(len(query(path, "SELECT * FROM events")), position)
                    self.assertEqual(
                        query(path, "SELECT state_hash FROM runs"), [(answer["state_hash"],)]
                    )
                    self.assertEqual(event_ids(path), list(range(4, position + 1, 4)))
                    controller.pause("r")
                    controller.run(controller.resume("r"))
                    self.assertEqual(everything(path), whole)
                    controller.close()


class Demo(ProcessCase):
    """T4 and T11: `demo --database` records through the controller."""

    VARIANTS = {
        "default": (),
        "stopped before anything": ("--stop-after", 0),
        "stopped in round 2": ("--stop-after", 6),
        "stopped on a boundary": ("--stop-after", 8),
        "stop never reached": ("--stop-after", 40),
        "two rounds": ("--rounds", 2),
        "two rounds, stop on the limit": ("--rounds", 2, "--stop-after", 8),
        "negative seed": ("--seed", -42),
        "large seed": ("--seed", 2**80),
    }

    def test_same_output_and_a_controlled_record(self) -> None:
        for number, (name, options) in enumerate(self.VARIANTS.items()):
            with self.subTest(name):
                plain, stored = self.dir / f"{number}-a.json", self.dir / f"{number}-b.json"
                database = self.dir / f"{number}.db"
                without = self.evo("demo", *options, "--output", plain)
                with_it = self.evo(
                    "demo", *options, "--output", stored, "--database", database, "--run-id", "r"
                )
                self.assertEqual((without.returncode, with_it.returncode), (0, 0), with_it.stderr)
                expected = {**json.loads(without.stdout), "verified_ledger": True}
                self.assertEqual(json.loads(with_it.stdout), expected)
                self.assertEqual(stored.read_bytes(), plain.read_bytes())
                run = json.loads(stored.read_text(encoding="utf-8"))
                events = query(database, "SELECT event FROM events ORDER BY seq")
                self.assertEqual([e for (e,) in events], [canonical(e) for e in run["events"]])
                with closing(Controller(database)) as controller:
                    status = controller.status("r")["status"]
                self.assertEqual(status, run["stop_reason"])
                count = len(run["events"])
                self.assertEqual(event_ids(database), list(range(4, count + 1, 4)))
                checked = self.evo("ledger-check", database, "r", stored)
                self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_the_record_is_controlled(self) -> None:
        database = self.db
        ran = self.evo("demo", "--database", database, "--stop-after", 6)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        exported = self.dir / "export.json"
        result = self.evo("control", "export", database, "p0", exported)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "cancelled")
        self.assertEqual(
            canonical(json.loads(exported.read_text(encoding="utf-8"))),
            canonical(run_scripted(S, P, stop_after=6)),
        )
        following = run_scripted(S, P, stop_after=7)
        with closing(Ledger(database)) as ledger:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "controlled run"):
                ledger.append("p0", following["events"][6], following["final_state"])

    def test_the_database_does_not_lower_the_accepted_nesting(self) -> None:
        """The controller copies the same actions deeper in the stack than the run did."""
        plans = self.dir / "plans.json"

        def demo(depth: int, *options: object) -> subprocess.CompletedProcess:
            nested = "[" * depth + "]" * depth
            plans.write_text(f'{{"A01":[{{"type":"WAIT","v":{nested}}}]}}', encoding="utf-8")
            return self.evo("demo", "--plans", plans, *options)

        accepted, refused = 50, 1200
        while refused - accepted > 1:  # the limit depends on the interpreter: find it
            depth = (accepted + refused) // 2
            if demo(depth).returncode == 0:
                accepted = depth
            else:
                refused = depth

        database = self.dir / "deepest.db"
        result = demo(accepted, "--database", database)
        self.assertEqual(result.returncode, 0, result.stderr[-300:])
        self.assertEqual(len(query(database, "SELECT seq FROM events")), 48)
        checked = self.dir / "beyond.db"
        result = demo(refused, "--database", checked)
        self.assertEqual(
            (result.returncode, result.stderr), (2, "EVO: input JSON is nested too deeply\n")
        )
        self.assertFalse(checked.exists())

    def test_a_database_that_lost_the_table_takes_no_new_demo(self) -> None:
        self.assertEqual(self.evo("demo", "--database", self.db).returncode, 0)
        execute(self.db, "DROP TABLE checkpoints")
        before = self.db.read_bytes()
        result = self.evo("demo", "--database", self.db, "--run-id", "second")
        self.assertEqual(
            (result.returncode, result.stderr), (2, "EVO: Checkpoint table is missing\n")
        )
        self.assertEqual(self.db.read_bytes(), before)

    def in_process(self, *args: object) -> tuple[int, str]:
        output, errors = io.StringIO(), io.StringIO()
        argv = ["evo", *map(str, args)]
        previous = os.getcwd()
        os.chdir(ROOT)
        try:
            with mock.patch.object(sys, "argv", argv), redirect_stdout(output):
                with redirect_stderr(errors):
                    try:
                        code = cli()
                    except SystemExit as exit_:
                        code = exit_.code
        finally:
            os.chdir(previous)
        return code, errors.getvalue()

    def test_each_confirmed_event_is_compared_as_json(self) -> None:
        plans = self.dir / "plans.json"
        plans.write_text(json.dumps({"A01": [{"type": "WAIT", "v": 1}]}), encoding="utf-8")
        real = Controller.advance

        def retyped(controller, run_id, epoch):
            event, status = real(controller, run_id, epoch)
            if event["actor_id"] == "A01":
                event = deepcopy(event)
                event["action"]["v"] = True  # equal to 1 in Python
            return event, status

        def refused(controller, run_id, epoch):
            return None, "paused"

        cases = (
            ("retyped", retyped, "event mismatch before persistence"),
            (
                "not confirmed",
                refused,
                "run p0 was paused by an operator command; "
                "this demo recorded 0 events and exported nothing",
            ),
        )
        for name, replacement, message in cases:
            with self.subTest(name), mock.patch.object(Controller, "advance", replacement):
                code, error = self.in_process(
                    "demo", "--plans", plans, "--rounds", 1, "--database", self.dir / f"{name}.db"
                )
                self.assertEqual((code, error), (2, f"EVO: {message}\n"))

    def test_the_last_check_reads_the_checkpoints(self) -> None:
        """A row altered while being written passes the ledger but not the control."""
        self.assertEqual(self.evo("demo", "--database", self.db, "--rounds", 1).returncode, 0)
        execute(
            self.db,
            "CREATE TRIGGER spoil AFTER INSERT ON checkpoints BEGIN"
            " UPDATE checkpoints SET environmental_rng_state = '[]'"
            " WHERE run_id = NEW.run_id AND event_id = NEW.event_id; END",
        )
        output = self.dir / "out.json"
        result = self.evo(
            "demo", "--database", self.db, "--rounds", 1, "--run-id", "r", "--output", output
        )
        self.assertEqual(
            (result.returncode, result.stderr),
            (2, "EVO: Checkpoint of event 4 differs from replay\n"),
        )
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
