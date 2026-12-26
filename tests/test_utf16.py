"""A database stored in UTF-16 works like one in UTF-8 (contract section 9.4)."""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest

from evo.control import Controller
from open_files import guarded_folder
from test_checkpoint import DEFINITION, P, S, alterations, differs

ROOT = Path(__file__).resolve().parents[1]
ENCODINGS = ("UTF-16le", "UTF-16be")
# Outside ASCII, and one outside the basic multilingual plane.
NAMES = {"A01": "Á01", "A02": "β02", "A03": "漢03", "A04": "\U0001f60004"}
SCENARIO = {**S, "actors": {NAMES[name]: position for name, position in S["actors"].items()}}


def renamed(value: object) -> object:
    """The fixture plans for the renamed actors, recipients included."""
    if isinstance(value, dict):
        return {NAMES.get(key, key): renamed(entry) for key, entry in value.items()}
    if isinstance(value, list):
        return [renamed(entry) for entry in value]
    return NAMES.get(value, value) if isinstance(value, str) else value


PLANS = renamed(deepcopy(P))


def empty_database(path: Path, encoding: str) -> None:
    with closing(sqlite3.connect(path)) as db:
        db.execute(f"PRAGMA encoding = '{encoding}'")
        db.execute("CREATE TABLE seed (x)")  # the encoding is written with the file
        db.execute("DROP TABLE seed")
        db.commit()


def query(path: Path, sql: str) -> list:
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql).fetchall()


def everything(path: Path) -> list:
    return [
        query(path, f"SELECT * FROM {table} ORDER BY 1, 2")
        for table in ("runs", "events", "controls", "checkpoints")
    ]


class Utf16(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = guarded_folder(self)
        self.scenario = self.write("scenario.json", SCENARIO)
        self.plans = self.write("plans.json", PLANS)

    def write(self, name: str, document: object) -> Path:
        path = self.dir / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def evo(self, *args: object) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "evo", *map(str, args)],
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
            input="",
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=60,
        )

    def passes(self, *args: object) -> str:
        result = self.evo(*args)
        self.assertEqual(result.returncode, 0, result.stderr[-600:])
        return result.stdout

    def inputs(self) -> tuple:
        return ("--scenario", self.scenario, "--plans", self.plans)

    def cycle(self, database: Path, encoding: str) -> dict:
        """demo, then every operator command on a second run of the same file."""
        outputs: dict = {}
        output = self.dir / f"{encoding}-demo.json"
        outputs["demo"] = self.passes(
            "demo", *self.inputs(), "--database", database, "--run-id", "d", "--output", output
        )
        outputs["demo file"] = output.read_bytes()
        self.passes("ledger-check", database, "d", output)
        left = self.evo("control", "start", database, "r", *self.inputs(), "--step")
        self.assertIn("operator input closed", left.stderr)
        for command in ("pause", "resume", "status"):
            outputs[command] = self.passes("control", command, database, "r")
        exported = self.dir / f"{encoding}.json"
        bound = self.dir / f"{encoding}-bound.json"
        outputs["export"] = self.passes("control", "export", database, "r", exported)
        self.passes("control", "export", database, "r", bound, "--with-manifest")
        outputs["exported"] = exported.read_bytes()
        outputs["bound"] = bound.read_bytes()
        self.passes("control", "check-export", bound)
        left = self.evo("control", "start", database, "c", *self.inputs(), "--step")
        self.assertIn("operator input closed", left.stderr)
        outputs["cancel"] = self.passes("control", "cancel", database, "c")
        return outputs

    def test_full_cycle_matches_utf8(self) -> None:
        reference = self.dir / "utf8.db"
        expected = self.cycle(reference, "UTF-8")
        self.assertEqual(query(reference, "PRAGMA encoding"), [("UTF-8",)])
        for encoding in ENCODINGS:
            with self.subTest(encoding):
                database = self.dir / f"{encoding}.db"
                empty_database(database, encoding)
                self.assertEqual(self.cycle(database, encoding), expected)
                self.assertEqual(query(database, "PRAGMA encoding"), [(encoding,)])
                self.assertEqual(everything(database), everything(reference))

    def test_every_alteration_is_refused(self) -> None:
        for encoding in ENCODINGS:
            database = self.dir / f"{encoding}.db"
            empty_database(database, encoding)
            with closing(Controller(database, create=True)) as controller:
                controller.start("r", S, P)
                for _ in range(9):
                    controller.advance("r", 1)
                controller.pause("r")
                controller.status("r")  # intact: accepted
            pristine = database.read_bytes()
            surrogate = "x'00d8'" if encoding == "UTF-16le" else "x'd800'"
            cases = alterations()
            for column in ("state_hash", "canonical_state", "environmental_rng_state"):
                cases[f"lone surrogate in {column}"] = (
                    [
                        f"UPDATE checkpoints SET {column}=CAST({surrogate} AS TEXT)"
                        " WHERE run_id='r' AND event_id=8"
                    ],
                    differs(8),
                )
            cases["index under the name of the table"] = (
                ["DROP TABLE checkpoints", "CREATE INDEX checkpoints ON events(seq)"],
                DEFINITION,
            )
            for name, (statements, message) in cases.items():
                with self.subTest(encoding, alteration=name):
                    database.write_bytes(pristine)
                    with closing(sqlite3.connect(database)) as db:
                        for statement in statements:
                            sql, values = (
                                statement if isinstance(statement, tuple) else (statement, ())
                            )
                            db.execute(sql, values)
                        db.commit()
                    before = database.read_bytes()
                    with closing(Controller(database)) as controller:
                        with self.assertRaises(ValueError) as refusal:
                            controller.status("r")
                        self.assertEqual(str(refusal.exception), message)
                    self.assertEqual(database.read_bytes(), before)

    def test_a_surrogate_in_the_definition_is_a_refusal_without_traceback(self) -> None:
        database = self.dir / "definition.db"
        empty_database(database, "UTF-16le")
        self.passes("demo", "--database", database, "--run-id", "r")
        with closing(sqlite3.connect(database)) as db:
            db.execute("PRAGMA writable_schema = ON")
            db.execute(
                "UPDATE sqlite_master SET sql = sql || CAST(x'00d8' AS TEXT)"
                " WHERE name = 'checkpoints'"
            )
            db.commit()
        result = self.evo("control", "status", database, "r")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
