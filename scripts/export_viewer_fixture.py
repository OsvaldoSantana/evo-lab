"""Record every state of a scripted run as an ``evo-viewer-fixture/1`` file.

The viewer only reads these files. All rules come from ``evo`` (run_scripted and step).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evo.domain import initial_state, step  # noqa: E402
from evo.scheduler import replay, run_scripted, state_hash  # noqa: E402

FORMAT = "evo-viewer-fixture/1"
FIXTURE_DIR = ROOT / "ui/fixtures"
SPECS = {
    "seed42": {
        "title": "Entrega completa (seed 42)",
        "scenario": "fixtures/p0.json",
        "plans": "fixtures/p0_plans.json",
        "seed": 42,
        "max_rounds": 12,
    },
    "recusas": {
        "title": "Ações recusadas (seed 7)",
        "scenario": "ui/fixtures/scenario_recusas.json",
        "plans": "ui/fixtures/plans_recusas.json",
        "seed": 7,
        "max_rounds": 8,
    },
}


def _read(relative: str) -> dict:
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def _metrics(state: dict, events: int, rejected: int) -> dict:
    return {"score": state["score"], "events": events, "rejected": rejected}


def build_fixture(name: str) -> dict:
    spec = SPECS[name]
    scenario = _read(spec["scenario"])
    plans = _read(spec["plans"])
    run = run_scripted(scenario, plans, seed=spec["seed"], max_rounds=spec["max_rounds"])
    replay(run)

    state = initial_state(scenario)
    initial = state
    rejected = 0
    events = []
    for event in run["events"]:
        state, result = step(state, event["actor_id"], event["action"])
        if result != event["result"] or state_hash(state) != event["state_hash"]:
            raise ValueError(f"{name}: event {event['seq']} differs from the recorded run")
        rejected += not result["accepted"]
        events.append({**event, "state": state, "metrics": _metrics(state, event["seq"], rejected)})
    if state_hash(state) != run["final_hash"]:
        raise ValueError(f"{name}: final_hash mismatch")

    return {
        "format": FORMAT,
        "name": name,
        "title": spec["title"],
        "source": {"scenario": spec["scenario"], "plans": spec["plans"]},
        "seed": run["seed"],
        "max_rounds": run["max_rounds"],
        "stop_reason": run["stop_reason"],
        "final_hash": run["final_hash"],
        # A scripted run calls no model, so there is no API spend.
        "api_cost": 0,
        "initial": {"state": initial, "metrics": _metrics(initial, 0, 0)},
        "events": events,
    }


def encode(fixture: dict) -> bytes:
    text = json.dumps(fixture, ensure_ascii=False, sort_keys=True, indent=1, allow_nan=False)
    return (text + "\n").encode("utf-8")


def fixture_path(name: str) -> Path:
    return FIXTURE_DIR / f"{name}.json"


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", help="fail if a committed file is stale")
    args = cli.parse_args()
    stale = 0
    for name in SPECS:
        data = encode(build_fixture(name))
        path = fixture_path(name)
        if args.check:
            current = path.read_bytes() if path.is_file() else None
            ok = current == data
            stale += not ok
            print(f"{path.relative_to(ROOT)}: {'OK' if ok else 'STALE'}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            fixture = json.loads(data)
            rejected = sum(not e["result"]["accepted"] for e in fixture["events"])
            print(
                f"{path.relative_to(ROOT)}: {len(fixture['events'])} events, {rejected} rejected, "
                f"stop={fixture['stop_reason']}, final_hash={fixture['final_hash']}"
            )
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
