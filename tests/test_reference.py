"""D02/D04 independent contract tests, using standard library unittest.

Inputs and expected states are built solely from contracts/P0.md. Run with
PYTHONPATH=src python -m unittest discover -s tests -p test_reference.py -v.
Set EVO_QA_SEQUENCE_COUNT=1000 for the release gate (default 200; range 200..1000).
Each configured sequence still executes 30 actions; the first 200 seeds are unchanged.
"""

from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import random
import unittest

from evo.domain import initial_state, step, validate_state
from reference_oracle import Oracle

ROOT = Path(__file__).resolve().parents[1]


def fixture(name="p0.json"):
    return json.loads((ROOT / "fixtures" / name).read_text(encoding="utf-8"))


class ReferenceTests(unittest.TestCase):
    def setup_world(self, scenario=None):
        original = fixture() if scenario is None else deepcopy(scenario)
        keep = deepcopy(original)
        actual = initial_state(original)
        oracle = Oracle(keep)
        self.assertEqual(original, keep, "initial_state mutated input")
        self.assertEqual(actual, oracle.snapshot())
        self.assertIsNone(validate_state(actual))
        return actual, oracle

    def advance(self, state, oracle, actor, action, accepted=None):
        old = deepcopy(state)
        action_old = deepcopy(action)
        expected = oracle.act(actor, action)
        if accepted is not None:
            self.assertIs(expected, accepted, "Reference fixture wrongly designed")
        actual, event = step(state, actor, action)
        self.assertEqual(state, old, "step mutated old snapshot")
        self.assertEqual(action, action_old, "step mutated action")
        self.assertIsNot(actual, state, "step must return separate snapshot")
        self.assertEqual(set(event), {"accepted", "reason", "type"})
        self.assertIs(event["accepted"], expected)
        self.assertIsInstance(event["reason"], str)
        self.assertTrue(event["reason"])
        self.assertIsInstance(event["type"], str)
        if expected:
            self.assertEqual(event, {"accepted": True, "reason": "OK", "type": action["type"]})
        else:
            self.assertNotEqual(event["reason"], "OK")
            self.assertEqual(actual, old, "rejected action changed state")
            if not isinstance(action, dict) or not isinstance(action.get("type"), str):
                self.assertEqual(event["type"], "UNKNOWN")
        self.assertEqual(actual, oracle.snapshot(), "engine/reference mismatch")
        self.assertIsNone(validate_state(actual))
        self.assertEqual(json.loads(json.dumps(actual)), actual)
        return actual

    def test_nominal_fixture_four_agents_four_rounds(self):
        state, oracle = self.setup_world()
        counts = Counter()
        for record in fixture("p0_solution.json"):
            actor, action = record["actor_id"], record["action"]
            counts[actor] += 1
            state = self.advance(state, oracle, actor, action, accepted=True)
            self.assertEqual(state["score"], int(action["type"] == "DELIVER"))
        self.assertEqual(set(counts), {"A01", "A02", "A03", "A04"})
        self.assertTrue(all(n <= 12 for n in counts.values()))
        self.assertEqual(state["tasks"]["T01"]["delivered_ids"], ["X1", "X2", "Y1"])
        self.assertTrue(all(i["delivered"] for i in state["items"].values()))
        for repeat in [
            dict(type="DELIVER", task_id="T01", item_ids=["X1", "X2", "Y1"]),
            dict(type="PICK", item_id="X1"),
            dict(type="INSPECT", item_id="Y1"),
        ]:
            state = self.advance(state, oracle, "A04", repeat, accepted=False)
        self.assertEqual(state["score"], 1)

    def test_rejection_schema_and_movement(self):
        state, oracle = self.setup_world()
        invalid = [
            None,
            [],
            8,
            "WAIT",
            {},
            {"x": 1},
            {"type": []},
            {"type": 5},
            {"type": "ARBITRARY"},
            {"type": "WAIT", "x": 0},
            {"type": "MOVE", "x": 1},
            {"type": "MOVE", "x": True, "y": 0},
            {"type": "MOVE", "x": 1.0, "y": 0},
            {"type": "MOVE", "x": -1, "y": 0},
            {"type": "MOVE", "x": 3, "y": 0},
            {"type": "MOVE", "x": 0, "y": 0},
            {"type": "MOVE", "x": 1, "y": 1},
            {"type": "MOVE", "x": 2, "y": 0},
            {"type": "PICK", "item_id": {}},
            {"type": "PICK", "item_id": "missing"},
            {"type": "PICK", "item_id": ""},
            {"type": "DELIVER", "task_id": "T01", "item_ids": None},
            {"type": "DELIVER", "task_id": "T01", "item_ids": ["X1", "X1"]},
            {"type": "DELIVER", "task_id": "T01", "item_ids": [["X1"]]},
            {"type": "DELIVER", "task_id": "T01", "item_ids": []},
            {"type": "DELIVER", "task_id": "T01", "item_ids": "X1"},
            {"type": "INSPECT", "item_id": "X1", "surprise": 1},
        ]
        for action in invalid:
            with self.subTest(action=action):
                state = self.advance(state, oracle, "A01", action, accepted=False)
        for actor in ["UNKNOWN", "", 1, None, [], {}]:
            with self.subTest(actor=actor):
                state = self.advance(state, oracle, actor, {"type": "WAIT"}, accepted=False)
        state = self.advance(state, oracle, "A01", dict(type="MOVE", x=1, y=0), accepted=True)
        state = self.advance(state, oracle, "A01", dict(type="MOVE", x=1, y=1), accepted=True)
        self.advance(state, oracle, "A01", dict(type="MOVE", x=1, y=2), accepted=False)

    def test_dispute_capacity_handoff_and_inspection(self):
        state, oracle = self.setup_world()
        cases = [
            ("A01", dict(type="PICK", item_id="X1"), True),
            ("A02", dict(type="PICK", item_id="X1"), False),
            ("A02", dict(type="INSPECT", item_id="X1"), False),
            ("A01", dict(type="INSPECT", item_id="X1"), True),
            ("A01", dict(type="INSPECT", item_id="X1"), True),
            ("A01", dict(type="PICK", item_id="X2"), True),
            ("A01", dict(type="PICK", item_id="Y1"), False),
            ("A02", dict(type="DROP", item_id="X1"), False),
            ("A01", dict(type="HANDOFF", item_id="X1", recipient_id="A01"), False),
            ("A01", dict(type="HANDOFF", item_id="X1", recipient_id="ghost"), False),
            ("A02", dict(type="MOVE", x=1, y=0), True),
            ("A01", dict(type="HANDOFF", item_id="X1", recipient_id="A02"), False),
            ("A02", dict(type="MOVE", x=0, y=0), True),
            ("A03", dict(type="PICK", item_id="Y1"), True),
            ("A01", dict(type="HANDOFF", item_id="X1", recipient_id="A03"), True),
            ("A01", dict(type="HANDOFF", item_id="X2", recipient_id="A03"), False),
            ("A03", dict(type="MOVE", x=1, y=0), True),
            ("A03", dict(type="DROP", item_id="X1"), True),
            ("A03", dict(type="DROP", item_id="Y1"), True),
            ("A03", dict(type="DELIVER", task_id="T01", item_ids=["X1", "Y1"]), False),
            ("A03", dict(type="INSPECT", item_id="Y1"), True),
        ]
        for actor, action, accepted in cases:
            state = self.advance(state, oracle, actor, action, accepted)
        self.assertEqual(state["score"], 0)

    def test_deliver_atomic_and_multi_task_score(self):
        scenario = fixture()
        scenario["tasks"] = {
            "T1": {"recipe": {"X": 1}, "destination": [0, 0]},
            "T2": {"recipe": {"X": 1, "Y": 1}, "destination": [0, 0]},
        }
        state, oracle = self.setup_world(scenario)
        cases = [
            ("A01", dict(type="DELIVER", task_id="T1", item_ids=["X1"]), False),
            ("A01", dict(type="INSPECT", item_id="X1"), True),
            ("A01", dict(type="DELIVER", task_id="T1", item_ids=["Y1"]), False),
            ("A01", dict(type="DELIVER", task_id="T1", item_ids=["X1"]), True),
            ("A01", dict(type="INSPECT", item_id="X2"), True),
            ("A01", dict(type="INSPECT", item_id="Y1"), True),
            ("A01", dict(type="PICK", item_id="Y1"), True),
            ("A01", dict(type="DELIVER", task_id="T2", item_ids=["X2", "Y1"]), False),
            ("A01", dict(type="DROP", item_id="Y1"), True),
            ("A01", dict(type="DELIVER", task_id="T2", item_ids=["X1", "Y1"]), False),
            ("A01", dict(type="DELIVER", task_id="T2", item_ids=["Y1", "X2"]), True),
        ]
        for actor, action, accepted in cases:
            state = self.advance(state, oracle, actor, action, accepted)
        self.assertEqual(state["score"], 2)

    def test_invalid_scenarios_return_valueerror(self):
        base = fixture()
        bad = [
            None,
            [],
            4,
            {},
            {**base, "extra": 0},
            {**base, "width": False},
            {**base, "height": 101},
            {**base, "width": 0},
            {**base, "capacity": 11},
            {**base, "capacity": True},
            {**base, "actors": {}},
            {**base, "actors": []},
            {**base, "actors": {"A": [True, 0]}},
            {**base, "actors": {"A": [3, 0]}},
            {**base, "actors": {"": [0, 0]}},
            {**base, "items": {}},
            {**base, "items": {"I": {"category": "", "position": [0, 0]}}},
            {**base, "items": {"I": {"category": "X", "position": [0, 2]}}},
            {**base, "items": {"I": {"category": "X", "position": [0, 0], "holder": "A01"}}},
            {**base, "tasks": {}},
            {**base, "tasks": {"T": {"destination": [0, 0], "recipe": {}}}},
            {**base, "tasks": {"T": {"destination": [0, 0], "recipe": {"X": 0}}}},
            {**base, "tasks": {"T": {"destination": [0, 0], "recipe": {"X": True}}}},
            {**base, "tasks": {"T": {"destination": [0, 0], "recipe": {"": 1}}}},
        ]
        for scenario in bad:
            with self.subTest(scenario=scenario):
                original = deepcopy(scenario)
                with self.assertRaises(ValueError):
                    initial_state(scenario)
                self.assertEqual(scenario, original)
        # Impossible but well-formed tasks remain allowed by the domain contract.
        impossible = deepcopy(base)
        impossible["tasks"]["T01"]["recipe"] = {"Q": 999}
        self.setup_world(impossible)

    def test_state_corruption_rejected(self):
        state, _ = self.setup_world()
        bad = [
            None,
            [],
            {**state, "score": 1},
            {**state, "score": True},
            {**state, "width": 0},
            {**state, "capacity": False},
            {**state, "unexpected": 1},
        ]

        def alter_item(**updates):
            tmp = deepcopy(state)
            tmp["items"]["X1"].update(updates)
            return tmp

        bad.extend(
            [
                alter_item(position=None),
                alter_item(holder="A01"),
                alter_item(position=None, holder="ghost"),
                alter_item(position=[3, 0]),
                alter_item(inspected=1),
                alter_item(delivered=True),
                alter_item(position=None, delivered=True, inspected=True),
                alter_item(category=""),
            ]
        )
        overload = deepcopy(state)
        for item in overload["items"].values():
            item.update(position=None, holder="A01")
        bad.append(overload)
        inconsistent = deepcopy(state)
        inconsistent["tasks"]["T01"]["delivered_ids"] = ["X1"]
        inconsistent["score"] = 1
        bad.append(inconsistent)
        for snapshot in bad:
            with self.subTest(snapshot=snapshot):
                before = deepcopy(snapshot)
                with self.assertRaises(ValueError):
                    validate_state(snapshot)
                self.assertEqual(snapshot, before)

    def test_result_does_not_alias_old_snapshot(self):
        for actor, action in [
            ("A01", dict(type="WAIT")),
            ("A01", dict(type="MOVE", x=1, y=0)),
            ("A01", dict(type="PICK", item_id="missing")),
        ]:
            state, oracle = self.setup_world()
            saved = deepcopy(state)
            actual = self.advance(state, oracle, actor, action)
            actual["actors"]["A02"][0] = 99
            actual["items"]["X1"]["category"] = "Z"
            actual["tasks"]["T01"]["recipe"]["X"] = 44
            self.assertEqual(state, saved)
        scenario = fixture()
        original = deepcopy(scenario)
        snapshot = initial_state(scenario)
        snapshot["actors"]["A01"][0] = 2
        snapshot["items"]["X1"]["position"][0] = 2
        snapshot["tasks"]["T01"]["recipe"]["X"] = 88
        self.assertEqual(scenario, original)

    def test_differential_200_sequences_30_steps(self):
        sequence_count = int(os.environ.get("EVO_QA_SEQUENCE_COUNT", "200"))
        self.assertTrue(
            200 <= sequence_count <= 1000, "EVO_QA_SEQUENCE_COUNT must be between 200 and 1000"
        )
        accepted_count = rejected_count = 0
        seen_ops = set()
        for seed in range(sequence_count):
            rng = random.Random(seed)
            s = fixture()
            if seed % 4 == 1:
                s["capacity"] = 1
            elif seed % 4 == 2:
                s["width"] = 4
                s["height"] = 3
                s["actors"]["A04"] = [3, 2]
            elif seed % 4 == 3:
                s["tasks"] = {
                    "T01": {"destination": [0, 0], "recipe": {"X": 1}},
                    "T02": {"destination": [1, 0], "recipe": {"X": 1, "Y": 1}},
                }
            state, oracle = self.setup_world(s)
            for n in range(30):
                if seed % 5 == 0 and n < len(fixture("p0_solution.json")):
                    entry = fixture("p0_solution.json")[n]
                    actor, action = entry["actor_id"], entry["action"]
                else:
                    actor = rng.choice(
                        list(s["actors"]) + ["ghost"] if rng.random() < 0.10 else list(s["actors"])
                    )
                    op = rng.choice(
                        [
                            "WAIT",
                            "MOVE",
                            "MOVE",
                            "INSPECT",
                            "PICK",
                            "PICK",
                            "DROP",
                            "HANDOFF",
                            "DELIVER",
                            "BAD",
                        ]
                    )
                    item = rng.choice(list(s["items"]) + ["ghost"])
                    action = {"type": op}
                    if op == "MOVE":
                        if actor in oracle.positions and rng.random() < 0.85:
                            x, y = oracle.positions[actor]
                            dx, dy = rng.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
                            action.update(x=x + dx, y=y + dy)
                        else:
                            action.update(
                                x=rng.randrange(-1, s["width"] + 1),
                                y=rng.randrange(-1, s["height"] + 1),
                            )
                    if op in ("INSPECT", "PICK", "DROP", "HANDOFF"):
                        action["item_id"] = item
                    if op == "HANDOFF":
                        action["recipient_id"] = rng.choice(list(s["actors"]) + ["ghost"])
                    if op == "DELIVER":
                        action.update(
                            task_id=rng.choice(list(s["tasks"]) + ["ghost"]),
                            item_ids=rng.sample(list(s["items"]), rng.randint(1, len(s["items"]))),
                        )
                    if rng.random() < 0.05:
                        action["malformed"] = True
                # Determine accepted/rejected from a fresh look-ahead without mutating oracle.
                trial = deepcopy(oracle)
                expected = trial.act(actor, action)
                with self.subTest(seed=seed, step=n, actor=actor, action=action):
                    state = self.advance(state, oracle, actor, action, accepted=expected)
                if expected:
                    accepted_count += 1
                    seen_ops.add(action["type"])
                else:
                    rejected_count += 1
        self.assertEqual(accepted_count + rejected_count, sequence_count * 30)
        self.assertGreater(accepted_count, 100)
        self.assertGreater(rejected_count, 100)
        self.assertEqual(
            seen_ops, {"WAIT", "MOVE", "INSPECT", "PICK", "DROP", "HANDOFF", "DELIVER"}
        )


if __name__ == "__main__":
    unittest.main()
