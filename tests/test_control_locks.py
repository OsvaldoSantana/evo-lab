"""Who waits for the write lock and for how long (contracts/CONTROL_G01.md section 3).

Another connection plays the other writer. Nothing here depends on the order in
which threads happen to run: the writer either keeps the lock for the whole call
or releases it long before the caller's deadline.
"""

from __future__ import annotations

import sqlite3
import threading
import time
import unittest

from evo.control import Controller
from evo.ledger import Ledger
from test_control import P, S, ControlCase, rows
from test_ledger import event_for


class LockCase(ControlCase):
    def writer(self, mode: str = "IMMEDIATE") -> sqlite3.Connection:
        """Another writer, in the middle of its transaction."""
        other = sqlite3.connect(self.db, isolation_level=None, check_same_thread=False)
        self.addCleanup(other.close)
        other.execute(f"BEGIN {mode}")
        return other

    def release_soon(self, other: sqlite3.Connection) -> None:
        timer = threading.Timer(0.3, other.rollback)
        timer.start()
        self.addCleanup(timer.join)


class Reading(LockCase):
    def test_status_export_and_load_do_not_wait_for_a_writer(self) -> None:
        self.paused_at(4)
        controller = self.open(lock_timeout=5.0)
        controller.cancel("r")
        other = self.writer()
        started = time.monotonic()
        self.assertEqual(controller.status("r")["position"], 4)
        self.assertEqual(len(controller.export("r")["events"]), 4)
        self.assertEqual(len(controller.load("r")["events"]), 4)
        self.assertLess(time.monotonic() - started, 4.0)
        other.rollback()


class Writing(LockCase):
    def test_commands_wait_for_the_writer_ahead_of_them(self) -> None:
        claim = self.begin()
        controller = self.open(lock_timeout=30.0)
        steps = [
            ("advance", lambda: controller.advance("r", claim["epoch"])[1], "running"),
            ("pause", lambda: controller.pause("r")["status"], "paused"),
            ("resume", lambda: controller.resume("r")["status"], "running"),
            ("cancel", lambda: controller.cancel("r")["status"], "cancelled"),
            ("start", lambda: controller.start("s", S, P)["status"], "running"),
        ]
        for name, command, status in steps:
            with self.subTest(command=name):
                self.release_soon(self.writer())
                self.assertEqual(command(), status)

    def test_a_command_that_cannot_get_the_lock_is_not_confirmed(self) -> None:
        claim = self.begin()
        controller = self.open(lock_timeout=0.1)
        paused = self.dir / "paused.db"
        self.db, running = paused, self.db
        self.paused_at(1)
        stopped = self.open(lock_timeout=0.1)
        cases = [
            (running, "advance", lambda: controller.advance("r", claim["epoch"])),
            (running, "pause", lambda: controller.pause("r")),
            (running, "cancel", lambda: controller.cancel("r")),
            (running, "start", lambda: controller.start("s", S, P)),
            (paused, "resume", lambda: stopped.resume("r")),
        ]
        for database, name, command in cases:
            with self.subTest(command=name):
                self.db = database
                before = rows(database)
                other = self.writer()
                with self.assertRaisesRegex(TimeoutError, "command not confirmed$"):
                    command()
                other.rollback()
                self.assertEqual(rows(database), before)

    def test_ledger_append_waits_for_the_writer_ahead_of_it(self) -> None:
        with Ledger(self.db, timeout=30.0) as ledger:
            state = ledger.create("r", S)
            event, after = event_for(state, 1, "A01", {"type": "WAIT"})
            self.release_soon(self.writer())
            ledger.append("r", event, after)
            self.assertEqual(ledger.load("r")["events"], [event])


class Deadlines(LockCase):
    def timeout_of(self, controller: Controller) -> int:
        return controller._conn.execute("PRAGMA busy_timeout").fetchone()[0]

    def test_reads_and_commits_keep_the_configured_deadline(self) -> None:
        self.begin()
        default = self.open()
        self.assertEqual(self.timeout_of(default), 30_000)  # contract: 30 s
        short = self.open(lock_timeout=2.0)
        self.assertEqual(self.timeout_of(short), 2000)
        short.pause("r")  # polls with a zero timeout while taking the write lock
        self.assertEqual(self.timeout_of(short), 2000)

    def test_opening_gives_up_at_the_configured_deadline(self) -> None:
        self.begin()
        other = self.writer("EXCLUSIVE")
        started = time.monotonic()
        with self.assertRaises(sqlite3.OperationalError):
            self.open(lock_timeout=0.1)
        self.assertLess(time.monotonic() - started, 4.0)  # SQLite's own default is 5 s
        other.rollback()


class Opening(LockCase):
    def test_only_create_may_create_or_alter_a_database(self) -> None:
        missing = self.dir / "missing.db"
        with self.assertRaises((ValueError, sqlite3.OperationalError)):
            Controller(missing)
        self.assertFalse(missing.exists())

        with Ledger(self.db) as ledger:
            ledger.create("r", S)
        before = self.db.read_bytes()
        with self.assertRaisesRegex(ValueError, "^Database has no operator control records$"):
            Controller(self.db)
        self.assertEqual(self.db.read_bytes(), before)


class Runner(LockCase):
    def test_runner_reports_every_turn_and_every_confirmed_event(self) -> None:
        self.paused_at(5)
        controller = self.open()
        turns, events = [], []
        final = controller.run(controller.resume("r"), gate=turns.append, on_event=events.append)
        stored = controller.load("r")["events"]
        self.assertEqual(events, stored[5:])
        self.assertEqual(turns, [event["seq"] for event in stored[5:]])
        self.assertEqual(final["position"], len(stored))

    def test_a_superseded_runner_stops_without_writing(self) -> None:
        old = self.begin()
        controller = self.open()
        controller.pause("r")
        controller.resume("r")
        turns: list[int] = []

        def gate(seq: int) -> None:
            turns.append(seq)
            self.assertLess(len(turns), 3, "a superseded runner kept going")

        before = rows(self.db)
        final = controller.run(old, gate=gate, on_event=self.fail)
        self.assertEqual((final["runner"], turns), ("superseded", [1]))
        self.assertEqual(rows(self.db), before)


if __name__ == "__main__":
    unittest.main()
