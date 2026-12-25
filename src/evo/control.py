"""Operator control of a persisted scripted run (contracts/CONTROL_G01.md).

The confirmed event prefix is the only authority on progress. Pausing is one
SQLite write transaction, and so is every opportunity: committing the pause is
its confirmation. Simulated participants never reach this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import islice
import os
from pathlib import Path
import sqlite3
import time
from typing import Any, Callable

from evo.domain import initial_state
from evo.ledger import Json, Ledger, _canonical, _check_run_id, _decode, _hash
from evo.scheduler import (
    _check_plans,
    _completed,
    _opportunity,
    _proposal,
    _schedule,
    _settings,
    replay,
)

CONTRACT = "evo-control/1"
TERMINAL = ("complete", "limit", "cancelled")

# Administrative clock only: the gap lets a polling operator command take the
# write lock from a looping runner. It never influences the simulated world.
_YIELD_SECONDS = 0.005
_POLL_SECONDS = 0.001

_SCHEMA = """
CREATE TABLE IF NOT EXISTS controls (
    run_id TEXT PRIMARY KEY NOT NULL REFERENCES runs(run_id),
    contract TEXT NOT NULL,
    manifest TEXT NOT NULL,
    status TEXT NOT NULL,
    epoch INTEGER NOT NULL,
    position INTEGER NOT NULL,
    control_hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS controls_guard BEFORE INSERT ON events
WHEN EXISTS (
    SELECT 1 FROM controls WHERE run_id = NEW.run_id AND position IS NOT NEW.seq
)
BEGIN
    SELECT RAISE(ABORT, 'controlled run: opportunity not authorized');
END;
"""


@dataclass(frozen=True)
class _Run:
    """One controlled run, fully validated inside the current transaction."""

    run_id: str
    ledger: Json  # {scenario, events, state} as verified by the P0 ledger
    manifest: Json
    status: str
    epoch: int
    position: int
    upcoming: tuple[int, str] | None

    def seal(self, status: str, epoch: int, position: int) -> str:
        return _seal(self.run_id, self.ledger["scenario"], self.manifest, status, epoch, position)

    def describe(self) -> Json:
        following = None
        if self.status not in TERMINAL and self.upcoming is not None:
            round_no, actor = self.upcoming
            following = {"seq": self.position + 1, "round": round_no, "actor_id": actor}
        state = self.ledger["state"]
        return {
            "contract": CONTRACT,
            "run_id": self.run_id,
            "status": self.status,
            "final": self.status in TERMINAL,
            "epoch": self.epoch,
            "position": self.position,
            "total": len(state["actors"]) * self.manifest["max_rounds"],
            "next": following,
            "score": state["score"],
            "state_hash": _hash(state),
        }


def _seal(run_id: str, scenario: Json, manifest: Json, status: str, epoch: int, pos: int) -> str:
    return _hash(
        {
            "contract": CONTRACT,
            "run_id": run_id,
            "scenario": scenario,
            "manifest": manifest,
            "status": status,
            "epoch": epoch,
            "position": pos,
        }
    )


def _check_manifest(manifest: Any, state: Json) -> None:
    if not isinstance(manifest, dict) or set(manifest) != {"seed", "max_rounds", "plans"}:
        raise ValueError("Invalid control manifest")
    _settings(manifest["seed"], manifest["max_rounds"], None)
    _check_plans(manifest["plans"], state)


def _require_controlled(path: str, timeout: float) -> None:
    """Refuse without creating a file or altering a v1 database.

    mode=rw never creates, yet still recovers a hot journal (mode=ro cannot).
    """
    probe = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=rw", timeout=timeout, uri=True)
    try:
        found = probe.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='controls'")
        if found.fetchone() is None:
            raise ValueError("Database has no operator control records")
    finally:
        probe.close()


class Controller(Ledger):
    """Ledger whose runs only advance while the operator's record says `running`."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        *,
        create: bool = False,
        lock_timeout: float = 30.0,
    ) -> None:
        if not create:
            _require_controlled(os.fspath(path), lock_timeout)
        super().__init__(path, timeout=lock_timeout)
        self._lock_timeout = lock_timeout
        if create:
            try:
                self._conn.executescript(_SCHEMA)
            except BaseException:
                self._conn.close()
                raise

    def _begin(self, *, write: bool) -> None:
        """Poll tightly for the write lock; COMMIT and reads keep the full timeout."""
        if not write:
            super()._begin(write=False)
            return
        deadline = time.monotonic() + self._lock_timeout
        self._conn.execute("PRAGMA busy_timeout = 0")
        try:
            while True:
                try:
                    super()._begin(write=True)
                    return
                except sqlite3.OperationalError as exc:
                    if exc.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY:
                        raise
                    if time.monotonic() >= deadline:
                        raise TimeoutError("write lock unavailable; command not confirmed") from exc
                time.sleep(_POLL_SECONDS)
        finally:
            self._conn.execute(f"PRAGMA busy_timeout = {int(self._lock_timeout * 1000)}")

    def _load_control(self, run_id: str) -> _Run:
        """Validate the whole run inside the caller's transaction; never repairs."""
        ledger = self._load_checked(run_id)
        state, events = ledger["state"], ledger["events"]
        row = self._conn.execute(
            "SELECT contract,manifest,status,epoch,position,control_hash"
            " FROM controls WHERE run_id=?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise ValueError("Run has no operator control record")
        contract, manifest_text, status, epoch, position, control_hash = row
        if contract != CONTRACT:
            raise ValueError("Unsupported control contract")
        if type(epoch) is not int or epoch < 1 or type(position) is not int:
            raise ValueError("Invalid control record")
        manifest = _decode(manifest_text)
        _check_manifest(manifest, state)
        if control_hash != _seal(run_id, ledger["scenario"], manifest, status, epoch, position):
            raise ValueError("Control record hash mismatch")

        schedule = _schedule(state["actors"], manifest["seed"], manifest["max_rounds"])
        planned = list(islice(schedule, len(events) + 1))
        if position != len(events) or len(planned) < len(events):
            raise ValueError("Control position differs from the confirmed events")
        for event, (round_no, actor) in zip(events, planned):
            proposal = _proposal(manifest["plans"], round_no, actor)
            same_turn = (event["round"], event["actor_id"]) == (round_no, actor)
            # Canonical text, because 1 == True in Python.
            if not same_turn or _canonical(event["action"]) != _canonical(proposal):
                raise ValueError(f"Event {event['seq']} differs from the run manifest")

        upcoming = planned[position] if position < len(planned) else None
        ended = "complete" if _completed(state) else "limit" if upcoming is None else None
        coherent = status == ended if ended else status in ("running", "paused", "cancelled")
        if not coherent:
            raise ValueError("Control status is inconsistent with the confirmed events")
        return _Run(run_id, ledger, manifest, status, epoch, position, upcoming)

    def _write_control(self, run: _Run, status: str, epoch: int, position: int) -> None:
        self._conn.execute(
            "UPDATE controls SET status=?, epoch=?, position=?, control_hash=? WHERE run_id=?",
            (status, epoch, position, run.seal(status, epoch, position), run.run_id),
        )

    def start(
        self, run_id: str, scenario: Json, plans: Json, seed: int = 42, max_rounds: int = 12
    ) -> Json:
        """Create the run and its control record together; returns the runner's claim."""
        _check_run_id(run_id)
        scenario_text = _canonical(scenario)
        state = initial_state(scenario)
        manifest = {"seed": seed, "max_rounds": max_rounds, "plans": plans}
        _check_manifest(manifest, state)
        record = (run_id, CONTRACT, _canonical(manifest), "running", 1, 0)
        try:
            with self._transaction(write=True):
                self._insert_run(run_id, scenario_text, state)
                self._conn.execute(
                    "INSERT INTO controls VALUES (?,?,?,?,?,?,?)",
                    (*record, _seal(run_id, scenario, manifest, "running", 1, 0)),
                )
                return self._load_control(run_id).describe()
        except sqlite3.IntegrityError as exc:
            raise ValueError("Duplicate run ID or invalid run record") from exc

    def status(self, run_id: str) -> Json:
        _check_run_id(run_id)
        with self._transaction(write=False):
            return self._load_control(run_id).describe()

    def _command(self, run_id: str, allowed: tuple[str, ...], target: str) -> Json:
        """Apply one operator transition; returning means it was committed."""
        _check_run_id(run_id)
        with self._transaction(write=True):
            run = self._load_control(run_id)
            changed = run.status != target
            if changed:
                if run.status not in allowed:
                    raise ValueError(f"Run is {run.status}; cannot become {target}")
                self._write_control(run, target, run.epoch, run.position)
                run = self._load_control(run_id)
            answer = {**run.describe(), "changed": changed}
        return answer

    def pause(self, run_id: str) -> Json:
        return self._command(run_id, ("running",), "paused")

    def cancel(self, run_id: str) -> Json:
        return self._command(run_id, ("running", "paused"), "cancelled")

    def resume(self, run_id: str) -> Json:
        """Authorize a new runner; the new epoch fences off any older one."""
        _check_run_id(run_id)
        with self._transaction(write=True):
            run = self._load_control(run_id)
            if run.status != "paused":
                raise ValueError(f"Run is {run.status}; only a paused run can resume")
            self._write_control(run, "running", run.epoch + 1, run.position)
            claim = self._load_control(run_id).describe()
        return claim

    def advance(self, run_id: str, epoch: int) -> tuple[Json | None, str]:
        """Confirm the next opportunity, or nothing if the claim no longer holds."""
        _check_run_id(run_id)
        with self._transaction(write=True):
            run = self._load_control(run_id)
            if run.status != "running" or run.epoch != epoch or run.upcoming is None:
                return None, run.status
            round_no, actor = run.upcoming
            seq = run.position + 1
            proposal = _proposal(run.manifest["plans"], round_no, actor)
            event, state = _opportunity(run.ledger["state"], proposal, seq, round_no, actor)
            status = "running"
            if _completed(state):
                status = "complete"
            elif seq == len(state["actors"]) * run.manifest["max_rounds"]:
                status = "limit"
            # The guard trigger requires the control position to be written first.
            self._write_control(run, status, epoch, seq)
            self._append_checked(run_id, run.ledger, event, state)
        return event, status

    def run(
        self,
        claim: Json,
        gate: Callable[[int], None] | None = None,
        on_event: Callable[[Json], None] | None = None,
    ) -> Json:
        """Drive a claim from start/resume until the run stops or is superseded.

        gate(seq) runs before each opportunity and on_event(event) after its
        commit, both outside any transaction.
        """
        run_id, epoch, seq = claim["run_id"], claim["epoch"], claim["position"] + 1
        while True:
            if gate is not None:
                gate(seq)
            event, status = self.advance(run_id, epoch)
            if event is not None and on_event is not None:
                on_event(event)
            if event is None or status != "running":
                break
            seq += 1
            time.sleep(_YIELD_SECONDS)
        final = self.status(run_id)
        return {**final, "runner": "stopped" if final["epoch"] == epoch else "superseded"}

    def export(self, run_id: str) -> Json:
        """Build the v1 run document; only a terminal run has one."""
        _check_run_id(run_id)
        with self._transaction(write=False):
            run = self._load_control(run_id)
        if run.status not in TERMINAL:
            raise ValueError(f"Run is {run.status}; only a final run can be exported")
        document = {
            "scenario": run.ledger["scenario"],
            "seed": run.manifest["seed"],
            "max_rounds": run.manifest["max_rounds"],
            "stop_after": run.position if run.status == "cancelled" else None,
            "events": run.ledger["events"],
            "final_state": run.ledger["state"],
            "final_hash": _hash(run.ledger["state"]),
            "stop_reason": run.status,
        }
        replay(document)
        return document
