"""Local, transactional P0 event ledger, accessible only to the operator."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator, Self

from evo.domain import initial_state, step, validate_state

Json = dict[str, Any]
_EVENT_KEYS = {"seq", "round", "actor_id", "action", "result", "previous_hash", "state_hash"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY NOT NULL,
    scenario TEXT NOT NULL,
    state TEXT NOT NULL,
    state_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    seq INTEGER NOT NULL,
    event TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
"""


def _json_value(value: Any) -> None:
    """Reject non-JSON Python values rather than silently changing their types."""
    if value is None or type(value) in (str, bool, int, float):
        return
    if type(value) is list:
        for entry in value:
            _json_value(entry)
        return
    if type(value) is dict and all(type(key) is str for key in value):
        for entry in value.values():
            _json_value(entry)
        return
    raise ValueError("Value is not JSON data")


def _canonical(value: Any) -> str:
    try:
        _json_value(value)
        encoded = json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )
        encoded.encode("utf-8")
        return encoded
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("Invalid canonical JSON data") from exc


def _decode(text: str) -> Any:
    try:
        value = json.loads(text)
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("Invalid persisted JSON") from exc
    if _canonical(value) != text:
        raise ValueError("Noncanonical persisted JSON")
    return value


def _hash(state: Json) -> str:
    return hashlib.sha256(_canonical(state).encode("utf-8")).hexdigest()


def _check_run_id(run_id: str) -> None:
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("Invalid run ID")
    try:
        run_id.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError("Invalid run ID") from exc


def _verified_transition(state: Json, event: Json, past: list[Json]) -> Json:
    """Verify an event against the preceding state, not its claimed result."""
    _canonical(event)
    if not isinstance(event, dict) or set(event) != _EVENT_KEYS:
        raise ValueError("Invalid event schema")
    if state["score"] == len(state["tasks"]):
        raise ValueError("Run already complete")

    seq = len(past) + 1
    if type(event["seq"]) is not int or event["seq"] != seq:
        raise ValueError("Unexpected event sequence")

    # The ledger knows the fixed actor population, but not the scheduler seed.
    population = len(state["actors"])
    round_no = (seq - 1) // population + 1
    if type(event["round"]) is not int or event["round"] != round_no:
        raise ValueError("Unexpected event round")

    actor_id = event["actor_id"]
    if not isinstance(actor_id, str) or actor_id not in state["actors"]:
        raise ValueError("Unknown scheduled actor")
    # The scheduler allows exactly one opportunity for each actor in a round.
    start = (round_no - 1) * population
    if any(prior["actor_id"] == actor_id for prior in past[start:]):
        raise ValueError("Duplicate actor opportunity in round")

    if event["previous_hash"] != _hash(state):
        raise ValueError("Previous state hash mismatch")

    next_state, result = step(state, actor_id, event["action"])
    if _canonical(event["result"]) != _canonical(result):
        raise ValueError("Event result mismatch")
    if event["state_hash"] != _hash(next_state):
        raise ValueError("Resulting state hash mismatch")
    return next_state


class Ledger:
    """Persist validated events and snapshots with a single SQLite transaction.

    Hashes and replay detect inconsistencies or accidental corruption; this is
    not an authenticated log against someone able to rewrite every record.
    """

    def __init__(self, path: str | os.PathLike[str], *, timeout: float = 5.0) -> None:
        self._conn = sqlite3.connect(os.fspath(path), timeout=timeout, isolation_level=None)
        try:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.executescript(_SCHEMA)
        except BaseException:
            self._conn.close()
            raise

    def _begin(self, *, write: bool) -> None:
        self._conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")

    @contextmanager
    def _transaction(self, *, write: bool) -> Iterator[None]:
        self._begin(write=write)
        try:
            yield
            self._conn.commit()
        except BaseException:
            self._conn.rollback()
            raise

    def create(self, run_id: str, scenario: Json) -> Json:
        """Create a run and validated initial state; no partial insert on failure."""
        _check_run_id(run_id)
        scenario_text = _canonical(scenario)
        state = initial_state(scenario)
        try:
            with self._transaction(write=True):
                self._insert_run(run_id, scenario_text, state)
        except sqlite3.IntegrityError as exc:
            raise ValueError("Duplicate run ID or invalid run record") from exc
        return state

    def _insert_run(self, run_id: str, scenario_text: str, state: Json) -> None:
        """Write the initial record inside the caller's transaction."""
        self._conn.execute(
            "INSERT INTO runs (run_id,scenario,state,state_hash) VALUES (?,?,?,?)",
            (run_id, scenario_text, _canonical(state), _hash(state)),
        )

    def _load_checked(self, run_id: str) -> Json:
        """Rebuild history inside the caller's transaction and compare the snapshot."""
        row = self._conn.execute(
            "SELECT scenario,state,state_hash FROM runs WHERE run_id=?", (run_id,)
        ).fetchone()
        if row is None:
            raise ValueError("Unknown run ID")

        scenario_text, state_text, state_hash = row
        scenario = _decode(scenario_text)
        saved_state = _decode(state_text)
        state = initial_state(scenario)
        events: list[Json] = []
        for seq, data in self._conn.execute(
            "SELECT seq,event FROM events WHERE run_id=? ORDER BY seq", (run_id,)
        ):
            if seq != len(events) + 1:
                raise ValueError("Persisted event sequence has a gap")
            event = _decode(data)
            state = _verified_transition(state, event, events)
            events.append(event)

        validate_state(saved_state)
        if _canonical(saved_state) != _canonical(state) or state_hash != _hash(state):
            raise ValueError("Persisted snapshot mismatch")
        return {"scenario": scenario, "events": events, "state": state}

    def append(self, run_id: str, event: Json, state: Json) -> None:
        """Atomically commit the exact next event and its verified snapshot."""
        _check_run_id(run_id)
        with self._transaction(write=True):
            self._append_checked(run_id, self._load_checked(run_id), event, state)

    def _append_checked(self, run_id: str, current: Json, event: Json, state: Json) -> None:
        """Verify and write one event and its snapshot inside the caller's transaction."""
        expected = _verified_transition(current["state"], event, current["events"])
        validate_state(state)
        if _canonical(state) != _canonical(expected):
            raise ValueError("Submitted snapshot differs from replay")

        # Both writes must commit, or neither may survive.
        self._conn.execute(
            "INSERT INTO events (run_id,seq,event) VALUES (?,?,?)",
            (run_id, event["seq"], _canonical(event)),
        )
        self._conn.execute(
            "UPDATE runs SET state=?, state_hash=? WHERE run_id=?",
            (_canonical(expected), _hash(expected), run_id),
        )

    def load(self, run_id: str) -> Json:
        """Load and verify the complete run in a consistent read transaction."""
        _check_run_id(run_id)
        with self._transaction(write=False):
            return self._load_checked(run_id)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
