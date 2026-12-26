"""Finite scripted scheduler and replay of confirmed world transitions."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from random import Random
from typing import Any, Iterator

from evo.domain import initial_state, step, validate_state


def _require_json(value: Any) -> None:
    if value is None or type(value) in (str, int, float, bool):
        return
    if type(value) is list:
        for element in value:
            _require_json(element)
        return
    if type(value) is dict and all(type(key) is str for key in value):
        for element in value.values():
            _require_json(element)
        return
    raise ValueError("non-JSON value")


def _canonical(value: Any) -> bytes:
    try:
        _require_json(value)
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("invalid canonical JSON") from exc


def state_hash(state: dict) -> str:
    """Hash canonical JSON, not a proof of authenticity."""
    return hashlib.sha256(_canonical(state)).hexdigest()


def _settings(seed: int, max_rounds: int, stop_after: int | None) -> None:
    if type(seed) is not int or type(max_rounds) is not int or not 1 <= max_rounds <= 1000:
        raise ValueError("invalid seed or round limit")
    if stop_after is not None and (type(stop_after) is not int or stop_after < 0):
        raise ValueError("invalid stop_after")


def _round_order(rng: Random, actors: dict) -> list[str]:
    """Draw one round's turns; the only use the schedule makes of its generator."""
    order = sorted(actors)
    rng.shuffle(order)
    return order


def _schedule(actors: dict, seed: int, max_rounds: int) -> Iterator[tuple[int, str]]:
    rng = Random(seed)
    for round_no in range(1, max_rounds + 1):
        for actor in _round_order(rng, actors):
            yield round_no, actor


def _completed(state: dict) -> bool:
    return state["score"] == len(state["tasks"])


def _check_plans(plans: dict, state: dict) -> None:
    if not isinstance(plans, dict) or any(
        actor not in state["actors"] or not isinstance(actions, list)
        for actor, actions in plans.items()
    ):
        raise ValueError("invalid scripted plans")
    # Script is inert JSON. Validate serializability before executing the run.
    _canonical(plans)


def _proposal(plans: dict, round_no: int, actor: str) -> Any:
    actions = plans.get(actor, [])
    return deepcopy(actions[round_no - 1]) if round_no <= len(actions) else {"type": "WAIT"}


def _opportunity(state: dict, proposal: Any, seq: int, round_no: int, actor: str) -> tuple:
    """Apply one scheduled opportunity; returns its P0 event and the next state."""
    before = state_hash(state)
    new_state, result = step(state, actor, proposal)
    event = {
        "seq": seq,
        "round": round_no,
        "actor_id": actor,
        "action": proposal,
        "result": result,
        "previous_hash": before,
        "state_hash": state_hash(new_state),
    }
    return event, new_state


def run_scripted(
    scenario: dict, plans: dict, seed: int = 42, max_rounds: int = 12, stop_after: int | None = None
) -> dict[str, Any]:
    _settings(seed, max_rounds, stop_after)
    state = initial_state(scenario)
    _check_plans(plans, state)
    events: list[dict] = []
    reason = "limit"
    for round_no, actor in _schedule(state["actors"], seed, max_rounds):
        if _completed(state):
            reason = "complete"
            break
        if stop_after is not None and len(events) >= stop_after:
            reason = "cancelled"
            break
        proposal = _proposal(plans, round_no, actor)
        event, state = _opportunity(state, proposal, len(events) + 1, round_no, actor)
        events.append(event)
    if _completed(state):
        reason = "complete"
    return {
        "scenario": deepcopy(scenario),
        "seed": seed,
        "max_rounds": max_rounds,
        "stop_after": stop_after,
        "events": events,
        "final_state": state,
        "final_hash": state_hash(state),
        "stop_reason": reason,
    }


def replay(run: dict) -> dict:
    """Verify each event and the deterministic schedule without invoking a model."""
    expected_keys = {
        "scenario",
        "seed",
        "max_rounds",
        "stop_after",
        "events",
        "final_state",
        "final_hash",
        "stop_reason",
    }
    if not isinstance(run, dict) or set(run) != expected_keys:
        raise ValueError("invalid run schema")
    _canonical(run)
    _settings(run["seed"], run["max_rounds"], run["stop_after"])
    if not isinstance(run["events"], list):
        raise ValueError("invalid events")
    current = initial_state(run["scenario"])
    schedule = list(_schedule(current["actors"], run["seed"], run["max_rounds"]))
    event_keys = {"seq", "round", "actor_id", "action", "result", "state_hash", "previous_hash"}
    events = run["events"]
    if len(events) > len(schedule):
        raise ValueError("excess events")
    for i, event in enumerate(events):
        if (
            not isinstance(event, dict)
            or set(event) != event_keys
            or type(event["seq"]) is not int
            or type(event["round"]) is not int
            or event["seq"] != i + 1
            or (event["round"], event["actor_id"]) != schedule[i]
        ):
            raise ValueError(f"invalid event order {i + 1}")
        if _completed(current) or (run["stop_after"] is not None and i >= run["stop_after"]):
            raise ValueError("event after terminal condition")
        if event["previous_hash"] != state_hash(current):
            raise ValueError(f"previous hash mismatch at {i + 1}")
        updated, result = step(current, event["actor_id"], event["action"])
        if state_hash(result) != state_hash(event["result"]) or event["state_hash"] != state_hash(
            updated
        ):
            raise ValueError(f"event mismatch at {i + 1}")
        current = updated
    if _completed(current):
        expected_reason = "complete"
    elif len(events) == len(schedule):
        expected_reason = "limit"
    elif run["stop_after"] is not None and len(events) == run["stop_after"]:
        expected_reason = "cancelled"
    else:
        raise ValueError("truncated event sequence")
    validate_state(run["final_state"])
    if (
        run["stop_reason"] != expected_reason
        or state_hash(run["final_state"]) != state_hash(current)
        or run["final_hash"] != state_hash(current)
    ):
        raise ValueError("final state or termination mismatch")
    return current
