"""JSON data walked without recursion, and the one nesting limit of the contract.

contracts/CONTROL_G01.md section 10. A depth counts containers, lists and
objects. Nothing here uses the Python stack in proportion to a value, so the
limit is the same whoever calls and however deep the caller already is.
"""

from __future__ import annotations

import json
from json.encoder import encode_basestring
from typing import Any

# Containers in one proposed action, the action itself included.
MAX_ACTION_DEPTH = 1000
# The same limit seen from the documents that carry an action.
EVENT_DEPTH = MAX_ACTION_DEPTH + 1  # event > action
PLANS_DEPTH = MAX_ACTION_DEPTH + 2  # plans > turns of an actor > action
DOCUMENT_DEPTH = MAX_ACTION_DEPTH + 3  # v1 document > events > event > action
SEALED_DEPTH = MAX_ACTION_DEPTH + 4  # control record or bound export > ... > action

_SCALARS = frozenset({str, int, float, bool, type(None)})


class TooDeep(ValueError):
    """More nested containers than the contract accepts."""

    def __init__(self) -> None:
        super().__init__("input JSON is nested too deeply")


def check_json(value: Any, limit: int) -> None:
    """Refuse values that are not JSON data, or nest more than `limit` containers.

    Depth first: the container pushed last is the next one opened, so a value
    that contains itself passes the limit after `limit` steps.
    """
    kind = type(value)
    if kind is not dict and kind is not list:
        if kind not in _SCALARS:
            raise ValueError("Value is not JSON data")
        return
    pending = [(value, 1)]
    while pending:
        container, depth = pending.pop()
        if depth > limit:
            raise TooDeep
        if type(container) is dict:
            for key in container:
                if type(key) is not str:
                    raise ValueError("Value is not JSON data")
            container = container.values()
        for entry in container:
            kind = type(entry)
            if kind is dict or kind is list:
                pending.append((entry, depth + 1))
            elif kind not in _SCALARS:
                raise ValueError("Value is not JSON data")


def copy_json(value: Any) -> Any:
    """An independent copy of checked JSON data; objects keep their key order."""
    if type(value) is not dict and type(value) is not list:
        return value
    root = value.copy()
    pending = [root]
    while pending:
        container = pending.pop()
        entries = container.items() if type(container) is dict else enumerate(container)
        for key, entry in entries:
            if type(entry) is dict or type(entry) is list:
                container[key] = child = entry.copy()
                pending.append(child)
    return root


def indented(value: Any) -> str:
    """The text of json.dumps(value, ensure_ascii=False, indent=2), for checked data.

    The standard library writes indented text with one Python frame per level.
    """
    scalar = json.JSONEncoder(ensure_ascii=False).encode
    parts: list[str] = []
    # Text to write as it is, or (value, level) still to be written.
    pending: list = [(value, 0)]
    while pending:
        item = pending.pop()
        if type(item) is str:
            parts.append(item)
            continue
        node, level = item
        if type(node) is dict and node:
            opening, closing = "{", "}"
            entries = [(f"{encode_basestring(key)}: ", entry) for key, entry in node.items()]
        elif type(node) is list and node:
            opening, closing = "[", "]"
            entries = [("", entry) for entry in node]
        else:  # a scalar or an empty container, written on one line
            parts.append(scalar(node))
            continue
        inner = "\n" + "  " * (level + 1)
        parts.append(opening)
        pending.append("\n" + "  " * level + closing)
        for index in range(len(entries) - 1, -1, -1):
            prefix, entry = entries[index]
            pending.append((entry, level + 1))
            pending.append(f"{',' if index else ''}{inner}{prefix}")
    return "".join(parts)
