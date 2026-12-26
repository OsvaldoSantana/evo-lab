"""Round checkpoint of controlled runs: contracts/CONTROL_G01.md section 9.

Rows are read and altered through a connection of their own, never through the
code under test, and the expected generator state is rebuilt here from
random.Random alone.
"""

from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from random import Random
import sqlite3
import unittest

from evo.control import Controller
from evo.domain import initial_state, step
from evo.ledger import Ledger
from evo.manifest import check_export
from evo.scheduler import _schedule, run_scripted
from open_files import guarded_folder

ROOT = Path(__file__).resolve().parents[1]
S = json.loads((ROOT / "fixtures/p0.json").read_text(encoding="utf-8"))
P = json.loads((ROOT / "fixtures/p0_plans.json").read_text(encoding="utf-8"))
LEGACY = "evo-control/1"
MARKED = "evo-control/1+checkpoint"
BOUNDARY_SEED = 2  # with these plans, complete exactly at event 20
MISSING = "Checkpoint table is missing"
DEFINITION = "Checkpoint table has an unexpected definition"
ROUNDS = "Checkpoints differ from the closed rounds"
UNKNOWN = "Unsupported control contract"
SEAL = "Control record hash mismatch"
EMPTY: dict = {}


def differs(event_id: int) -> str:
    return f"Checkpoint of event {event_id} differs from replay"


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def scenario_of(population: int) -> dict:
    scenario = deepcopy(S)
    scenario["actors"] = {f"A{number:02}": [0, 0] for number in range(1, population + 1)}
    return scenario


def oracle(seed: int, actors, rounds: int) -> str:
    """The generator state after `rounds` shuffles, as section 9.1 words it."""
    rng = Random(seed)
    for _ in range(rounds):
        order = sorted(actors)
        rng.shuffle(order)
    version, internal, gauss = rng.getstate()
    return canonical([version, list(internal), gauss])


def states(scenario: dict, events: list) -> list:
    """State after each event, replayed by the kernel."""
    current, seen = initial_state(scenario), []
    for event in events:
        current, _ = step(current, event["actor_id"], event["action"])
        seen.append(current)
    return seen


def query(path: Path, sql: str, *values: object) -> list:
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql, values).fetchall()


def execute(path: Path, *statements: object) -> None:
    """Alter the database from outside; each statement is SQL or (SQL, values)."""
    with closing(sqlite3.connect(path)) as db:
        for statement in statements:
            sql, values = statement if isinstance(statement, tuple) else (statement, ())
            db.execute(sql, values)
        db.commit()


def rows(path: Path, run_id: str = "r") -> list:
    return query(
        path,
        "SELECT event_id,state_hash,canonical_state,environmental_rng_state"
        " FROM checkpoints WHERE run_id=? ORDER BY event_id",
        run_id,
    )


def event_ids(path: Path, run_id: str = "r") -> list:
    return [row[0] for row in rows(path, run_id)]


def tables(path: Path) -> list:
    return query(path, "SELECT type,name FROM sqlite_master WHERE name='checkpoints'")


def seal(path: Path, run_id: str) -> None:
    """Recompute control_hash as section 1 defines it, independently."""
    contract, manifest, status, epoch, position, scenario = query(
        path,
        "SELECT contract,manifest,status,epoch,position,scenario"
        " FROM controls c JOIN runs r ON r.run_id=c.run_id WHERE c.run_id=?",
        run_id,
    )[0]
    record = {
        "contract": contract,
        "run_id": run_id,
        "scenario": json.loads(scenario),
        "manifest": json.loads(manifest),
        "status": status,
        "epoch": epoch,
        "position": position,
    }
    digest = hashlib.sha256(canonical(record).encode()).hexdigest()
    execute(path, ("UPDATE controls SET control_hash=? WHERE run_id=?", (digest, run_id)))


def mark(path: Path, run_id: str, contract: str, *, resealed: bool = True) -> None:
    execute(path, ("UPDATE controls SET contract=? WHERE run_id=?", (contract, run_id)))
    if resealed:
        seal(path, run_id)


class CheckpointCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = guarded_folder(self)
        self.db = self.dir / "lab.db"

    def restored(self, pristine: bytes) -> Controller:
        """Put the file back and open it anew: no page cache survives the copy."""
        self.db.write_bytes(pristine)
        return self.open()

    def open(self, path: Path | None = None, **kwargs) -> Controller:
        controller = Controller(path or self.db, **kwargs)
        self.addCleanup(controller.close)
        return controller

    def begin(self, run_id="r", plans=P, seed=42, max_rounds=12, scenario=S) -> Controller:
        controller = self.open(create=True)
        controller.start(run_id, scenario, plans, seed, max_rounds)
        return controller

    def advance(self, controller: Controller, count: int, run_id: str = "r") -> None:
        for _ in range(count):
            event, _ = controller.advance(run_id, 1)
            self.assertIsNotNone(event)

    def to_end(self, controller: Controller, run_id: str = "r", epoch: int = 1) -> str:
        status = "running"
        while status == "running":
            _, status = controller.advance(run_id, epoch)
        return status

    def assertRefuses(self, message: str, call, *args: object) -> None:
        before = self.db.read_bytes()
        with self.assertRaises(ValueError) as refusal:
            call(*args)
        self.assertEqual(str(refusal.exception), message)
        self.assertEqual(self.db.read_bytes(), before)

    def assertEveryOperationRefuses(self, message: str, controller: Controller) -> None:
        operations = [
            (controller.status, "r"),
            (controller.pause, "r"),
            (controller.resume, "r"),
            (controller.cancel, "r"),
            (controller.advance, "r", 1),
            (controller.export, "r"),
            (controller.export_bound, "r"),
        ]
        for call, *args in operations:
            with self.subTest(operation=call.__name__):
                self.assertRefuses(message, call, *args)

    def assertRowsAreTheClosedRounds(self, expected: list, run_id="r", scenario=S, seed=42) -> None:
        """T1: one row per closed round, each equal to an independent rebuild."""
        self.assertEqual(event_ids(self.db, run_id), expected)
        events = [
            json.loads(text)
            for (text,) in query(
                self.db, "SELECT event FROM events WHERE run_id=? ORDER BY seq", run_id
            )
        ]
        after = states(scenario, events)
        population = len(scenario["actors"])
        for event_id, digest, state_text, rng_text in rows(self.db, run_id):
            self.assertEqual(digest, events[event_id - 1]["state_hash"])
            self.assertEqual(state_text, canonical(after[event_id - 1]))
            self.assertEqual(digest, hashlib.sha256(state_text.encode()).hexdigest())
            self.assertEqual(rng_text, oracle(seed, scenario["actors"], event_id // population))


class OneRowPerClosedRound(CheckpointCase):
    """T1: the examples of section 9.6 and the edges around a round."""

    def test_complete_and_limit(self) -> None:
        cases = {
            "complete mid-round": (P, 42, 12, "complete", 19, [4, 8, 12, 16]),
            "complete on a boundary": (P, BOUNDARY_SEED, 12, "complete", 20, [4, 8, 12, 16, 20]),
            "limit": (EMPTY, 42, 2, "limit", 8, [4, 8]),
        }
        for name, (plans, seed, max_rounds, reason, position, expected) in cases.items():
            with self.subTest(name):
                self.db = self.dir / f"{position}.db"
                controller = self.begin(plans=plans, seed=seed, max_rounds=max_rounds)
                self.assertEqual(self.to_end(controller), reason)
                self.assertEqual(controller.status("r")["position"], position)
                self.assertRowsAreTheClosedRounds(expected, seed=seed)

    def test_open_round_never_gets_a_row(self) -> None:
        for count, expected in ((0, []), (3, []), (4, [4]), (5, [4]), (6, [4]), (8, [4, 8])):
            for command in ("pause", "cancel"):
                with self.subTest(command=command, position=count):
                    self.db = self.dir / f"{command}-{count}.db"
                    controller = self.begin()
                    self.advance(controller, count)
                    getattr(controller, command)("r")
                    controller.status("r")
                    self.assertRowsAreTheClosedRounds(expected)

    def test_runs_interleaved_in_one_database_and_one_controller(self) -> None:
        """Same seed with other actors, and the same actors with another seed."""
        runs = {"a": (42, 4), "b": (7, 4), "c": (42, 2), "d": (42, 6)}
        controller = self.open(create=True)
        for run_id, (seed, population) in runs.items():
            controller.start(run_id, scenario_of(population), EMPTY, seed, 3)
        for _ in range(3 * 6):
            for run_id in runs:
                controller.advance(run_id, 1)
        for run_id, (seed, population) in runs.items():
            with self.subTest(run=run_id):
                self.assertEqual(controller.status(run_id)["status"], "limit")
                expected = [population, 2 * population, 3 * population]
                scenario = scenario_of(population)
                self.assertRowsAreTheClosedRounds(expected, run_id, scenario, seed)

    def test_pause_and_resume_at_each_position_changes_no_byte(self) -> None:
        """T2: the rows of an interrupted run are those of the continuous one."""
        self.db = self.dir / "continuous.db"
        self.assertEqual(self.to_end(self.begin()), "complete")
        continuous = rows(self.db)
        self.assertEqual([row[0] for row in continuous], [4, 8, 12, 16])
        for count in range(19):
            with self.subTest(paused_at=count):
                self.db = self.dir / f"paused-{count}.db"
                controller = self.begin()
                self.advance(controller, count)
                controller.pause("r")
                self.to_end(controller, epoch=controller.resume("r")["epoch"])
                self.assertEqual(rows(self.db), continuous)


def alterations() -> dict:
    """Name: (statements, message). The run is paused at 9 with rows 4 and 8."""
    row = "checkpoints WHERE run_id='r' AND event_id="

    def put(column: str, value_sql: str, event_id: int = 8, *values: object) -> tuple:
        sql = f"UPDATE checkpoints SET {column}={value_sql} WHERE run_id='r' AND event_id=?"
        return (sql, (*values, event_id))

    extra = (
        "INSERT INTO checkpoints SELECT run_id,{},state_hash,canonical_state,"
        "environmental_rng_state FROM " + row + "8"
    )
    columns = ("state_hash", "canonical_state", "environmental_rng_state")
    rng = "environmental_rng_state"
    cases: dict = {
        "one character of the state": (
            [put("canonical_state", "replace(canonical_state,'\"score\":0','\"score\":1')")],
            differs(8),
        ),
        "hash of another event": (
            [put("state_hash", f"(SELECT state_hash FROM {row}4)")],
            differs(8),
        ),
        "state and hash of another event": (
            [
                put("state_hash", f"(SELECT state_hash FROM {row}4)"),
                put("canonical_state", f"(SELECT canonical_state FROM {row}4)"),
            ],
            differs(8),
        ),
        "rng of another seed": ([put(rng, "?", 8, oracle(43, S["actors"], 2))], differs(8)),
        "rng of another round": ([put(rng, "?", 8, oracle(42, S["actors"], 1))], differs(8)),
        "rng of the first row": ([put(rng, "?", 4, oracle(42, S["actors"], 2))], differs(4)),
        "rng with spaces": ([put(rng, f"replace({rng}, ',', ', ')")], differs(8)),
        "row deleted": (["DELETE FROM " + row + "8"], ROUNDS),
        "first row deleted": (["DELETE FROM " + row + "4"], ROUNDS),
        "extra row inside a round": ([extra.format(6)], ROUNDS),
        "extra row ahead of the run": ([extra.format(12)], ROUNDS),
        "event_id as text": ([put("event_id", "'eight'")], ROUNDS),
        "event_id as a fraction": ([put("event_id", "8.5")], ROUNDS),
        "event_id as a blob": ([put("event_id", "CAST('8' AS BLOB)")], ROUNDS),
        "row moved to another run": ([put("run_id", "'other'")], ROUNDS),
        "column added": (["ALTER TABLE checkpoints ADD COLUMN note TEXT"], DEFINITION),
        "table dropped": (["DROP TABLE checkpoints"], MISSING),
        "view in place of the table": (
            [
                "ALTER TABLE checkpoints RENAME TO kept",
                "CREATE VIEW checkpoints AS SELECT * FROM kept",
            ],
            DEFINITION,
        ),
        "table of another definition": (
            [
                "CREATE TABLE kept AS SELECT * FROM checkpoints",
                "DROP TABLE checkpoints",
                "ALTER TABLE kept RENAME TO checkpoints",
            ],
            DEFINITION,
        ),
    }
    for column in columns:
        cases[f"{column} as a blob of the same bytes"] = (
            [put(column, f"CAST({column} AS BLOB)")],
            differs(8),
        )
        cases[f"{column} that is not UTF-8"] = (
            [put(column, "CAST(x'ff' AS TEXT)")],
            differs(8),
        )
        cases[f"{column} emptied"] = ([put(column, "''")], differs(8))
    return cases


class TamperedCheckpoints(CheckpointCase):
    """T3: every operation refuses, says why, and writes nothing."""

    def prepared(self) -> Controller:
        controller = self.begin()
        self.advance(controller, 9)
        controller.pause("r")
        self.assertEqual(event_ids(self.db), [4, 8])
        return controller

    def test_each_alteration_is_refused_cold_and_after_a_warm_cache(self) -> None:
        self.prepared()
        pristine = self.db.read_bytes()
        for name, (statements, message) in alterations().items():
            for warm in (False, True):
                with self.subTest(name, warm=warm):
                    controller = self.restored(pristine)
                    if warm:
                        controller.status("r")
                    execute(self.db, *statements)
                    self.assertNotEqual(self.db.read_bytes(), pristine)
                    self.assertEveryOperationRefuses(message, controller)
                    controller.close()

    def test_keys_of_the_state_out_of_order(self) -> None:
        controller = self.prepared()
        ((text,),) = query(self.db, "SELECT canonical_state FROM checkpoints WHERE event_id=8")
        value = json.loads(text)
        reordered = json.dumps(dict(reversed(value.items())), separators=(",", ":"))
        self.assertEqual(json.loads(reordered), value)
        self.assertNotEqual(reordered, text)
        execute(
            self.db,
            ("UPDATE checkpoints SET canonical_state=? WHERE event_id=8", (reordered,)),
        )
        self.assertEveryOperationRefuses(differs(8), controller)


class TableAndRecordFormat(CheckpointCase):
    """T4, T5 and T7: who may create the table, and what the marker protects."""

    def test_a_dropped_table_is_not_recreated_by_another_start(self) -> None:
        for count in (0, 3, 4, 9):
            with self.subTest(position=count):
                self.db = self.dir / f"{count}.db"
                controller = self.begin()
                self.advance(controller, count)
                execute(self.db, "DROP TABLE checkpoints")
                self.assertRefuses(MISSING, controller.start, "other", S, P)
                self.assertEqual(tables(self.db), [])
                self.assertEqual(query(self.db, "SELECT run_id FROM runs"), [("r",)])
                self.assertRefuses(MISSING, controller.status, "r")

    def test_start_creates_the_table_only_when_it_is_confirmed(self) -> None:
        def new(path: Path) -> None:
            Controller(path, create=True).close()

        def p0(path: Path) -> None:
            with Ledger(path) as ledger:
                ledger.create("r", S)

        def previous(path: Path) -> None:
            with closing(Controller(path, create=True)) as controller:
                controller.start("r", S, P)
            execute(path, "DROP TABLE checkpoints")
            mark(path, "r", LEGACY)

        for name, build in (("new", new), ("p0", p0), ("previous", previous)):
            with self.subTest(database=name):
                path = self.dir / f"{name}.db"
                build(path)
                self.assertEqual(tables(path), [])
                controller = self.open(path, create=True)
                if name != "new":
                    with self.assertRaisesRegex(ValueError, "^Duplicate run ID"):
                        controller.start("r", S, P)
                    self.assertEqual(tables(path), [], "a refused start left the table")
                controller.start("fresh", S, P)
                self.assertEqual(tables(path), [("table", "checkpoints")])

    def test_start_checks_the_definition_of_an_existing_table(self) -> None:
        controller = self.begin()
        execute(self.db, "ALTER TABLE checkpoints ADD COLUMN note TEXT")
        self.assertRefuses(DEFINITION, controller.start, "other", S, P)

    def test_orphan_rows_refuse_a_start_that_reuses_their_run_id(self) -> None:
        controller = self.begin()
        execute(
            self.db,
            "INSERT INTO checkpoints VALUES ('ghost', 4, 'h', 's', 'g')",
        )
        self.assertRefuses(ROUNDS, controller.start, "ghost", S, P)
        controller.start("other", S, P)

    def test_marker_is_part_of_the_sealed_record(self) -> None:
        controller = self.begin()
        self.advance(controller, 5)
        pristine = self.db.read_bytes()
        cases = {
            "downgraded": (LEGACY, False, SEAL),
            "downgraded and sealed again": (LEGACY, True, ROUNDS),
            "unknown": ("evo-control/2", False, UNKNOWN),
            "unknown and sealed": ("evo-control/2", True, UNKNOWN),
        }
        for name, (contract, resealed, message) in cases.items():
            with self.subTest(name):
                controller = self.restored(pristine)
                mark(self.db, "r", contract, resealed=resealed)
                self.assertEveryOperationRefuses(message, controller)
                controller.close()
        with self.subTest("previous record upgraded"):
            controller = self.restored(pristine)
            execute(self.db, "DELETE FROM checkpoints")
            mark(self.db, "r", LEGACY)
            controller.status("r")
            mark(self.db, "r", MARKED, resealed=False)
            self.assertEveryOperationRefuses(SEAL, controller)

    def test_new_records_carry_the_marker_and_report_the_contract(self) -> None:
        """T12: the stored format is new; what commands report is not."""
        controller = self.begin()
        self.assertEqual(query(self.db, "SELECT contract FROM controls"), [(MARKED,)])
        answer = controller.status("r")
        self.assertEqual(answer["contract"], LEGACY)
        identity = {
            "contract": LEGACY,
            "run_id": "r",
            "scenario": S,
            "manifest": {"seed": 42, "max_rounds": 12, "plans": P},
        }
        digest = hashlib.sha256(canonical(identity).encode()).hexdigest()
        self.assertEqual(answer["manifest_hash"], digest)
        self.to_end(controller)
        document = controller.export("r")
        self.assertEqual(canonical(document), canonical(run_scripted(S, P)))
        bound = controller.export_bound("r")
        self.assertEqual((bound["contract"], bound["manifest_hash"]), (LEGACY, digest))
        check_export(bound, digest)


class PreviousRecords(CheckpointCase):
    """T8: a record written before section 9 stays operable and gets no row."""

    def previous(self, count: int = 5) -> Controller:
        controller = self.begin()
        self.advance(controller, count)
        execute(self.db, "DROP TABLE checkpoints")
        mark(self.db, "r", LEGACY)
        return controller

    def test_reading_and_exporting_change_no_byte(self) -> None:
        controller = self.previous()
        before = self.db.read_bytes()
        controller.status("r")
        self.assertEqual(self.db.read_bytes(), before)
        controller.cancel("r")
        before = self.db.read_bytes()
        controller.status("r")
        controller.export("r")
        controller.export_bound("r")
        self.assertEqual(self.db.read_bytes(), before)

    def test_operates_to_the_end_without_the_table(self) -> None:
        controller = self.previous()
        controller.pause("r")
        epoch = controller.resume("r")["epoch"]
        self.assertEqual(self.to_end(controller, epoch=epoch), "complete")
        self.assertEqual(tables(self.db), [])
        self.assertEqual(query(self.db, "SELECT contract FROM controls"), [(LEGACY,)])

    def test_a_row_for_it_is_refused_and_so_is_a_wrong_table(self) -> None:
        controller = self.previous()
        controller.start("other", S, P)  # creates the table next to the old record
        controller.status("r")
        pristine = self.db.read_bytes()
        cases = {
            "row": ("INSERT INTO checkpoints VALUES ('r', 4, 'h', 's', 'g')", ROUNDS),
            "definition": ("ALTER TABLE checkpoints ADD COLUMN note TEXT", DEFINITION),
        }
        for name, (statement, message) in cases.items():
            with self.subTest(name):
                controller = self.restored(pristine)
                execute(self.db, statement)
                self.assertEveryOperationRefuses(message, controller)
                controller.close()

    def test_a_trigger_with_the_same_name_is_not_the_table(self) -> None:
        """SQLite keeps trigger names apart, so one does not stand for the table."""
        controller = self.previous()
        execute(self.db, "CREATE TRIGGER checkpoints AFTER DELETE ON runs BEGIN SELECT 1; END")
        self.assertEqual(controller.status("r")["position"], 5)
        controller.start("other", S, P)
        self.assertEqual(
            sorted(tables(self.db)), [("table", "checkpoints"), ("trigger", "checkpoints")]
        )
        self.assertEqual(controller.status("other")["position"], 0)


class ExpectedGeneratorState(CheckpointCase):
    """T10: the text the controller expects, against random.Random alone."""

    SEEDS = (0, 42, -42, 1, 2**80, -(2**70))
    POPULATIONS = (1, 2, 3, 4, 6, 20)

    def check(self, controller: Controller, seed: int, population: int, rounds: int) -> None:
        actors = scenario_of(population)["actors"]
        texts = controller._expected_rng(seed, actors, rounds)
        self.assertEqual(len(texts), rounds)
        schedule = list(_schedule(actors, seed, rounds + 1))
        rng = Random(seed)
        for number, text in enumerate(texts, start=1):
            order = sorted(actors)
            rng.shuffle(order)
            version, internal, gauss = rng.getstate()
            self.assertEqual(text, canonical([version, list(internal), gauss]))
            # Restoring the text must produce the round that follows it.
            restored = Random()
            saved = json.loads(text)
            restored.setstate((saved[0], tuple(saved[1]), saved[2]))
            following = sorted(actors)
            restored.shuffle(following)
            start = number * population
            self.assertEqual(following, [a for _, a in schedule[start : start + population]])

    def test_every_population_and_seed(self) -> None:
        controller = self.begin()
        for population in self.POPULATIONS:
            for seed in self.SEEDS:
                with self.subTest(population=population, seed=seed):
                    self.check(controller, seed, population, 60)

    def test_a_thousand_rounds_and_a_shorter_request_after_it(self) -> None:
        controller = self.begin()
        self.check(controller, 42, 4, 1000)
        self.check(controller, 42, 4, 3)
        self.assertEqual(controller._expected_rng(42, S["actors"], 0), [])

    def test_rows_of_large_seeds(self) -> None:
        for number, (seed, population) in enumerate(((2**80, 3), (-(2**70), 20), (0, 1))):
            with self.subTest(seed=seed, population=population):
                self.db = self.dir / f"{number}.db"
                scenario = scenario_of(population)
                controller = self.begin(plans=EMPTY, seed=seed, max_rounds=3, scenario=scenario)
                self.assertEqual(self.to_end(controller), "limit")
                expected = [population, 2 * population, 3 * population]
                self.assertRowsAreTheClosedRounds(expected, scenario=scenario, seed=seed)


if __name__ == "__main__":
    unittest.main()
