"""Author smoke/regression checks; independent QA lives in its own suite."""

from copy import deepcopy
from unittest import TestCase

from evo.domain import initial_state, step, validate_state


class DomainAuthorTests(TestCase):
    def setUp(self):
        self.scenario = {
            "width": 3,
            "height": 2,
            "capacity": 2,
            "actors": {"A": [0, 0], "B": [0, 0]},
            "items": {
                "x": {"category": "X", "position": [0, 0]},
                "y": {"category": "Y", "position": [0, 0]},
                "z": {"category": "Y", "position": [0, 0]},
            },
            "tasks": {"T": {"destination": [1, 0], "recipe": {"X": 1, "Y": 1}}},
        }
        self.state = initial_state(self.scenario)

    def apply(self, actor, kind, **fields):
        before = deepcopy(self.state)
        result, event = step(self.state, actor, {"type": kind, **fields})
        self.assertEqual(self.state, before)
        self.assertTrue(event["accepted"], event)
        validate_state(result)
        self.state = result

    def reject(self, actor, action):
        before = deepcopy(self.state)
        result, event = step(self.state, actor, action)
        self.assertIsNot(result, self.state)
        self.assertFalse(event["accepted"], event)
        self.assertEqual(result, before)
        self.assertEqual(self.state, before)

    def test_valid_delivery_and_reuse(self):
        for identifier in ("x", "y"):
            self.apply("A", "INSPECT", item_id=identifier)
            self.apply("A", "PICK", item_id=identifier)
        self.reject("A", {"type": "PICK", "item_id": "z"})
        self.apply("A", "MOVE", x=1, y=0)
        self.assertIsNone(self.state["items"]["x"]["position"])
        self.reject("A", {"type": "DELIVER", "task_id": "T", "item_ids": ["x", "y"]})
        for identifier in ("x", "y"):
            self.apply("A", "DROP", item_id=identifier)
        self.reject("A", {"type": "DELIVER", "task_id": "T", "item_ids": ["x", "x"]})
        self.reject("A", {"type": "DELIVER", "task_id": "T", "item_ids": ["x"]})
        self.apply("A", "DELIVER", task_id="T", item_ids=["y", "x"])
        self.assertEqual(self.state["score"], 1)
        self.assertEqual(self.state["tasks"]["T"]["delivered_ids"], ["x", "y"])
        self.reject("A", {"type": "DELIVER", "task_id": "T", "item_ids": ["x", "y"]})
        self.reject("A", {"type": "PICK", "item_id": "x"})

    def test_handoff_and_bounds(self):
        self.apply("A", "PICK", item_id="x")
        self.reject("A", {"type": "HANDOFF", "item_id": "x", "recipient_id": "A"})
        self.apply("A", "HANDOFF", item_id="x", recipient_id="B")
        self.apply("B", "INSPECT", item_id="x")
        self.reject("A", {"type": "DROP", "item_id": "x"})
        self.apply("A", "MOVE", x=1, y=0)
        self.reject("B", {"type": "HANDOFF", "item_id": "x", "recipient_id": "A"})
        self.reject("A", {"type": "MOVE", "x": 0, "y": 1})
        self.reject("A", {"type": "MOVE", "x": 3, "y": 0})

    def test_arbitrary_invalid_json(self):
        for action in (
            None,
            False,
            1,
            [],
            {},
            {"type": []},
            {"type": {}},
            {"type": "UNKNOWN"},
            {"type": "PICK", "item_id": {}},
            {"type": "MOVE", "x": True, "y": 0},
            {"type": "WAIT", "overspecified": 1},
            {"type": "DELIVER", "task_id": "T", "item_ids": [[]]},
        ):
            with self.subTest(action=action):
                self.reject("A", action)
        self.reject([], {"type": "WAIT"})

    def test_copy_nonalias(self):
        self.scenario["actors"]["A"][0] = 1
        self.assertEqual(self.state["actors"]["A"], [0, 0])
        clone, _ = step(self.state, "A", {"type": "WAIT"})
        clone["actors"]["A"][0] = 2
        self.assertEqual(self.state["actors"]["A"], [0, 0])

    def test_corruption(self):
        corruptions = [
            ("score", 0.0),
            ("width", True),
            ("actors", {"A": [5, 0]}),
            ("tasks", {"T": {"destination": [1, 0], "recipe": {}, "delivered_ids": []}}),
        ]
        for key, value in corruptions:
            with self.subTest(key=key):
                broken = deepcopy(self.state)
                broken[key] = value
                with self.assertRaises(ValueError):
                    validate_state(broken)

        state = deepcopy(self.state)
        state["items"]["x"].update(delivered=True, inspected=True, position=None)
        with self.assertRaises(ValueError):
            validate_state(state)

    def test_invalid_scenarios(self):
        for key, value in (
            ("items", None),
            ("actors", {"A": [False, 0]}),
            ("tasks", {"T": {"destination": [1, 0], "recipe": {"X": True}}}),
            ("width", 0),
        ):
            with self.subTest(key=key):
                scenario = deepcopy(self.scenario)
                scenario[key] = value
                with self.assertRaises(ValueError):
                    initial_state(scenario)
