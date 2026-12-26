"""Derived report evo-report/1 (contracts/CONTROL_G01.md section 11).

Everything here is recomputed from a verified bound export: the names of the
requirements record, the metrics and the integrity counters. Nothing is stored
and nothing here reads a file or a database.
"""

from __future__ import annotations

import sqlite3
import sys
from typing import Any

from evo.domain import initial_state, validate_state
from evo.jsontree import MAX_ACTION_DEPTH
from evo.ledger import Json, _canonical, _hash

REPORT_FORMAT = "evo-report/1"
# pyproject.toml declares none; a test keeps the two equal.
RUNTIME_DEPENDENCIES: list[str] = []
# The only action that is a timeout, as canonical text: no other key, type or value.
_TIMEOUT = '{"type":"TIMEOUT"}'


def verified_with() -> Json:
    """The environment verifying now; it says nothing about the one that executed."""
    return {
        "python": "{}.{}.{}".format(*sys.version_info[:3]),
        "sqlite": sqlite3.sqlite_version,
        "runtime_dependencies": list(RUNTIME_DEPENDENCIES),
    }


def _projection(run_id: str, event: Json) -> Json:
    result = event["result"]
    timeout = _canonical(event["action"], MAX_ACTION_DEPTH) == _TIMEOUT
    return {
        "run_id": run_id,
        "event_id": event["seq"],
        "round": event["round"],
        "turn_id": event["seq"],
        "actor_id": event["actor_id"],
        "type": "TIMEOUT" if timeout else result["type"],
        "payload": event["action"],
        "status": "accepted" if result["accepted"] else "rejected",
        "rule_id": "TIMEOUT" if timeout else result["reason"],
        "previous_hash": event["previous_hash"],
        "state_hash": event["state_hash"],
    }


def integrity(export: Json) -> dict[str, int]:
    """Defects counted in the run; an export with any is refused by check_export."""
    run = export["run"]
    events = run["events"]
    chain = [_hash(initial_state(run["scenario"])), *(event["state_hash"] for event in events)]
    broken_links = sum(event["previous_hash"] != before for event, before in zip(events, chain))
    try:
        validate_state(run["final_state"])
        invariant_failures = 0
    except ValueError:
        invariant_failures = 1
    return {
        "integrity_out_of_order": sum(b["seq"] < a["seq"] for a, b in zip(events, events[1:])),
        "integrity_duplicates": len(events) - len({(e["round"], e["actor_id"]) for e in events}),
        "integrity_hash_mismatches": broken_links + (chain[-1] != run["final_hash"]),
        "integrity_invariant_failures": invariant_failures,
    }


def _metrics(export: Json, events: list[Json]) -> list[Json]:
    final = export["run"]["final_state"]
    delivered = final["score"]  # sets delivered: a count, not the score S
    timeouts = sum(event["type"] == "TIMEOUT" for event in events)
    invalid = sum(event["status"] == "rejected" for event in events) - timeouts

    def ratio(numerator: int, denominator: int) -> Any:
        return {"numerator": numerator, "denominator": denominator} if denominator else "N/A"

    measured = [
        ("score_s", ratio(100 * delivered, len(final["tasks"])), "percent"),
        ("efficiency", ratio(100 * delivered, len(events)), "per_100_opportunities"),
        ("waste_invalid", ratio(invalid, len(events)), "proportion"),
        ("waste_timeout", ratio(timeouts, len(events)), "proportion"),
        *((name, count, "count") for name, count in integrity(export).items()),
    ]
    return [
        {"metric_name": name, "value": value, "unit": unit, "definition_version": "1"}
        for name, value, unit in measured
    ]


def build_report(export: Json, environment: Json) -> Json:
    """Report of an export that replay has already verified."""
    events = [_projection(export["run_id"], event) for event in export["run"]["events"]]
    return {
        "format": REPORT_FORMAT,
        "run_id": export["run_id"],
        "export": export,
        "events": events,
        "metrics": _metrics(export, events),
        "verified_with": environment,
    }


def check_report(document: Any, expect_manifest: str | None = None) -> Json:
    """Verify a report on its own; raises ValueError on any deviation."""
    raise NotImplementedError
