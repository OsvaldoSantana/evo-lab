"""P0 domain rules: which input is refused and under which recorded code.

`reason` must be a stable code (contracts/P0.md): it is written into every event
and hashed, so a different word for the same refusal breaks recorded runs.
"""

from __future__ import annotations

from copy import deepcopy
import unittest

from evo.domain import initial_state, step, validate_state

SCENARIO = {
    "width": 3,
    "height": 2,
    "capacity": 1,
    "actors": {"A": [0, 0], "B": [0, 0], "C": [2, 1]},
    "items": {
        "x": {"category": "X", "position": [0, 0]},
        "y": {"category": "Y", "position": [0, 0]},
        "far": {"category": "X", "position": [2, 0]},
    },
    "tasks": {"T": {"destination": [0, 0], "recipe": {"X": 1}}},
}

WELL_FORMED = {
    "MOVE": {"x": 1, "y": 0},
    "INSPECT": {"item_id": "x"},
    "PICK": {"item_id": "x"},
    "DROP": {"item_id": "x"},
    "HANDOFF": {"item_id": "x", "recipient_id": "B"},
    "DELIVER": {"task_id": "T", "item_ids": ["x"]},
}
WRONG_TYPE = {
    "x": "1",
    "y": True,
    "item_id": 1,
    "recipient_id": "",
    "task_id": None,
    "item_ids": "x",
}


def act(state: dict, actor: str, kind: str, **fields) -> tuple[dict, dict]:
    return step(state, actor, {"type": kind, **fields})


def after(state: dict, *actions: tuple) -> dict:
    """Apply accepted actions, given as (actor, type, fields)."""
    for actor, kind, fields in actions:
        state, event = act(state, actor, kind, **fields)
        assert event["accepted"], (actor, kind, fields, event)
    return state


class ReasonCodes(unittest.TestCase):
    def setUp(self) -> None:
        self.start = initial_state(SCENARIO)

    def assertRefused(self, state: dict, actor: str, action: object, reason: str) -> None:
        before = deepcopy(state)
        result, event = step(state, actor, action)
        kind = action.get("type") if isinstance(action, dict) else None
        expected_type = kind if kind in {"WAIT", *WELL_FORMED} else "UNKNOWN"
        self.assertEqual(event, {"accepted": False, "reason": reason, "type": expected_type})
        self.assertEqual(result, before)
        self.assertEqual(state, before)

    def test_every_field_of_every_action_has_a_strict_type(self) -> None:
        for kind, fields in WELL_FORMED.items():
            for name in fields:
                with self.subTest(kind=kind, field=name):
                    action = {"type": kind, **fields, name: WRONG_TYPE[name]}
                    self.assertRefused(self.start, "A", action, "INVALID_SCHEMA")

    def test_delivery_needs_at_least_one_item_and_no_repeat(self) -> None:
        for item_ids in ([], ["x", "x"], [1]):
            with self.subTest(item_ids=item_ids):
                action = {"type": "DELIVER", "task_id": "T", "item_ids": item_ids}
                self.assertRefused(self.start, "A", action, "INVALID_SCHEMA")

    def test_unknown_actor_is_named_before_the_action_is_read(self) -> None:
        for actor in ("Z", "", None, 1):
            with self.subTest(actor=actor):
                self.assertRefused(self.start, actor, {"type": "WAIT"}, "UNKNOWN_ACTOR")

    def test_movement_refusals(self) -> None:
        self.assertRefused(self.start, "A", {"type": "MOVE", "x": -1, "y": 0}, "OUT_OF_BOUNDS")
        self.assertRefused(self.start, "A", {"type": "MOVE", "x": 1, "y": 1}, "NOT_ADJACENT")
        self.assertRefused(self.start, "A", {"type": "MOVE", "x": 0, "y": 0}, "NOT_ADJACENT")

    def test_item_refusals(self) -> None:
        holding = after(self.start, ("A", "PICK", {"item_id": "x"}))
        cases = [
            (self.start, "A", "INSPECT", {"item_id": "none"}, "UNKNOWN_ITEM"),
            (self.start, "A", "INSPECT", {"item_id": "far"}, "NOT_AVAILABLE"),
            (holding, "B", "INSPECT", {"item_id": "x"}, "NOT_AVAILABLE"),
            (self.start, "A", "PICK", {"item_id": "far"}, "NOT_AVAILABLE"),
            (holding, "A", "PICK", {"item_id": "y"}, "CAPACITY"),
            (self.start, "A", "DROP", {"item_id": "x"}, "NOT_HELD"),
            (self.start, "A", "HANDOFF", {"item_id": "x", "recipient_id": "B"}, "NOT_HELD"),
            (holding, "A", "HANDOFF", {"item_id": "x", "recipient_id": "Z"}, "UNKNOWN_RECIPIENT"),
            (holding, "A", "HANDOFF", {"item_id": "x", "recipient_id": "A"}, "NOT_AVAILABLE"),
            (holding, "A", "HANDOFF", {"item_id": "x", "recipient_id": "C"}, "NOT_AVAILABLE"),
        ]
        for state, actor, kind, fields, reason in cases:
            with self.subTest(kind=kind, reason=reason, fields=fields):
                self.assertRefused(state, actor, {"type": kind, **fields}, reason)

    def test_a_full_recipient_cannot_receive(self) -> None:
        both = after(self.start, ("A", "PICK", {"item_id": "x"}), ("B", "PICK", {"item_id": "y"}))
        action = {"type": "HANDOFF", "item_id": "x", "recipient_id": "B"}
        self.assertRefused(both, "A", action, "CAPACITY")

    def test_delivery_refusals(self) -> None:
        inspected = after(
            self.start, ("A", "INSPECT", {"item_id": "x"}), ("A", "INSPECT", {"item_id": "y"})
        )

        def deliver(*items: str, task: str = "T") -> dict:
            return {"type": "DELIVER", "task_id": task, "item_ids": list(items)}

        self.assertRefused(inspected, "A", deliver("x", task="none"), "UNKNOWN_TASK")
        self.assertRefused(inspected, "C", deliver("x"), "WRONG_DESTINATION")
        self.assertRefused(inspected, "A", deliver("none"), "UNKNOWN_ITEM")
        self.assertRefused(self.start, "A", deliver("x"), "NOT_AVAILABLE")  # not inspected
        self.assertRefused(inspected, "A", deliver("y"), "WRONG_RECIPE")

        done = after(inspected, ("A", "DELIVER", {"task_id": "T", "item_ids": ["x"]}))
        self.assertRefused(done, "A", deliver("x"), "ALREADY_DELIVERED")
        for kind in ("INSPECT", "PICK", "DROP"):
            with self.subTest(after_delivery=kind):
                self.assertRefused(done, "A", {"type": kind, "item_id": "x"}, "ALREADY_DELIVERED")

    def test_a_delivered_item_has_no_holder_and_no_position(self) -> None:
        done = after(
            self.start,
            ("A", "INSPECT", {"item_id": "x"}),
            ("A", "DELIVER", {"task_id": "T", "item_ids": ["x"]}),
        )
        self.assertEqual(
            done["items"]["x"],
            {
                "category": "X",
                "position": None,
                "holder": None,
                "inspected": True,
                "delivered": True,
            },
        )
        self.assertEqual(done["score"], 1)
        validate_state(done)


if __name__ == "__main__":
    unittest.main()
