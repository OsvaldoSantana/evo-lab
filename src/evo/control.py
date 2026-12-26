"""Operator control of a persisted scripted run (contracts/CONTROL_G01.md).

The confirmed event prefix is the only authority on progress. Pausing is one
SQLite write transaction, and so is every opportunity: committing the pause is
its confirmation. The opportunity that closes a round also records a derived
checkpoint, which is verified and never read as progress. Simulated participants
never reach this module.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
from random import Random
import sqlite3
import time
from typing import Callable

from evo.domain import initial_state
from evo.ledger import Json, Ledger, _canonical, _check_run_id, _decode, _hash
from evo.manifest import CONTRACT, bind, check_manifest, manifest_hash, planned_turns
from evo.scheduler import _completed, _opportunity, _proposal, _round_order, replay

TERMINAL = ("complete", "limit", "cancelled")
# Format of the stored record; commands keep reporting CONTRACT.
CHECKPOINTED = f"{CONTRACT}+checkpoint"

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

# Compared byte for byte with sqlite_master; only `start` runs it (section 9.3).
_CHECKPOINTS = """CREATE TABLE checkpoints (
    run_id TEXT NOT NULL,
    event_id INTEGER NOT NULL,
    state_hash TEXT NOT NULL,
    canonical_state TEXT NOT NULL,
    environmental_rng_state TEXT NOT NULL,
    PRIMARY KEY (run_id, event_id),
    FOREIGN KEY (run_id, event_id) REFERENCES events(run_id, seq)
)"""


def _utf8(raw: bytes | None, encoding: str) -> bytes:
    """Stored text read with CAST(... AS BLOB), as UTF-8; empty if it is not text.

    Nothing is converted in the file. Empty equals no expected value, so a null
    or bytes that do not decode are a divergence like any other.
    """
    try:
        return (raw or b"").decode(encoding).encode("utf-8")
    except UnicodeError:
        return b""


@dataclass(frozen=True)
class _Run:
    """One controlled run, fully validated inside the current transaction."""

    run_id: str
    contract: str  # as stored: CONTRACT or CHECKPOINTED
    ledger: Json  # {scenario, events, state} as verified by the P0 ledger
    manifest: Json
    status: str
    epoch: int
    position: int
    upcoming: tuple[int, str] | None

    def seal(self, status: str, epoch: int, position: int) -> str:
        scenario = self.ledger["scenario"]
        return _seal(self.contract, self.run_id, scenario, self.manifest, status, epoch, position)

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
            "manifest_hash": manifest_hash(self.run_id, self.ledger["scenario"], self.manifest),
        }


def _seal(
    contract: str, run_id: str, scenario: Json, manifest: Json, status: str, epoch: int, pos: int
) -> str:
    return _hash(
        {
            "contract": contract,
            "run_id": run_id,
            "scenario": scenario,
            "manifest": manifest,
            "status": status,
            "epoch": epoch,
            "position": pos,
        }
    )


def _require_controlled(path: str, timeout: float) -> None:
    """Refuse without creating a file or altering a v1 database.

    mode=rw never creates, yet still recovers a hot journal (mode=ro cannot).
    """
    uri = Path(os.path.realpath(path)).as_uri()  # Path.resolve() raises on a loop of links
    probe = sqlite3.connect(f"{uri}?mode=rw", timeout=timeout, uri=True)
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
        self._rng_memo: tuple | None = None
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
        if contract not in (CONTRACT, CHECKPOINTED):
            raise ValueError("Unsupported control contract")
        if type(epoch) is not int or epoch < 1 or type(position) is not int:
            raise ValueError("Invalid control record")
        manifest = _decode(manifest_text)
        check_manifest(manifest, state)
        scenario = ledger["scenario"]
        if control_hash != _seal(contract, run_id, scenario, manifest, status, epoch, position):
            raise ValueError("Control record hash mismatch")

        if position != len(events):
            raise ValueError("Control position differs from the confirmed events")
        planned = planned_turns(events, manifest, state["actors"])

        upcoming = planned[position] if position < len(planned) else None
        ended = "complete" if _completed(state) else "limit" if upcoming is None else None
        coherent = status == ended if ended else status in ("running", "paused", "cancelled")
        if not coherent:
            raise ValueError("Control status is inconsistent with the confirmed events")
        run = _Run(run_id, contract, ledger, manifest, status, epoch, position, upcoming)
        self._check_checkpoints(run)
        return run

    def _encoding(self) -> str:
        """The text encoding of the file: UTF-8, UTF-16le or UTF-16be."""
        (encoding,) = self._conn.execute("PRAGMA encoding").fetchone()
        return encoding

    def _checkpoint_table(self) -> bool:
        """Whether the table exists; anything else under its name is corruption."""
        found = self._conn.execute(
            "SELECT type, CAST(sql AS BLOB) FROM sqlite_master"
            " WHERE name = 'checkpoints' COLLATE NOCASE AND type <> 'trigger'"
        ).fetchone()
        if found is None:
            return False
        found = (found[0], _utf8(found[1], self._encoding()))
        if found != ("table", _CHECKPOINTS.encode()):
            raise ValueError("Checkpoint table has an unexpected definition")
        return True

    def _prepare_checkpoints(self) -> None:
        """Inside the write transaction of `start`, before it writes the run."""
        if self._checkpoint_table():
            return
        # A record that requires the table proves it was lost: never recreate it.
        marked = self._conn.execute(
            "SELECT 1 FROM controls WHERE contract IS NOT ? LIMIT 1", (CONTRACT,)
        ).fetchone()
        if marked is not None:
            raise ValueError("Checkpoint table is missing")
        self._conn.execute(_CHECKPOINTS)

    def _expected_rng(self, seed: int, actors: Json, rounds: int) -> list[str]:
        """Generator state after each closed round, rebuilt from the seed.

        Only this computed text is kept, for one seed and actor set at a time;
        nothing read from the database and no verdict is ever reused.
        """
        key = (seed, tuple(sorted(actors)))
        memo, self._rng_memo = self._rng_memo, None  # dropped if interrupted half-way
        if memo is None or memo[0] != key:
            memo = (key, Random(seed), [])
        _, rng, texts = memo
        while len(texts) < rounds:
            _round_order(rng, actors)
            version, internal, gauss = rng.getstate()
            texts.append(_canonical([version, list(internal), gauss]))
        self._rng_memo = memo
        return texts[:rounds]

    def _check_checkpoints(self, run: _Run) -> None:
        """Exactly one intact row per closed round; none for a previous record."""
        required = run.contract == CHECKPOINTED
        if not self._checkpoint_table():
            if required:
                raise ValueError("Checkpoint table is missing")
            return
        actors = run.ledger["state"]["actors"]
        population = len(actors)
        closed = list(range(population, run.position + 1, population)) if required else []
        found = self._conn.execute(
            "SELECT CASE WHEN typeof(event_id) = 'integer' THEN event_id END"
            " FROM checkpoints WHERE run_id=? ORDER BY event_id",
            (run.run_id,),
        ).fetchall()
        if [event_id for (event_id,) in found] != closed:
            raise ValueError("Checkpoints differ from the closed rounds")
        generator = self._expected_rng(run.manifest["seed"], actors, len(closed))
        # CAST keeps the stored bytes, in the encoding of the file.
        encoding = self._encoding()
        stored = self._conn.execute(
            "SELECT event_id,"
            " typeof(state_hash), CAST(state_hash AS BLOB),"
            " typeof(canonical_state), CAST(canonical_state AS BLOB),"
            " typeof(environmental_rng_state), CAST(environmental_rng_state AS BLOB)"
            " FROM checkpoints WHERE run_id=? ORDER BY event_id",
            (run.run_id,),
        )
        for (event_id, *columns), expected in zip(stored, generator):
            digest, state, rng_state = (_utf8(raw, encoding) for raw in columns[1::2])
            recorded = run.ledger["events"][event_id - 1]["state_hash"]
            if (
                columns[0::2] != ["text", "text", "text"]
                or digest != recorded.encode()
                or hashlib.sha256(state).hexdigest() != recorded
                or rng_state != expected.encode()
            ):
                raise ValueError(f"Checkpoint of event {event_id} differs from replay")

    def _write_checkpoint(self, run: _Run, event: Json, state: Json) -> None:
        """Record the round that this event closes, in the event's transaction."""
        actors = state["actors"]
        rounds = event["seq"] // len(actors)
        rng_state = self._expected_rng(run.manifest["seed"], actors, rounds)[-1]
        self._conn.execute(
            "INSERT INTO checkpoints"
            " (run_id,event_id,state_hash,canonical_state,environmental_rng_state)"
            " VALUES (?,?,?,?,?)",
            (run.run_id, event["seq"], event["state_hash"], _canonical(state), rng_state),
        )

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
        check_manifest(manifest, state)
        record = (run_id, CHECKPOINTED, _canonical(manifest), "running", 1, 0)
        seal = _seal(CHECKPOINTED, run_id, scenario, manifest, "running", 1, 0)
        try:
            with self._transaction(write=True):
                self._prepare_checkpoints()
                self._insert_run(run_id, scenario_text, state)
                self._conn.execute(
                    "INSERT INTO controls VALUES (?,?,?,?,?,?,?)",
                    (*record, seal),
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

    def finish(self, run_id: str, epoch: int, position: int) -> tuple[bool, str]:
        """End a run where its runner was told to stop, if that runner still holds it."""
        _check_run_id(run_id)
        with self._transaction(write=True):
            run = self._load_control(run_id)
            if (run.status, run.epoch, run.position) != ("running", epoch, position):
                return False, run.status
            self._write_control(run, "cancelled", epoch, position)
            self._load_control(run_id)
        return True, "cancelled"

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
            if run.contract == CHECKPOINTED and seq % len(state["actors"]) == 0:
                self._write_checkpoint(run, event, state)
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
        return self._export(run_id)[1]

    def export_bound(self, run_id: str) -> Json:
        """The v1 document together with the manifest that determined it."""
        run, document = self._export(run_id)
        return bind(run_id, run.manifest, document)

    def _export(self, run_id: str) -> tuple[_Run, Json]:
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
        return run, document
