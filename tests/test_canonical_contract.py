"""Hashes and JSON strictness as contracts/RUNNER.md defines them.

A hash is SHA-256 of UTF-8 canonical JSON with sorted keys, no spaces,
`ensure_ascii=False` and `allow_nan=False`. The expected values here are
computed from that sentence, not by the code under test.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile
import unittest

from evo.domain import initial_state
from evo.ledger import Ledger
from evo.manifest import check_export, parse_export
from evo.scheduler import replay, run_scripted
from test_export import reference_hash
from test_ledger import digest, event_for

# Identifiers outside ASCII: escaping them would change every hash.
SCENARIO = {
    "width": 2,
    "height": 1,
    "capacity": 1,
    "actors": {"Açaí": [0, 0], "Bjørn": [0, 0]},
    "items": {"ítem": {"category": "Ω", "position": [0, 0]}},
    "tasks": {"tarefa-é": {"destination": [1, 0], "recipe": {"Ω": 1}}},
}
NOT_JSON = {
    "NaN": float("nan"),
    "infinity": float("inf"),
    "a tuple inside a list": [("x",)],
    "a set inside a list": [{"x"}],
    "a key that is not text": {1: 2},
}


def exactly(message: str) -> str:
    return f"^{re.escape(message)}$"


class Hashing(unittest.TestCase):
    def test_non_ascii_identifiers_are_hashed_unescaped(self) -> None:
        run = run_scripted(SCENARIO, {"Açaí": [{"type": "PICK", "item_id": "ítem"}]}, max_rounds=1)
        state = initial_state(SCENARIO)
        self.assertEqual(run["events"][0]["previous_hash"], digest(state))
        self.assertEqual(run["final_hash"], digest(run["final_state"]))
        self.assertEqual(replay(run), run["final_state"])

        with tempfile.TemporaryDirectory() as folder:
            with Ledger(Path(folder) / "l.db") as ledger:
                ledger.create("execução", SCENARIO)
                current = state
                for event in run["events"]:
                    action, actor = event["action"], event["actor_id"]
                    expected, current = event_for(current, event["seq"], actor, action)
                    self.assertEqual(event, expected)
                    ledger.append("execução", event, current)
                stored = ledger._conn.execute("SELECT state,state_hash FROM runs").fetchone()
        self.assertIn("Açaí", stored[0])
        self.assertEqual(stored[1], digest(current))


class Strictness(unittest.TestCase):
    def test_the_ledger_refuses_values_that_json_cannot_carry(self) -> None:
        with tempfile.TemporaryDirectory() as folder, Ledger(Path(folder) / "l.db") as ledger:
            state = ledger.create("r", SCENARIO)
            good, after = event_for(state, 1, "Açaí", {"type": "WAIT"})
            for name, value in NOT_JSON.items():
                with self.subTest(value=name):
                    event = {**good, "action": {"type": "WAIT", "extra": value}}
                    with self.assertRaisesRegex(ValueError, exactly("Invalid canonical JSON data")):
                        ledger.append("r", event, after)
            self.assertEqual(ledger.load("r")["events"], [])

    def test_the_scheduler_refuses_plans_that_json_cannot_carry(self) -> None:
        for name, value in NOT_JSON.items():
            with self.subTest(value=name):
                plans = {"Açaí": [{"type": "WAIT", "extra": value}]}
                with self.assertRaisesRegex(ValueError, exactly("invalid canonical JSON")):
                    run_scripted(SCENARIO, plans)

    def test_a_file_with_nan_in_an_unread_plan_is_refused(self) -> None:
        run = run_scripted(SCENARIO, {}, max_rounds=1)
        envelope = {
            "format": "evo-control-export/1",
            "run_id": "r",
            "contract": "evo-control/1",
            "manifest": {"seed": 42, "max_rounds": 1, "plans": {}},
            "run": run,
        }
        envelope["manifest_hash"] = reference_hash(envelope)
        self.assertTrue(check_export(envelope)["verified"])  # the base file is good
        text = json.dumps(envelope).replace('"plans": {}', '"plans": {"Bj\\u00f8rn": [0, NaN]}')
        with self.assertRaisesRegex(ValueError, exactly("invalid canonical JSON")):
            check_export(parse_export(text))


class Settings(unittest.TestCase):
    def test_round_limit_goes_from_one_to_a_thousand(self) -> None:
        for rounds in (1, 1000):
            run = run_scripted(SCENARIO, {}, max_rounds=rounds, stop_after=2)
            self.assertEqual(replay(run), run["final_state"])
        for bad in (0, 1001, True, 1.0):
            with self.subTest(max_rounds=bad):
                with self.assertRaisesRegex(ValueError, exactly("invalid seed or round limit")):
                    run_scripted(SCENARIO, {}, max_rounds=bad)

    def test_other_settings_name_what_is_wrong(self) -> None:
        cases = [
            ({"stop_after": -1}, "invalid stop_after"),
            ({"stop_after": 1.0}, "invalid stop_after"),
            ({"seed": "42"}, "invalid seed or round limit"),
        ]
        for options, message in cases:
            with self.subTest(options=options):
                with self.assertRaisesRegex(ValueError, exactly(message)):
                    run_scripted(SCENARIO, {}, **options)
        for plans in ({"nobody": []}, {"Açaí": {}}, []):
            with self.subTest(plans=plans):
                with self.assertRaisesRegex(ValueError, exactly("invalid scripted plans")):
                    run_scripted(SCENARIO, plans)

    def test_a_run_id_that_is_not_text_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder, Ledger(Path(folder) / "l.db") as ledger:
            with self.assertRaisesRegex(ValueError, exactly("Invalid run ID")):
                ledger.create("\ud800", SCENARIO)


if __name__ == "__main__":
    unittest.main()
