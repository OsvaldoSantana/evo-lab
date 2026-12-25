"""Run manifest: what seed, limit and plans determine, and the bound export.

One rule serves the controller and the file verifier (contracts/CONTROL_G01.md
sections 5 and 6). This module never touches a database.
"""

from __future__ import annotations

from itertools import islice
import json
from typing import Any

from evo.domain import initial_state
from evo.ledger import Json, _canonical, _check_run_id, _hash
from evo.scheduler import _check_plans, _proposal, _schedule, _settings, replay

CONTRACT = "evo-control/1"
EXPORT_FORMAT = "evo-control-export/1"
_ENVELOPE_KEYS = {"format", "run_id", "contract", "manifest", "manifest_hash", "run"}


def check_manifest(manifest: Any, state: Json) -> None:
    if not isinstance(manifest, dict) or set(manifest) != {"seed", "max_rounds", "plans"}:
        raise ValueError("Invalid control manifest")
    _settings(manifest["seed"], manifest["max_rounds"], None)
    _check_plans(manifest["plans"], state)


def planned_turns(events: list[Json], manifest: Json, actors: Json) -> list[tuple[int, str]]:
    """Turns of the confirmed events plus the next one, if the schedule has it.

    Rejects any event that seed, limit and plans do not determine. The events
    must already be a verified prefix (ledger load or v1 replay).
    """
    schedule = _schedule(actors, manifest["seed"], manifest["max_rounds"])
    planned = list(islice(schedule, len(events) + 1))
    if len(planned) < len(events):
        raise ValueError("More events than the run manifest allows")
    for event, (round_no, actor) in zip(events, planned):
        proposal = _proposal(manifest["plans"], round_no, actor)
        same_turn = (event["round"], event["actor_id"]) == (round_no, actor)
        # Canonical text, because 1 == True in Python.
        if not same_turn or _canonical(event["action"]) != _canonical(proposal):
            raise ValueError(f"Event {event['seq']} differs from the run manifest")
    return planned


def manifest_hash(run_id: str, scenario: Json, manifest: Json) -> str:
    """Identity of what was asked to run; derived, never stored."""
    return _hash(
        {"contract": CONTRACT, "run_id": run_id, "scenario": scenario, "manifest": manifest}
    )


def bind(run_id: str, manifest: Json, run: Json) -> Json:
    """Envelope a v1 run document together with the manifest that produced it."""
    return {
        "format": EXPORT_FORMAT,
        "run_id": run_id,
        "contract": CONTRACT,
        "manifest": manifest,
        "manifest_hash": manifest_hash(run_id, run["scenario"], manifest),
        "run": run,
    }


def _unique_keys(pairs: list[tuple[str, Any]]) -> Json:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Repeated JSON key")
    return value


def parse_export(text: str) -> Any:
    """Decode an export file; a repeated key would let two readers disagree."""
    try:
        return json.loads(text, object_pairs_hook=_unique_keys)
    except RecursionError as exc:
        raise ValueError("input JSON is nested too deeply") from exc


def check_export(document: Any, expect_manifest: str | None = None) -> Json:
    """Verify a bound export on its own; raises ValueError on any deviation.

    Without `expect_manifest`, a pass only says the file agrees with itself.
    """
    if not isinstance(document, dict) or set(document) != _ENVELOPE_KEYS:
        raise ValueError("Invalid bound export schema")
    if document["format"] != EXPORT_FORMAT:
        raise ValueError("Unsupported export format")
    if document["contract"] != CONTRACT:
        raise ValueError("Unsupported control contract")
    run_id, manifest, run = document["run_id"], document["manifest"], document["run"]
    _check_run_id(run_id)

    final = replay(run)
    check_manifest(manifest, initial_state(run["scenario"]))
    if (manifest["seed"], manifest["max_rounds"]) != (run["seed"], run["max_rounds"]):
        raise ValueError("Run seed or round limit differs from the manifest")
    events = run["events"]
    planned_turns(events, manifest, final["actors"])
    # Section 6: only a cancellation records where the run stopped.
    stopped = len(events) if run["stop_reason"] == "cancelled" else None
    if run["stop_after"] != stopped:
        raise ValueError("stop_after differs from the way the run ended")

    digest = manifest_hash(run_id, run["scenario"], manifest)
    if document["manifest_hash"] != digest:
        raise ValueError("Manifest hash mismatch")
    if expect_manifest is not None and expect_manifest != digest:
        raise ValueError("Manifest hash differs from the expected one")
    return {
        "verified": True,
        "format": EXPORT_FORMAT,
        "contract": CONTRACT,
        "run_id": run_id,
        "manifest_hash": digest,
        "external_hash_compared": expect_manifest is not None,
        "stop_reason": run["stop_reason"],
        "events": len(events),
        "final_hash": run["final_hash"],
    }
