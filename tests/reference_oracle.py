"""Independent, deliberately small reference semantics for the P0 contract.

This module does not import or inspect evo.domain. Its internal representation is
not the public state shape: items are locations tagged as floor/hand/spent.
Only public snapshots are used for differential comparison.
"""

from collections import Counter
from copy import deepcopy

ARGUMENTS = {
    "WAIT": set(),
    "MOVE": {"x", "y"},
    "INSPECT": {"item_id"},
    "PICK": {"item_id"},
    "DROP": {"item_id"},
    "HANDOFF": {"item_id", "recipient_id"},
    "DELIVER": {"task_id", "item_ids"},
}


class Oracle:
    def __init__(self, scenario):
        self.width = scenario["width"]
        self.height = scenario["height"]
        self.capacity = scenario["capacity"]
        self.positions = {k: tuple(v) for k, v in scenario["actors"].items()}
        self.categories = {k: v["category"] for k, v in scenario["items"].items()}
        self.locations = {k: ("floor", *v["position"]) for k, v in scenario["items"].items()}
        self.seen = set()
        self.tasks = deepcopy(scenario["tasks"])
        self.done = {}

    def snapshot(self):
        items = {}
        for name, loc in self.locations.items():
            items[name] = {
                "category": self.categories[name],
                "position": list(loc[1:]) if loc[0] == "floor" else None,
                "holder": loc[1] if loc[0] == "hand" else None,
                "inspected": name in self.seen,
                "delivered": loc[0] == "spent",
            }
        return {
            "width": self.width,
            "height": self.height,
            "capacity": self.capacity,
            "actors": {k: list(v) for k, v in self.positions.items()},
            "items": items,
            "tasks": {
                k: {**deepcopy(v), "delivered_ids": sorted(self.done.get(k, []))}
                for k, v in self.tasks.items()
            },
            "score": len(self.done),
        }

    def floor_at(self, actor, item):
        return self.locations.get(item) == ("floor", *self.positions[actor])

    def carried(self, actor):
        return [k for k, where in self.locations.items() if where == ("hand", actor)]

    @staticmethod
    def id_string(value):
        return isinstance(value, str) and len(value) > 0

    def act(self, actor, action):
        """Apply one proposal, returning bool. Rejections leave oracle unchanged."""
        if (
            not isinstance(actor, str)
            or actor not in self.positions
            or not isinstance(action, dict)
        ):
            return False
        op = action.get("type")
        if not isinstance(op, str) or op not in ARGUMENTS:
            return False
        if set(action) != ARGUMENTS[op] | {"type"}:
            return False
        for key in ("item_id", "task_id", "recipient_id"):
            if key in action and not self.id_string(action[key]):
                return False
        if op == "WAIT":
            return True
        if op == "MOVE":
            x, y = action["x"], action["y"]
            if type(x) is not int or type(y) is not int:
                return False
            if not (0 <= x < self.width and 0 <= y < self.height):
                return False
            u, v = self.positions[actor]
            if abs(x - u) + abs(y - v) != 1:
                return False
            self.positions[actor] = (x, y)
            return True
        if op == "DELIVER":
            task, ids = action["task_id"], action["item_ids"]
            if task not in self.tasks or task in self.done:
                return False
            if not isinstance(ids, list) or not ids or not all(self.id_string(i) for i in ids):
                return False
            if len(ids) != len(set(ids)) or any(i not in self.locations for i in ids):
                return False
            request = self.tasks[task]
            if tuple(request["destination"]) != self.positions[actor]:
                return False
            if any(i not in self.seen or not self.floor_at(actor, i) for i in ids):
                return False
            if Counter(self.categories[i] for i in ids) != Counter(request["recipe"]):
                return False
            for i in ids:
                self.locations[i] = ("spent",)
            self.done[task] = list(ids)
            return True
        item = action["item_id"]
        if item not in self.locations:
            return False
        held = self.locations[item] == ("hand", actor)
        if op == "INSPECT":
            if not (held or self.floor_at(actor, item)):
                return False
            self.seen.add(item)
        elif op == "PICK":
            if not self.floor_at(actor, item) or len(self.carried(actor)) >= self.capacity:
                return False
            self.locations[item] = ("hand", actor)
        elif op == "DROP":
            if not held:
                return False
            self.locations[item] = ("floor", *self.positions[actor])
        elif op == "HANDOFF":
            recipient = action["recipient_id"]
            if (
                not held
                or recipient == actor
                or recipient not in self.positions
                or self.positions[recipient] != self.positions[actor]
                or len(self.carried(recipient)) >= self.capacity
            ):
                return False
            self.locations[item] = ("hand", recipient)
        else:
            raise AssertionError("Unexpected operation in reference semantics")
        return True
