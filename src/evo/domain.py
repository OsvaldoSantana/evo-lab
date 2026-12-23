"""Pure, deterministic kernel for the bounded EVO P0 logistics simulation."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from typing import Any

_SCENARIO_KEYS = {"width", "height", "capacity", "actors", "items", "tasks"}
_STATE_KEYS = _SCENARIO_KEYS | {"score"}
_ITEM_KEYS = {"category", "position", "holder", "inspected", "delivered"}
_TASK_KEYS = {"destination", "recipe", "delivered_ids"}
_ACTION_KEYS = {
    "WAIT": {"type"},
    "MOVE": {"type", "x", "y"},
    "INSPECT": {"type", "item_id"},
    "PICK": {"type", "item_id"},
    "DROP": {"type", "item_id"},
    "HANDOFF": {"type", "item_id", "recipient_id"},
    "DELIVER": {"type", "task_id", "item_ids"},
}


def _require(condition: bool, explanation: str) -> None:
    if not condition:
        raise ValueError(explanation)


def _keys(value: Any, required: set[str]) -> bool:
    return isinstance(value, dict) and value.keys() == required


def _identifier(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _integer(value: Any) -> bool:
    return type(value) is int


def _position(value: Any, width: int, height: int) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and _integer(value[0])
        and _integer(value[1])
        and 0 <= value[0] < width
        and 0 <= value[1] < height
    )


def _bounded_map(value: Any, maximum: int) -> bool:
    return (
        isinstance(value, dict)
        and 1 <= len(value) <= maximum
        and all(_identifier(key) for key in value)
    )


def _recipe(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and bool(value)
        and all(
            _identifier(category) and _integer(count) and count > 0
            for category, count in value.items()
        )
    )


def _unique_ids(value: Any, *, nonempty: bool = False) -> bool:
    # Check scalar types before hashing; JSON may contain nested lists/maps.
    return (
        isinstance(value, list)
        and (not nonempty or bool(value))
        and all(_identifier(identifier) for identifier in value)
        and len(set(value)) == len(value)
    )


def _shape(state: dict, expected_keys: set[str]) -> None:
    """Validate common bounds and collection IDs before accessing entries."""
    _require(_keys(state, expected_keys), "Invalid top-level schema")
    _require(
        _integer(state["width"]) and 1 <= state["width"] <= 100,
        "Invalid width",
    )
    _require(
        _integer(state["height"]) and 1 <= state["height"] <= 100,
        "Invalid height",
    )
    _require(
        _integer(state["capacity"]) and 1 <= state["capacity"] <= 10,
        "Invalid capacity",
    )
    _require(_bounded_map(state["actors"], 100), "Invalid actors")
    _require(_bounded_map(state["items"], 1000), "Invalid items")
    _require(_bounded_map(state["tasks"], 100), "Invalid tasks")
    for actor_id, position in state["actors"].items():
        _require(
            _position(position, state["width"], state["height"]),
            f"Invalid actor position: {actor_id}",
        )


def initial_state(scenario: dict) -> dict:
    """Create an independent, validated initial snapshot from a scenario."""
    _shape(scenario, _SCENARIO_KEYS)
    for item_id, item in scenario["items"].items():
        _require(_keys(item, {"category", "position"}), f"Invalid item: {item_id}")
        _require(_identifier(item["category"]), f"Invalid category: {item_id}")
        _require(
            _position(item["position"], scenario["width"], scenario["height"]),
            f"Invalid item position: {item_id}",
        )
    for task_id, task in scenario["tasks"].items():
        _require(_keys(task, {"destination", "recipe"}), f"Invalid task: {task_id}")
        _require(
            _position(task["destination"], scenario["width"], scenario["height"]),
            f"Invalid task destination: {task_id}",
        )
        _require(_recipe(task["recipe"]), f"Invalid task recipe: {task_id}")

    state = deepcopy(scenario)
    for item in state["items"].values():
        item.update(holder=None, inspected=False, delivered=False)
    for task in state["tasks"].values():
        task["delivered_ids"] = []
    state["score"] = 0
    validate_state(state)
    return state


def validate_state(state: dict) -> None:
    """Reject snapshots inconsistent with P0's schema and conservation rules."""
    _shape(state, _STATE_KEYS)
    _require(_integer(state["score"]) and state["score"] >= 0, "Invalid score")
    actors = state["actors"]
    items = state["items"]
    holder_counts: Counter[str] = Counter()
    delivered_items: set[str] = set()

    for item_id, item in items.items():
        _require(_keys(item, _ITEM_KEYS), f"Invalid item: {item_id}")
        _require(_identifier(item["category"]), f"Invalid category: {item_id}")
        _require(type(item["inspected"]) is bool, f"Invalid inspected: {item_id}")
        _require(type(item["delivered"]) is bool, f"Invalid delivered: {item_id}")
        if item["delivered"]:
            _require(
                item["holder"] is None and item["position"] is None and item["inspected"],
                f"Invalid delivered item: {item_id}",
            )
            delivered_items.add(item_id)
        elif item["holder"] is None:
            _require(
                _position(item["position"], state["width"], state["height"]),
                f"Invalid ground item: {item_id}",
            )
        else:
            _require(
                _identifier(item["holder"])
                and item["holder"] in actors
                and item["position"] is None,
                f"Invalid custody: {item_id}",
            )
            holder_counts[item["holder"]] += 1
    _require(
        all(count <= state["capacity"] for count in holder_counts.values()),
        "Capacity exceeded",
    )

    claimed_items: set[str] = set()
    completed = 0
    for task_id, task in state["tasks"].items():
        _require(_keys(task, _TASK_KEYS), f"Invalid task: {task_id}")
        _require(
            _position(task["destination"], state["width"], state["height"]),
            f"Invalid task destination: {task_id}",
        )
        _require(_recipe(task["recipe"]), f"Invalid task recipe: {task_id}")
        identifiers = task["delivered_ids"]
        _require(_unique_ids(identifiers), f"Invalid delivered_ids: {task_id}")
        _require(identifiers == sorted(identifiers), f"Unsorted delivered_ids: {task_id}")
        if identifiers:
            _require(
                all(item_id in delivered_items for item_id in identifiers),
                f"Task references non-delivered item: {task_id}",
            )
            _require(
                not claimed_items.intersection(identifiers),
                f"Item claimed by multiple tasks: {task_id}",
            )
            _require(
                Counter(items[item_id]["category"] for item_id in identifiers) == task["recipe"],
                f"Wrong delivered recipe: {task_id}",
            )
            claimed_items.update(identifiers)
            completed += 1
    _require(claimed_items == delivered_items, "Unclaimed delivered items")
    _require(state["score"] == completed, "Score differs from completed tasks")


def _schema_type(action: Any) -> str:
    if isinstance(action, dict):
        kind = action.get("type")
        if isinstance(kind, str) and kind in _ACTION_KEYS:
            return kind
    return "UNKNOWN"


def _action_schema(action: Any, kind: str) -> bool:
    if kind == "UNKNOWN" or not _keys(action, _ACTION_KEYS[kind]):
        return False
    if kind == "MOVE":
        return _integer(action["x"]) and _integer(action["y"])
    if kind in {"INSPECT", "PICK", "DROP"}:
        return _identifier(action["item_id"])
    if kind == "HANDOFF":
        return _identifier(action["item_id"]) and _identifier(action["recipient_id"])
    if kind == "DELIVER":
        return _identifier(action["task_id"]) and _unique_ids(action["item_ids"], nonempty=True)
    return True


def _event(kind: str, reason: str) -> dict:
    return {"accepted": reason == "OK", "reason": reason, "type": kind}


def _carrying(state: dict, actor_id: str) -> int:
    return sum(item["holder"] == actor_id for item in state["items"].values())


def _ground_at(item: dict, position: list[int]) -> bool:
    return not item["delivered"] and item["holder"] is None and item["position"] == position


def _deliver(state: dict, position: list[int], action: dict) -> str:
    task = state["tasks"].get(action["task_id"])
    if task is None:
        return "UNKNOWN_TASK"
    if task["delivered_ids"]:
        return "ALREADY_DELIVERED"
    if position != task["destination"]:
        return "WRONG_DESTINATION"
    identifiers = action["item_ids"]
    selected = [state["items"].get(item_id) for item_id in identifiers]
    if any(item is None for item in selected):
        return "UNKNOWN_ITEM"
    if not all(_ground_at(item, position) and item["inspected"] for item in selected):
        return "NOT_AVAILABLE"
    if Counter(item["category"] for item in selected) != task["recipe"]:
        return "WRONG_RECIPE"

    for item in selected:
        item.update(delivered=True, holder=None, position=None)
    task["delivered_ids"] = sorted(identifiers)
    state["score"] = sum(bool(task["delivered_ids"]) for task in state["tasks"].values())
    return "OK"


def _apply(state: dict, actor_id: str, action: dict, kind: str) -> str:
    """Apply an already schema-checked action to a private snapshot."""
    position = state["actors"][actor_id]
    if kind == "WAIT":
        return "OK"
    if kind == "MOVE":
        destination = [action["x"], action["y"]]
        if not _position(destination, state["width"], state["height"]):
            return "OUT_OF_BOUNDS"
        if sum(abs(a - b) for a, b in zip(position, destination)) != 1:
            return "NOT_ADJACENT"
        state["actors"][actor_id] = destination
        return "OK"
    if kind == "DELIVER":
        return _deliver(state, position, action)

    item = state["items"].get(action["item_id"])
    if item is None:
        return "UNKNOWN_ITEM"
    if item["delivered"]:
        return "ALREADY_DELIVERED"
    if kind == "INSPECT":
        if not (_ground_at(item, position) or item["holder"] == actor_id):
            return "NOT_AVAILABLE"
        item["inspected"] = True
        return "OK"
    if kind == "PICK":
        if not _ground_at(item, position):
            return "NOT_AVAILABLE"
        if _carrying(state, actor_id) >= state["capacity"]:
            return "CAPACITY"
        item.update(holder=actor_id, position=None)
        return "OK"

    if item["holder"] != actor_id:
        return "NOT_HELD"
    if kind == "DROP":
        item.update(holder=None, position=position.copy())
        return "OK"
    # HANDOFF: schema and kind are known; prior branches were exhaustive.
    recipient = action["recipient_id"]
    if recipient not in state["actors"]:
        return "UNKNOWN_RECIPIENT"
    if recipient == actor_id or state["actors"][recipient] != position:
        return "NOT_AVAILABLE"
    if _carrying(state, recipient) >= state["capacity"]:
        return "CAPACITY"
    item["holder"] = recipient
    return "OK"


def step(state: dict, actor_id: str, action: dict) -> tuple[dict, dict]:
    """Return a new validated snapshot and outcome, even for invalid actions."""
    validate_state(state)
    snapshot = deepcopy(state)
    kind = _schema_type(action)
    if not _identifier(actor_id) or actor_id not in state["actors"]:
        return snapshot, _event(kind, "UNKNOWN_ACTOR")
    if not _action_schema(action, kind):
        return snapshot, _event(kind, "INVALID_SCHEMA")
    reason = _apply(snapshot, actor_id, action, kind)
    if reason != "OK":
        # Defensive rollback: rejected actions must leave no material change.
        return deepcopy(state), _event(kind, reason)
    validate_state(snapshot)
    return snapshot, _event(kind, reason)
