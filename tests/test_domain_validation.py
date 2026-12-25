"""P0 schema and conservation rules: each bad input is refused for its own reason.

A test that only expects `ValueError` passes even when the intended rule is gone
and another one happens to reject the input, so every case names its rule.
"""

from __future__ import annotations

from copy import deepcopy
import re
import unittest

from evo.domain import initial_state, step, validate_state

SCENARIO = {
    "width": 3,
    "height": 2,
    "capacity": 2,
    "actors": {"A": [0, 0], "B": [1, 1]},
    "items": {
        "x": {"category": "X", "position": [0, 0]},
        "y": {"category": "Y", "position": [0, 0]},
    },
    "tasks": {
        "T": {"destination": [0, 0], "recipe": {"X": 1}},
        "U": {"destination": [0, 0], "recipe": {"Y": 1}},
    },
}
REMOVE = object()


def changed(document: dict, path: tuple, value: object) -> dict:
    copy = deepcopy(document)
    target = copy
    for key in path[:-1]:
        target = target[key]
    if value is REMOVE:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return copy


def delivered_state() -> dict:
    state = initial_state(SCENARIO)
    for action in (
        {"type": "INSPECT", "item_id": "x"},
        {"type": "DELIVER", "task_id": "T", "item_ids": ["x"]},
    ):
        state, event = step(state, "A", action)
        assert event["accepted"], event
    return state


class Refusal(unittest.TestCase):
    def assertRefused(self, function, document: object, message: str) -> None:
        with self.assertRaisesRegex(ValueError, f"^{re.escape(message)}$"):
            function(document)


class Scenario(Refusal):
    def refused(self, cases: list[tuple]) -> None:
        for path, value, message in cases:
            with self.subTest(path=path, value=repr(value)[:40]):
                self.assertRefused(initial_state, changed(SCENARIO, path, value), message)

    def test_dimensions_and_capacity(self) -> None:
        cases = [(("width",), bad, "Invalid width") for bad in (0, 101, True, "3", 3.0)]
        cases += [(("height",), bad, "Invalid height") for bad in (0, 101, False, "2", None)]
        cases += [(("capacity",), bad, "Invalid capacity") for bad in (0, 11, True, "2")]
        self.refused(cases)

    def test_dimensions_and_capacity_accept_their_limits(self) -> None:
        small = {
            "width": 1,
            "height": 1,
            "capacity": 1,
            "actors": {"A": [0, 0]},
            "items": {"x": {"category": "X", "position": [0, 0]}},
            "tasks": {"T": {"destination": [0, 0], "recipe": {"X": 1}}},
        }
        large = changed(changed(small, ("width",), 100), ("height",), 100)
        large = changed(changed(large, ("capacity",), 10), ("actors", "A"), [99, 99])
        for scenario in (small, large):
            self.assertEqual(initial_state(scenario)["width"], scenario["width"])

    def test_collection_sizes_and_identifiers(self) -> None:
        item = {"category": "X", "position": [0, 0]}
        task = {"destination": [0, 0], "recipe": {"X": 1}}
        cases = [
            (("actors",), {}, "Invalid actors"),
            (("actors",), {f"a{n}": [0, 0] for n in range(101)}, "Invalid actors"),
            (("actors",), {"": [0, 0]}, "Invalid actors"),
            (("actors",), [["A", [0, 0]]], "Invalid actors"),
            (("items",), {}, "Invalid items"),
            (("items",), {f"i{n}": item for n in range(1001)}, "Invalid items"),
            (("tasks",), {}, "Invalid tasks"),
            (("tasks",), {f"t{n}": task for n in range(101)}, "Invalid tasks"),
        ]
        self.refused(cases)
        full = changed(SCENARIO, ("actors",), {f"a{n}": [0, 0] for n in range(100)})
        full = changed(full, ("items",), {f"i{n}": item for n in range(1000)})
        full = changed(full, ("tasks",), {f"t{n}": task for n in range(100)})
        state = initial_state(full)
        sizes = (len(state["actors"]), len(state["items"]), len(state["tasks"]))
        self.assertEqual(sizes, (100, 1000, 100))

    def test_positions(self) -> None:
        bad = ([3, 0], [0, 2], [-1, 0], [0, -1], [0], [0, 0, 0], (0, 0), [True, 0], [0, 1.0])
        for position in bad:
            self.refused(
                [
                    (("actors", "A"), position, "Invalid actor position: A"),
                    (("items", "x", "position"), position, "Invalid item position: x"),
                    (("tasks", "T", "destination"), position, "Invalid task destination: T"),
                ]
            )

    def test_entries(self) -> None:
        self.refused(
            [
                (("extra",), 1, "Invalid top-level schema"),
                (("width",), REMOVE, "Invalid top-level schema"),
                (("items", "x", "holder"), None, "Invalid item: x"),
                (("items", "x", "category"), "", "Invalid category: x"),
                (("items", "x", "category"), 1, "Invalid category: x"),
                (("tasks", "T", "delivered_ids"), [], "Invalid task: T"),
                (("tasks", "T", "recipe"), {}, "Invalid task recipe: T"),
                (("tasks", "T", "recipe"), {"X": 0}, "Invalid task recipe: T"),
                (("tasks", "T", "recipe"), {"X": True}, "Invalid task recipe: T"),
                (("tasks", "T", "recipe"), {"": 1}, "Invalid task recipe: T"),
                (("tasks", "T", "recipe"), [["X", 1]], "Invalid task recipe: T"),
            ]
        )


class Snapshot(Refusal):
    def refused(self, state: dict, cases: list[tuple]) -> None:
        for path, value, message in cases:
            with self.subTest(path=path, value=repr(value)[:40]):
                self.assertRefused(validate_state, changed(state, path, value), message)

    def test_score_and_top_level(self) -> None:
        state = initial_state(SCENARIO)
        self.refused(
            state,
            [
                (("score",), -1, "Invalid score"),
                (("score",), False, "Invalid score"),
                (("score",), "0", "Invalid score"),
                (("score",), 1, "Score differs from completed tasks"),
                (("score",), REMOVE, "Invalid top-level schema"),
                (("width",), 0, "Invalid width"),
            ],
        )

    def test_items(self) -> None:
        state = initial_state(SCENARIO)
        self.refused(
            state,
            [
                (("items", "x", "delivered"), REMOVE, "Invalid item: x"),
                (("items", "x", "category"), "", "Invalid category: x"),
                (("items", "x", "inspected"), 0, "Invalid inspected: x"),
                (("items", "x", "delivered"), 0, "Invalid delivered: x"),
                (("items", "x", "position"), None, "Invalid ground item: x"),
                (("items", "x", "position"), [9, 9], "Invalid ground item: x"),
                (("items", "x", "holder"), "A", "Invalid custody: x"),
                (
                    ("items", "x"),
                    {**state["items"]["x"], "holder": "Z", "position": None},
                    "Invalid custody: x",
                ),
                (
                    ("items", "x"),
                    {**state["items"]["x"], "holder": "", "position": None},
                    "Invalid custody: x",
                ),
            ],
        )

    def test_capacity_counts_what_each_actor_holds(self) -> None:
        held = {**initial_state(SCENARIO)["items"]["x"], "holder": "A", "position": None}
        state = changed(initial_state(SCENARIO), ("items", "x"), held)
        state = changed(state, ("items", "y"), {**held, "category": "Y"})
        validate_state(state)  # two held, capacity two
        self.assertRefused(validate_state, changed(state, ("capacity",), 1), "Capacity exceeded")

    def test_a_delivered_item_is_inspected_and_nowhere(self) -> None:
        state = delivered_state()
        validate_state(state)
        self.refused(
            state,
            [
                (("items", "x", "inspected"), False, "Invalid delivered item: x"),
                (("items", "x", "holder"), "A", "Invalid delivered item: x"),
                (("items", "x", "position"), [0, 0], "Invalid delivered item: x"),
            ],
        )

    def test_tasks_and_delivered_items_agree(self) -> None:
        state = delivered_state()
        self.refused(
            state,
            [
                (("tasks", "T", "extra"), 1, "Invalid task: T"),
                (("tasks", "T", "destination"), [9, 0], "Invalid task destination: T"),
                (("tasks", "T", "recipe"), {}, "Invalid task recipe: T"),
                (("tasks", "T", "delivered_ids"), "x", "Invalid delivered_ids: T"),
                (("tasks", "T", "delivered_ids"), ["x", "x"], "Invalid delivered_ids: T"),
                (("tasks", "T", "delivered_ids"), [1], "Invalid delivered_ids: T"),
                (("tasks", "T", "delivered_ids"), ["y", "x"], "Unsorted delivered_ids: T"),
                (("tasks", "T", "delivered_ids"), ["y"], "Task references non-delivered item: T"),
                (("tasks", "T", "recipe"), {"X": 2}, "Wrong delivered recipe: T"),
                (("tasks", "U", "delivered_ids"), ["x"], "Item claimed by multiple tasks: U"),
                (("tasks", "T", "delivered_ids"), [], "Unclaimed delivered items"),
                (("score",), 2, "Score differs from completed tasks"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
