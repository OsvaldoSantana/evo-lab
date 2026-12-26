"""`demo --database` stopped by someone else says why (contract section 9.3).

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

from open_files import guarded_folder

ROOT = Path(__file__).resolve().parents[1]
PAUSED = "paused by an operator command"
CANCELLED = "cancelled by an operator command"
TAKEN = "taken over by another runner"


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
        database = self.dir / f"{action}-{after}.db"
        output = self.dir / f"{action}-{after}.json"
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


if __name__ == "__main__":
    unittest.main()
