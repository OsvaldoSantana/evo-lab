"""Each tampered input is refused by the rule meant to catch it, and says where.

The other suites show that bad input is refused. These show which rule refused
it, so that one check cannot silently stand in for another that was lost, and
that the position reported to the operator is the right one.
"""

from __future__ import annotations

from copy import deepcopy
import json
import re
import unittest

from evo.domain import initial_state
from evo.ledger import Ledger
from evo.manifest import check_export, parse_export
from evo.scheduler import _opportunity, _schedule, replay, run_scripted
from test_control import P, S, ControlCase, canonical, reseal, tamper
from test_export import ExportCase, resealed
from test_ledger import event_for


def exactly(message: str) -> str:
    return f"^{re.escape(message)}$"


class Replaying(unittest.TestCase):
    def assertRefused(self, run: dict, message: str) -> None:
        with self.assertRaisesRegex(ValueError, exactly(message)):
            replay(run)

    def changed(self, run: dict, change) -> dict:
        copy = deepcopy(run)
        change(copy)
        return copy

    def test_each_rule_names_itself_and_the_event(self) -> None:
        run = run_scripted(S, P)
        cases = [
            (lambda r: r.update(extra=1), "invalid run schema"),
            (lambda r: r.pop("seed"), "invalid run schema"),
            (lambda r: r.update(events={}), "invalid events"),
            (lambda r: r["events"][2].update(seq=9), "invalid event order 3"),
            (lambda r: r["events"][2].update(round=2), "invalid event order 3"),
            (lambda r: r["events"][2].update(previous_hash="0"), "previous hash mismatch at 3"),
            (lambda r: r["events"][2].update(state_hash="0"), "event mismatch at 3"),
            (lambda r: r["events"][2]["result"].update(reason="NO"), "event mismatch at 3"),
            (lambda r: r.update(final_hash="0"), "final state or termination mismatch"),
            (lambda r: r.update(stop_reason="limit"), "final state or termination mismatch"),
        ]
        for number, (change, message) in enumerate(cases):
            with self.subTest(number=number, message=message):
                self.assertRefused(self.changed(run, change), message)

    def test_more_events_than_the_schedule_has(self) -> None:
        run = run_scripted(S, {}, max_rounds=1)
        run["events"].append(deepcopy(run["events"][-1]))
        self.assertRefused(run, "excess events")

    def test_a_shortened_run_is_not_taken_as_cancelled_later(self) -> None:
        for stop_after in (None, 5):
            with self.subTest(stop_after=stop_after):
                run = run_scripted(S, {}, stop_after=5)
                del run["events"][3:]
                run["stop_after"] = stop_after
                self.assertRefused(run, "truncated event sequence")

    def test_no_event_may_follow_the_cancellation_point(self) -> None:
        run = run_scripted(S, {}, stop_after=5)
        run["stop_after"] = 4
        self.assertRefused(run, "event after terminal condition")

    def test_no_event_may_follow_completion(self) -> None:
        run = run_scripted(S, P)
        self.assertEqual(run["stop_reason"], "complete")
        done = len(run["events"])
        round_no, actor = list(_schedule(run["final_state"]["actors"], 42, 12))[done]
        extra, state = _opportunity(run["final_state"], {"type": "WAIT"}, done + 1, round_no, actor)
        self.assertEqual(state, run["final_state"])  # a coherent event that changes nothing
        run["events"].append(extra)
        self.assertRefused(run, "event after terminal condition")


class Exports(ExportCase):
    def test_each_rule_of_the_file_verifier_names_itself(self) -> None:
        self.finished()
        good = self.bound()
        other_scenario_hash = "0" * 64
        cases = [
            (lambda d: d.update(extra=1), "Invalid bound export schema"),
            (lambda d: d.update(format="x"), "Unsupported export format"),
            (lambda d: d.update(contract="x"), "Unsupported control contract"),
            (lambda d: d.update(run_id=""), "Invalid run ID"),
            (lambda d: d.update(manifest=[]), "Invalid control manifest"),
            (
                lambda d: d["manifest"].update(max_rounds=13),
                "Run seed or round limit differs from the manifest",
            ),
            (lambda d: d.update(manifest_hash=other_scenario_hash), "Manifest hash mismatch"),
        ]
        for change, message in cases:
            with self.subTest(message=message):
                document = deepcopy(good)
                change(document)
                with self.assertRaisesRegex(ValueError, exactly(message)):
                    check_export(document)
        with self.assertRaisesRegex(
            ValueError, exactly("stop_after differs from the way the run ended")
        ):
            document = deepcopy(good)
            document["run"]["stop_after"] = len(document["run"]["events"])
            check_export(resealed(document))
        with self.assertRaisesRegex(
            ValueError, exactly("Manifest hash differs from the expected one")
        ):
            check_export(deepcopy(good), expect_manifest="0" * 64)

    def test_unreadable_files_say_why(self) -> None:
        with self.assertRaisesRegex(ValueError, exactly("Repeated JSON key")):
            parse_export('{"a": 1, "a": 1}')
        with self.assertRaisesRegex(ValueError, exactly("input JSON is nested too deeply")):
            parse_export("[" * 100_000 + "]" * 100_000)


class Persisted(ControlCase):
    def assertRefused(self, message: str, function, *args) -> None:
        with self.assertRaisesRegex(ValueError, exactly(message)):
            function(*args)

    def test_submitted_events(self) -> None:
        with Ledger(self.db) as ledger:
            state = ledger.create("r", S)
            good, after = event_for(state, 1, "A01", {"type": "PICK", "item_id": "X1"})
            cases = [
                ({"extra": 1}, "Invalid event schema"),
                ({"seq": 2}, "Unexpected event sequence"),
                ({"round": 2}, "Unexpected event round"),
                ({"actor_id": "Z"}, "Unknown scheduled actor"),
                ({"previous_hash": "0"}, "Previous state hash mismatch"),
                ({"state_hash": "0"}, "Resulting state hash mismatch"),
                (
                    {"result": {"accepted": True, "reason": "OK", "type": "WAIT"}},
                    "Event result mismatch",
                ),
                ({"action": {1: 2}}, "Invalid canonical JSON data"),
            ]
            for change, message in cases:
                with self.subTest(message=message):
                    self.assertRefused(message, ledger.append, "r", {**good, **change}, after)
            self.assertRefused(
                "Submitted snapshot differs from replay", ledger.append, "r", good, state
            )
            self.assertEqual(ledger.load("r")["events"], [])

            ledger.append("r", good, after)
            again, _ = event_for(after, 2, "A01", {"type": "WAIT"})
            self.assertRefused(
                "Duplicate actor opportunity in round", ledger.append, "r", again, after
            )
            self.assertRefused("Unknown run ID", ledger.load, "none")
            self.assertRefused("Invalid run ID", ledger.load, "")
            self.assertRefused("Duplicate run ID or invalid run record", ledger.create, "r", S)

    def test_stored_records(self) -> None:
        with Ledger(self.db) as ledger:
            state = ledger.create("r", S)
            event, after = event_for(state, 1, "A01", {"type": "WAIT"})
            ledger.append("r", event, after)
            pristine = self.db.read_bytes()
            spaced = json.dumps(event)
            cases = [
                ("UPDATE events SET seq=2", (), "Persisted event sequence has a gap"),
                ("UPDATE events SET event=?", ("{",), "Invalid persisted JSON"),
                ("UPDATE events SET event=?", (spaced,), "Noncanonical persisted JSON"),
                ("UPDATE runs SET state_hash=?", ("0",), "Persisted snapshot mismatch"),
            ]
            for sql, values, message in cases:
                with self.subTest(message=message):
                    self.db.write_bytes(pristine)
                    tamper(self.db, sql, *values)
                    with Ledger(self.db) as reopened:
                        self.assertRefused(message, reopened.load, "r")

    def test_completed_run_takes_no_more_events(self) -> None:
        run = run_scripted(S, P)
        with Ledger(self.db) as ledger:
            ledger.create("r", S)
            state = initial_state(S)
            for event in run["events"]:
                round_no, actor = event["round"], event["actor_id"]
                _, state = _opportunity(state, event["action"], event["seq"], round_no, actor)
                ledger.append("r", event, state)
            extra, _ = _opportunity(state, {"type": "WAIT"}, len(run["events"]) + 1, 1, "A01")
            self.assertRefused("Run already complete", ledger.append, "r", extra, state)

    def test_control_record(self) -> None:
        self.paused_at(6)
        pristine = self.db.read_bytes()
        cases = [
            ("contract", "evo-control/2", False, "Unsupported control contract"),
            ("epoch", 0, True, "Invalid control record"),
            ("epoch", "abc", True, "Invalid control record"),
            ("position", "abc", True, "Invalid control record"),
            ("control_hash", "0" * 64, False, "Control record hash mismatch"),
            ("position", 5, True, "Control position differs from the confirmed events"),
            (
                "status",
                "complete",
                True,
                "Control status is inconsistent with the confirmed events",
            ),
        ]
        for column, value, sealed, message in cases:
            with self.subTest(column=column, value=value):
                self.db.write_bytes(pristine)
                tamper(self.db, f"UPDATE controls SET {column}=?", value)
                if sealed:
                    reseal(self.db)
                self.assertRefused(message, self.open().status, "r")

    def test_more_confirmed_events_than_the_manifest_allows(self) -> None:
        self.paused_at(6)
        manifest = canonical({"max_rounds": 1, "plans": P, "seed": 42})  # four turns only
        tamper(self.db, "UPDATE controls SET manifest=?", manifest)
        reseal(self.db)
        message = "More events than the run manifest allows"
        self.assertRefused(message, self.open().status, "r")

    def test_run_without_a_control_record(self) -> None:
        self.begin()
        controller = self.open()
        controller.create("plain", S)
        self.assertRefused("Run has no operator control record", controller.status, "plain")

    def test_commands_that_do_not_apply(self) -> None:
        self.begin()
        controller = self.open()
        self.assertRefused("Run is running; only a paused run can resume", controller.resume, "r")
        self.assertRefused(
            "Run is running; only a final run can be exported", controller.export, "r"
        )
        controller.cancel("r")
        self.assertRefused("Run is cancelled; cannot become paused", controller.pause, "r")
        self.assertRefused("Duplicate run ID or invalid run record", controller.start, "r", S, P)
        self.assertRefused("Unknown run ID", controller.status, "none")


if __name__ == "__main__":
    unittest.main()
