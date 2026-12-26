"""CLI refusals: NC-G01-01 and JZ-01 (ledger comparison) and NC-D00-B (deep JSON).

Everything goes through the real CLI. A refused action keeps whatever content
was proposed, so a value inside it can change type without touching the result,
the state, the score or any hash: only the comparison between the database and
the saved run can notice. Python says 1 == True == 1.0 and 0 == False == -0.0.
"""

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

from open_files import guarded_folder

ROOT = Path(__file__).resolve().parents[1]
DIFFERS = "EVO: ledger differs from saved run\n"
NOT_PERSISTED = "EVO: persisted run does not match the replay\n"
NESTED = {"list": [1, {"w": 0}]}
# One round of four actors, each proposing something the kernel refuses.
PLANS = {
    "A01": [{"type": "WAIT", "v": 1}],
    "A02": [{"type": "WAIT", "v": 0}],
    "A03": [{"type": "WAIT", "v": 0.0}],
    "A04": [{"type": "WAIT", "v": NESTED}],
}
# (actor, path inside the action, value put there)
SWAPS = [
    *((actor, ("v",), value) for actor in ("A01", "A02") for value in (True, 1.0, False, 0.0, 2)),
    ("A02", ("v",), -0.0),
    ("A03", ("v",), -0.0),
    ("A03", ("v",), 0),
    ("A04", ("v", "list", 0), True),
    ("A04", ("v", "list", 0), 1.0),
    ("A04", ("v", "list", 1, "w"), False),
    ("A04", ("v", "list", 1, "w"), -0.0),
]
DEEP = "[" * 100_000 + "]" * 100_000


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def changed(event: dict, path: tuple, value: object) -> dict:
    """A copy of the event with one value of its action replaced."""
    copy = deepcopy(event)
    node = copy["action"]
    for key in path[:-1]:
        node = node[key]
    assert canonical(node[path[-1]]) != canonical(value), "the swap must change the document"
    node[path[-1]] = value
    return copy


def reordered(value: object) -> object:
    """The same document with the keys of every object written in reverse order."""
    if isinstance(value, dict):
        return {key: reordered(value[key]) for key in reversed(list(value))}
    if isinstance(value, list):
        return [reordered(entry) for entry in value]
    return value


class CliCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = guarded_folder(self)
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
            text=True,
            capture_output=True,
            timeout=60,
        )

    def passes(self, *args: object) -> dict:
        result = self.evo(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def refused(self, message: str, *args: object) -> None:
        result = self.evo(*args)
        self.assertEqual((result.returncode, result.stderr), (2, message))
        self.assertEqual(result.stdout, "")


class LedgerComparison(CliCase):
    """NC-G01-01 and JZ-01: the saved file and the database must be the same JSON."""

    def build(self, kind: str) -> tuple[Path, dict]:
        """A database of one refused round and its export, made by the CLI."""
        database, export = self.dir / f"{kind}.db", self.dir / f"{kind}.json"
        if kind == "v1":
            self.passes(
                "demo",
                "--plans",
                self.plans,
                "--rounds",
                1,
                "--database",
                database,
                "--run-id",
                "r",
                "--output",
                export,
            )
        else:
            started = self.evo(
                "control", "start", database, "r", "--plans", self.plans, "--rounds", 1
            )
            self.assertEqual(started.returncode, 0, started.stderr)
            self.passes("control", "export", database, "r", export)
        run = json.loads(export.read_text(encoding="utf-8"))
        self.assertEqual(len(run["events"]), 4)
        self.assertEqual([e["result"]["accepted"] for e in run["events"]], [False] * 4)
        return database, run

    def test_intact_and_reordered_files_pass(self) -> None:
        for kind in ("v1", "controlled"):
            with self.subTest(kind=kind):
                database, run = self.build(kind)
                for name, document in (("intact", run), ("reordered", reordered(run))):
                    saved = self.write(f"{kind}-{name}.json", document)
                    answer = self.passes("ledger-check", database, "r", saved)
                    self.assertEqual((answer["verified_ledger"], answer["events"]), (True, 4))

    def test_a_retyped_value_is_refused_in_the_file_and_in_the_database(self) -> None:
        for kind in ("v1", "controlled"):
            database, run = self.build(kind)
            pristine = database.read_bytes()
            saved = self.write(f"{kind}-saved.json", run)
            for number, (actor, path, value) in enumerate(SWAPS):
                index = next(i for i, e in enumerate(run["events"]) if e["actor_id"] == actor)
                other = deepcopy(run)
                other["events"][index] = changed(run["events"][index], path, value)
                altered = self.write(f"{kind}-{number}.json", other)
                with self.subTest(kind=kind, actor=actor, path=path, value=repr(value)):
                    database.write_bytes(pristine)
                    # The swap is harmless to the run: still replayable, same score and
                    # hash. If this ever failed, the defect would be far more serious.
                    answer = self.passes("replay", altered)
                    self.assertEqual(
                        (answer["score"], answer["final_hash"]),
                        (run["final_state"]["score"], run["final_hash"]),
                    )
                    # Altered file, untouched database.
                    self.refused(DIFFERS, "ledger-check", database, "r", altered)
                    # Altered database (canonical text), untouched file.
                    with closing(sqlite3.connect(database)) as db:
                        cursor = db.execute(
                            "UPDATE events SET event=? WHERE run_id='r' AND seq=?",
                            (canonical(other["events"][index]), index + 1),
                        )
                        self.assertEqual(cursor.rowcount, 1)
                        db.commit()
                    # Coherent on its own, so only the comparison can refuse it.
                    self.passes("ledger-check", database, "r", altered)
                    self.refused(DIFFERS, "ledger-check", database, "r", saved)


class DemoComparison(CliCase):
    """`demo` compares what it reads back with what it ran, by the same rule."""

    def demo(self, database: Path, run_id: str, *more: object) -> tuple:
        return (
            "demo",
            "--plans",
            self.plans,
            "--rounds",
            1,
            "--database",
            database,
            "--run-id",
            run_id,
            *more,
        )

    def test_the_same_plans_persist_and_verify(self) -> None:
        answer = self.passes(*self.demo(self.dir / "clean.db", "r"))
        self.assertTrue(answer["verified_ledger"])

    def test_a_record_retyped_while_being_written_is_refused(self) -> None:
        # Seed 42 gives A01 the last turn of the round and A02 the second. A record
        # retyped before the last turn is refused by the next opportunity; at the
        # last one there is none, so the comparison of `demo` itself must refuse.
        early = "EVO: Event 2 differs from the run manifest\n"
        cases = (
            ("A01", "true", NOT_PERSISTED),
            ("A01", "1.0", NOT_PERSISTED),
            ("A02", "false", early),
        )
        for actor, stored, message in cases:
            with self.subTest(actor=actor, stored=stored):
                database = self.dir / f"trap-{actor}-{stored}.db"
                self.passes(*self.demo(database, "first"))  # creates the tables
                original = json.dumps(PLANS[actor][0]["v"])
                old, new = f'"type":"WAIT","v":{original}}}', f'"type":"WAIT","v":{stored}}}'
                with closing(sqlite3.connect(database)) as db:
                    db.execute(
                        "CREATE TRIGGER retype AFTER INSERT ON events BEGIN"
                        f" UPDATE events SET event = replace(event, '{old}', '{new}')"
                        " WHERE run_id = NEW.run_id AND seq = NEW.seq; END"
                    )
                    db.commit()
                output = self.dir / f"{actor}-{stored}.json"
                self.refused(message, *self.demo(database, "r", "--output", output))
                self.assertFalse(output.exists())
                with closing(sqlite3.connect(database)) as db:  # the trap did fire
                    count = db.execute(
                        "SELECT count(*) FROM events WHERE run_id='r' AND instr(event, ?)", (new,)
                    ).fetchone()[0]
                self.assertEqual(count, 1)


class DeeplyNestedInput(CliCase):
    """NC-D00-B: input nested past the parser's limit is an ordinary refusal."""

    def assertCleanRefusal(self, *args: object) -> None:
        result = self.evo(*args)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode, 2, result.stderr[-200:])
        self.assertEqual(result.stderr, "EVO: input JSON is nested too deeply\n")
        self.assertEqual(result.stdout, "")

    def test_replay_ledger_check_and_demo(self) -> None:
        deep = self.dir / "deep.json"
        deep.write_text(DEEP, encoding="utf-8")
        database = self.dir / "lab.db"
        self.passes("demo", "--database", database, "--run-id", "r")
        before = database.read_bytes()
        untouched, output = self.dir / "new.db", self.dir / "new.json"
        cases = {
            "replay": ("replay", deep),
            "ledger-check": ("ledger-check", database, "r", deep),
            "demo scenario": ("demo", "--scenario", deep, "--database", untouched),
            "demo plans": ("demo", "--plans", deep, "--output", output),
        }
        for name, args in cases.items():
            with self.subTest(command=name):
                self.assertCleanRefusal(*args)
        self.assertEqual(database.read_bytes(), before)
        self.assertFalse(untouched.exists())
        self.assertFalse(output.exists())

    def test_nesting_the_parser_accepts_but_the_run_cannot_copy(self) -> None:
        """Between the two limits the recursion error arises after parsing."""
        plans = self.dir / "plans-700.json"
        nested = "[" * 700 + "]" * 700
        plans.write_text(f'{{"A01":[{{"type":"WAIT","v":{nested}}}]}}', encoding="utf-8")
        database, output = self.dir / "new.db", self.dir / "new.json"
        self.assertCleanRefusal(
            "demo", "--plans", plans, "--database", database, "--output", output
        )
        self.assertFalse(database.exists())
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
