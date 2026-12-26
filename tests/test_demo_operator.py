"""`demo --database` stopped by someone else says why (contract section 9.3).

The programmed end of --stop-after belongs to the runner: it happens only while
the runner still holds the run, so a command that arrived first is kept.

The demo and the operator commands are real processes; demo_worker.py only
chooses the point between two events where the command happens.
"""

from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

from control_worker import KILLED
from evo.control import Controller
from open_files import guarded_folder

ROOT = Path(__file__).resolve().parents[1]
PAUSED = "paused by an operator command"
CANCELLED = "cancelled by an operator command"
TAKEN = "taken over by another runner"
S = json.loads((ROOT / "fixtures/p0.json").read_text(encoding="utf-8"))
P = json.loads((ROOT / "fixtures/p0_plans.json").read_text(encoding="utf-8"))


def message(cause: str, events: int, run_id: str = "r") -> str:
    return (
        f"EVO: run {run_id} was {cause}; this demo recorded {events} events and exported nothing\n"
    )


class Stopped(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = guarded_folder(self)
        self.db = self.dir / "lab.db"

    def evo(self, *args: object, script: list | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, *(script or ["-m", "evo"]), *map(str, args)],
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
            text=True,
            capture_output=True,
            timeout=60,
        )

    def query(self, database: Path, sql: str) -> list:
        with closing(sqlite3.connect(database)) as db:
            return db.execute(sql).fetchall()

    def demo(self, action: str, after: int, *options: object) -> tuple:
        name = "-".join(map(str, (action, after, *options)))
        database = self.dir / f"{name}.db"
        output = self.dir / f"{name}.json"
        result = self.evo(
            database,
            action,
            after,
            "--",
            "demo",
            "--database",
            database,
            "--run-id",
            "r",
            "--output",
            output,
            *options,
            script=[str(ROOT / "tests/demo_worker.py")],
        )
        return result, database, output

    def plain(self, *options: object) -> tuple[str, bytes]:
        """Summary and file of the same demo without a database."""
        output = self.dir / f"plain-{'-'.join(map(str, options))}.json"
        result = self.evo("demo", "--output", output, *options)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout, output.read_bytes()

    def state(self, database: Path) -> tuple:
        status = json.loads(self.evo("control", "status", database, "r").stdout)
        return status["status"], status["epoch"], status["position"]

    def finishes(self, database: Path) -> None:
        """The stopped run is still a run: the operator takes it to its end."""
        status = json.loads(self.evo("control", "status", database, "r").stdout)
        if status["status"] == "running":
            self.assertEqual(self.evo("control", "pause", database, "r").returncode, 0)
        resumed = self.evo("control", "resume", database, "r")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        status = json.loads(self.evo("control", "status", database, "r").stdout)
        self.assertEqual((status["status"], status["position"]), ("complete", 19))

    def test_the_cause_and_the_count(self) -> None:
        cases = (
            ("pause", PAUSED, "paused"),
            ("cancel", CANCELLED, "cancelled"),
            ("pause-resume", TAKEN, "complete"),
            ("supersede", TAKEN, "running"),
        )
        for action, cause, left in cases:
            for after in (0, 1, 6):
                with self.subTest(action=action, after=after):
                    result, database, output = self.demo(action, after)
                    self.assertEqual((result.returncode, result.stderr), (2, message(cause, after)))
                    self.assertEqual(result.stdout, "")
                    self.assertFalse(output.exists())
                    ran = json.loads(self.evo("control", "status", database, "r").stdout)
                    self.assertEqual(ran["status"], left)
                    if action in ("pause", "supersede"):
                        self.assertEqual(ran["position"], after)
                        self.finishes(database)

    def test_a_command_before_the_programmed_end_wins(self) -> None:
        cases = (
            ("pause", PAUSED, "paused", 1),
            ("cancel", CANCELLED, "cancelled", 1),
            ("supersede", TAKEN, "running", 2),
            ("pause-resume", TAKEN, "complete", 2),
        )
        for action, cause, left, epoch in cases:
            for stop in (0, 3, 4, 18):  # 3 leaves a round open, 4 closes one
                with self.subTest(action=action, stop=stop):
                    result, database, output = self.demo(action, stop, "--stop-after", stop)
                    self.assertEqual(
                        (result.returncode, result.stderr, result.stdout),
                        (2, message(cause, stop), ""),
                    )
                    self.assertFalse(output.exists())
                    position = 19 if left == "complete" else stop
                    self.assertEqual(self.state(database), (left, epoch, position))
                    if action in ("pause", "supersede"):
                        self.finishes(database)

    def test_commands_after_the_programmed_end_find_it_terminal(self) -> None:
        for stop in (0, 4):
            with self.subTest(stop=stop):
                result, database, output = self.demo("commands-after", -1, "--stop-after", stop)
                self.assertEqual(result.returncode, 0, result.stderr)
                codes = Path(f"{database}.codes").read_text(encoding="utf-8")
                self.assertEqual(json.loads(codes), [2, 0, 2])  # pause, cancel, resume
                self.assertEqual(self.state(database), ("cancelled", 1, stop))
                summary, exported = self.plain("--stop-after", stop)
                self.assertEqual(output.read_bytes(), exported)
                # One line differs by construction: here there is a ledger to verify.
                with_ledger = summary.replace('ledger": false', 'ledger": true')
                self.assertEqual(result.stdout, with_ledger)

    def test_an_ended_run_is_not_reopened(self) -> None:
        cases = (
            ("complete", 19, ()),
            ("limit", 8, ("--rounds", 2)),
            ("limit", 8, ("--rounds", 2, "--stop-after", 8)),
        )
        for status, position, options in cases:
            with self.subTest(options=options):
                result, database, output = self.demo("none", -1, *options)
                self.assertEqual(result.returncode, 0, result.stderr)
                before = database.read_bytes()
                codes = [
                    self.evo("control", command, database, "r").returncode
                    for command in ("pause", "cancel", "resume")
                ]
                self.assertEqual(codes, [2, 2, 2])
                self.assertEqual(database.read_bytes(), before)
                self.assertEqual(self.state(database), (status, 1, position))
                self.assertEqual(output.read_bytes(), self.plain(*options)[1])

    def test_death_around_the_commit_of_the_programmed_end(self) -> None:
        for action, left in (("die-before-commit", "running"), ("die-after-commit", "cancelled")):
            with self.subTest(action):
                result, database, output = self.demo(action, -1, "--stop-after", 4)
                self.assertEqual(result.returncode, KILLED, result.stderr)
                self.assertFalse(output.exists())
                self.assertEqual(self.state(database), (left, 1, 4))
                if left == "running":
                    self.finishes(database)

    def test_the_run_id_is_the_one_given(self) -> None:
        database = self.dir / "named.db"
        result = self.evo(
            database,
            "pause",
            2,
            "--",
            "demo",
            "--database",
            database,
            script=[str(ROOT / "tests/demo_worker.py")],
        )
        self.assertEqual((result.returncode, result.stderr), (2, message(PAUSED, 2, "p0")))


class Finish(unittest.TestCase):
    """`Controller.finish`: one write, only for the runner that still holds the run."""

    def setUp(self) -> None:
        self.db = guarded_folder(self) / "lab.db"

    def running(self) -> Controller:
        controller = Controller(self.db, create=True)
        self.addCleanup(controller.close)
        controller.start("r", S, P)
        for _ in range(4):
            controller.advance("r", 1)
        return controller

    def refused(self, controller: Controller, status: str, epoch: int, position: int) -> None:
        before = self.db.read_bytes()
        with self.subTest(status=status, epoch=epoch, position=position):
            self.assertEqual(controller.finish("r", epoch, position), (False, status))
            self.assertEqual(self.db.read_bytes(), before)

    def test_a_claim_that_no_longer_holds_writes_nothing(self) -> None:
        controller = self.running()
        for epoch, position in ((2, 4), (0, 4), (1, 5), (1, 3)):
            self.refused(controller, "running", epoch, position)
        controller.pause("r")
        self.refused(controller, "paused", 1, 4)
        controller.resume("r")
        self.refused(controller, "running", 1, 4)
        controller.cancel("r")
        self.refused(controller, "cancelled", 2, 4)

    def test_one_write_transaction_that_a_failure_reverts(self) -> None:
        controller = self.running()
        before = self.db.read_bytes()
        load, calls = controller._load_control, []

        def fails_after_the_write(run_id: str):
            calls.append(run_id)
            if len(calls) == 2:
                raise RuntimeError("before the commit")
            return load(run_id)

        with mock.patch.object(controller, "_load_control", fails_after_the_write):
            with self.assertRaisesRegex(RuntimeError, "before the commit"):
                controller.finish("r", 1, 4)
        self.assertEqual(self.db.read_bytes(), before)
        statements: list[str] = []
        controller._conn.set_trace_callback(statements.append)
        self.assertEqual(controller.finish("r", 1, 4), (True, "cancelled"))
        controller._conn.set_trace_callback(None)
        bounds = [s for s in statements if s.startswith(("BEGIN", "COMMIT", "ROLLBACK"))]
        self.assertEqual(bounds, ["BEGIN IMMEDIATE", "COMMIT"])
        status = controller.status("r")
        self.assertEqual(
            (status["status"], status["epoch"], status["position"]), ("cancelled", 1, 4)
        )


if __name__ == "__main__":
    unittest.main()
