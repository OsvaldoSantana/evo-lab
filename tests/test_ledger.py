"""D06 persistence tests use disposable SQLite databases and public domain API."""

from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from evo.domain import initial_state, step
from evo.ledger import Ledger


SCENARIO = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "p0.json").read_text())


def canonical(data: object) -> str:
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def digest(data: object) -> str:
    return hashlib.sha256(canonical(data).encode("utf-8")).hexdigest()


def event_for(state: dict, seq: int, actor: str, action: dict) -> tuple[dict, dict]:
    next_state, result = step(state, actor, action)
    return {
        "seq": seq,
        "round": (seq - 1) // len(state["actors"]) + 1,
        "actor_id": actor,
        "action": action,
        "result": result,
        "previous_hash": digest(state),
        "state_hash": digest(next_state),
    }, next_state


class LedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = Path(self.temp_dir.name) / "ledger.sqlite"

    def test_create_append_and_reopen_without_alias(self) -> None:
        scenario = copy.deepcopy(SCENARIO)
        with Ledger(self.path) as ledger:
            state = ledger.create("run-1", scenario)
            self.assertEqual(state, initial_state(SCENARIO))
            scenario["actors"]["A01"] = [1, 1]
            self.assertEqual(ledger.load("run-1")["scenario"], SCENARIO)

            event, after = event_for(state, 1, "A01", {"type": "PICK", "item_id": "X1"})
            ledger.append("run-1", event, after)
            expected = {"scenario": SCENARIO, "events": [event], "state": after}
            self.assertEqual(ledger.load("run-1"), expected)
            # Mutating returned data cannot change disk contents.
            loaded = ledger.load("run-1")
            loaded["state"]["score"] = 99
        with Ledger(self.path) as reopened:
            self.assertEqual(reopened.load("run-1"), expected)

    def test_invalid_proposal_still_records_opportunity(self) -> None:
        with Ledger(self.path) as ledger:
            state = ledger.create("run-1", SCENARIO)
            event, after = event_for(state, 1, "A01", {"type": "MOVE", "x": -1, "y": 0})
            self.assertFalse(event["result"]["accepted"])
            self.assertEqual(state, after)
            ledger.append("run-1", event, after)
            self.assertEqual(ledger.load("run-1")["events"], [event])
            self.assertEqual(ledger.load("run-1")["state"], state)

    def test_duplicate_run_and_unknown_run(self) -> None:
        with Ledger(self.path) as ledger:
            state = ledger.create("run-1", SCENARIO)
            with self.assertRaises(ValueError):
                ledger.create("run-1", SCENARIO)
            with self.assertRaises(ValueError):
                ledger.load("unknown")
            event, after = event_for(state, 1, "A01", {"type": "WAIT"})
            with self.assertRaises(ValueError):
                ledger.append("unknown", event, after)
            self.assertEqual(ledger.load("run-1")["events"], [])

    def test_invalid_scenario_and_run_ids_rejected(self) -> None:
        with Ledger(self.path) as ledger:
            with self.assertRaises(ValueError):
                ledger.create("", SCENARIO)
            with self.assertRaises(ValueError):
                ledger.create("\ud800", SCENARIO)
            with self.assertRaises(ValueError):
                ledger.create("bad", {"width": 3})
            with self.assertRaises(ValueError):
                ledger.load("bad")
            with self.assertRaises(ValueError):
                ledger.load("")

    def test_reject_invalid_event_and_snapshot_with_no_mutation(self) -> None:
        with Ledger(self.path) as ledger:
            state = ledger.create("run-1", SCENARIO)
            event, after = event_for(state, 1, "A01", {"type": "PICK", "item_id": "X1"})
            invalid_events = [
                {},
                {**event, "seq": 2},
                {**event, "seq": True},
                {**event, "round": 2},
                {**event, "round": True},
                {**event, "actor_id": "unknown"},
                {**event, "actor_id": []},
                {**event, "previous_hash": "bad"},
                {**event, "state_hash": "bad"},
                {**event, "result": {**event["result"], "accepted": 1}},
                {**event, "action": {"type": "WAIT"}},
                {**event, "extra": ""},
                {**event, "action": {"type": "MOVE", "x": float("nan"), "y": 0}},
                {**event, "action": ("not", "json")},
                {**event, "action": {"type": "\ud800"}},
            ]
            original = ledger.load("run-1")
            for modified in invalid_events:
                with self.subTest(modified=repr(modified)):
                    with self.assertRaises(ValueError):
                        ledger.append("run-1", modified, after)
                    self.assertEqual(ledger.load("run-1"), original)
            # A valid-but-different and an invalid material state are both rejected.
            with self.assertRaises(ValueError):
                ledger.append("run-1", event, state)
            with self.assertRaises(ValueError):
                ledger.append("run-1", event, {**after, "score": True})
            self.assertEqual(ledger.load("run-1"), original)

            ledger.append("run-1", event, after)
            with self.assertRaises(ValueError):
                ledger.append("run-1", event, after)  # duplicate sequence
            duplicate_actor, same = event_for(after, 2, "A01", {"type": "WAIT"})
            with self.assertRaises(ValueError):
                ledger.append("run-1", duplicate_actor, same)

    def test_round_boundary_and_multiple_runs(self) -> None:
        with Ledger(self.path) as ledger:
            state = ledger.create("run-1", SCENARIO)
            ledger.create("run-2", SCENARIO)
            events = []
            for seq, actor in enumerate(["A02", "A04", "A01", "A03", "A01"], 1):
                event, state = event_for(state, seq, actor, {"type": "WAIT"})
                ledger.append("run-1", event, state)
                events.append(event)
            self.assertEqual(ledger.load("run-1")["events"], events)
            self.assertEqual(ledger.load("run-2")["events"], [])
            self.assertEqual(events[-1]["round"], 2)

    def test_reject_event_after_complete(self) -> None:
        scenario = {
            "width": 1,
            "height": 1,
            "capacity": 1,
            "actors": {"A01": [0, 0]},
            "items": {"X1": {"category": "X", "position": [0, 0]}},
            "tasks": {"T01": {"destination": [0, 0], "recipe": {"X": 1}}},
        }
        with Ledger(self.path) as ledger:
            state = ledger.create("complete", scenario)
            for seq, action in enumerate(
                [
                    {"type": "INSPECT", "item_id": "X1"},
                    {"type": "DELIVER", "task_id": "T01", "item_ids": ["X1"]},
                ],
                1,
            ):
                event, state = event_for(state, seq, "A01", action)
                ledger.append("complete", event, state)
            self.assertEqual(state["score"], 1)
            extra, unchanged = event_for(state, 3, "A01", {"type": "WAIT"})
            with self.assertRaises(ValueError):
                ledger.append("complete", extra, unchanged)
            self.assertEqual(len(ledger.load("complete")["events"]), 2)

    def test_transaction_rolls_back_both_event_and_state_on_sql_failure(self) -> None:
        with Ledger(self.path) as ledger:
            state = ledger.create("run-1", SCENARIO)
            event, after = event_for(state, 1, "A01", {"type": "PICK", "item_id": "X1"})
            with closing(sqlite3.connect(self.path)) as db:
                # Disposable DB only: fail the second write, after INSERT of event.
                db.execute(
                    "CREATE TRIGGER fail_state_update BEFORE UPDATE ON runs "
                    "BEGIN SELECT RAISE(ABORT, 'simulated failure'); END"
                )
                db.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                ledger.append("run-1", event, after)

            # The event insertion and state update must both be absent.
            self.assertEqual(
                ledger.load("run-1"), {"scenario": SCENARIO, "events": [], "state": state}
            )
            with closing(sqlite3.connect(self.path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0)
                db.execute("DROP TRIGGER fail_state_update")
                db.commit()
            ledger.append("run-1", event, after)

        with Ledger(self.path) as reopened:
            self.assertEqual(reopened.load("run-1")["events"], [event])
            self.assertEqual(reopened.load("run-1")["state"], after)

    def test_load_orders_events_by_seq_not_physical_insert_order(self) -> None:
        with Ledger(self.path) as ledger:
            state = ledger.create("run-1", SCENARIO)
            original_events = []
            for seq, actor, action in [
                (1, "A01", {"type": "PICK", "item_id": "X1"}),
                (2, "A02", {"type": "INSPECT", "item_id": "Y1"}),
                (3, "A03", {"type": "PICK", "item_id": "X2"}),
            ]:
                event, state = event_for(state, seq, actor, action)
                ledger.append("run-1", event, state)
                original_events.append(event)

        # Preserve contents but change physical insertion order in a disposable DB.
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "SELECT run_id,seq,event FROM events WHERE run_id=? ORDER BY seq DESC",
                ("run-1",),
            ).fetchall()
            db.execute("DELETE FROM events WHERE run_id=?", ("run-1",))
            db.executemany("INSERT INTO events (run_id,seq,event) VALUES (?,?,?)", rows)
            db.commit()
            self.assertEqual(
                [row[0] for row in db.execute("SELECT seq FROM events ORDER BY rowid")],
                [3, 2, 1],
            )
        with Ledger(self.path) as reopened:
            loaded = reopened.load("run-1")
            self.assertEqual(loaded["events"], original_events)
            self.assertEqual(loaded["state"], state)

    def test_load_detects_corrupt_event_chain(self) -> None:
        with Ledger(self.path) as ledger:
            state = ledger.create("run-1", SCENARIO)
            event, after = event_for(state, 1, "A01", {"type": "PICK", "item_id": "X1"})
            ledger.append("run-1", event, after)
        event["result"]["accepted"] = False
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(
                "UPDATE events SET event=? WHERE run_id=? AND seq=1", (canonical(event), "run-1")
            )
            db.commit()
        with Ledger(self.path) as ledger:
            with self.assertRaises(ValueError):
                ledger.load("run-1")
            with self.assertRaises(ValueError):
                ledger.append("run-1", event, after)

    def test_load_detects_corrupt_snapshot_and_bad_hash(self) -> None:
        for run_id, tampered_value in [
            ("state-corrupt", canonical({**initial_state(SCENARIO), "score": 1})),
            ("hash-corrupt", "incorrect-hash"),
            ("state-non-json", "not JSON"),
        ]:
            with self.subTest(run_id=run_id):
                with Ledger(self.path) as ledger:
                    ledger.create(run_id, SCENARIO)
                column = "state_hash" if run_id == "hash-corrupt" else "state"
                with closing(sqlite3.connect(self.path)) as db:
                    db.execute(
                        f"UPDATE runs SET {column}=? WHERE run_id=?", (tampered_value, run_id)
                    )
                    db.commit()
                with Ledger(self.path) as ledger:
                    with self.assertRaises(ValueError):
                        ledger.load(run_id)

    def test_load_detects_deleted_event(self) -> None:
        with Ledger(self.path) as ledger:
            state = ledger.create("run-1", SCENARIO)
            event, state = event_for(state, 1, "A01", {"type": "PICK", "item_id": "X1"})
            ledger.append("run-1", event, state)
            event, state = event_for(state, 2, "A02", {"type": "WAIT"})
            ledger.append("run-1", event, state)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("DELETE FROM events WHERE run_id='run-1' AND seq=1")
            db.commit()
        with Ledger(self.path) as ledger:
            with self.assertRaises(ValueError):
                ledger.load("run-1")


if __name__ == "__main__":
    unittest.main()
