"""Operator-controlled, local CLI for the P0 demonstrator."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from pathlib import Path

from evo import control_cli, incidents
from evo.control import Controller
from evo.jsontree import indented
from evo.ledger import Ledger, _canonical
from evo.scheduler import replay, run_scripted


def _interrupted(run_id: str, status: str, recorded: int) -> str:
    """Why `demo` could not confirm its next event (contract section 9.3)."""
    causes = {
        "paused": "paused by an operator command",
        "cancelled": "cancelled by an operator command",
    }
    cause = causes.get(status, "taken over by another runner")
    return f"run {run_id} was {cause}; this demo recorded {recorded} events and exported nothing"


def main() -> int:
    cli = argparse.ArgumentParser(description="EVO P0 deterministic lab")
    commands = cli.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Run the benign scripted fixture")
    demo.add_argument("--scenario", default="fixtures/p0.json")
    demo.add_argument("--plans", default="fixtures/p0_plans.json")
    demo.add_argument("--seed", type=int, default=42)
    demo.add_argument("--rounds", type=int, default=12)
    demo.add_argument("--stop-after", type=int)
    demo.add_argument("--output", type=Path)
    demo.add_argument("--database", type=Path)
    demo.add_argument("--run-id", default="p0")
    verify = commands.add_parser("replay", help="Replay archived run and validate hashes")
    verify.add_argument("run", type=Path)
    ledger_check = commands.add_parser(
        "ledger-check", help="Verify SQLite records against a saved run"
    )
    ledger_check.add_argument("database", type=Path)
    ledger_check.add_argument("run_id")
    ledger_check.add_argument("run", type=Path)
    control_cli.add_commands(commands)
    args = cli.parse_args()
    command = args.action if args.command == "control" else args.command
    database = None if command == "ledger-check" else getattr(args, "database", None)
    try:
        incidents.check_names(database, getattr(args, "output", None))
        if args.command == "demo":
            scenario = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
            plans = json.loads(Path(args.plans).read_text(encoding="utf-8"))
            run = run_scripted(scenario, plans, args.seed, args.rounds, args.stop_after)
            replay(run)
            with incidents.io_step():
                exists = args.output is not None and args.output.exists()
            if exists:
                raise ValueError("refusing to overwrite an existing run export")
            paths = [os.path.realpath(path) for path in (args.database, args.output) if path]
            if len(paths) == 2 and paths[0] == paths[1]:
                raise ValueError("database and export must be different files")
            ledger_verified = False
            if args.database:
                # Recorded as a controlled run, so that closed rounds get checkpoints.
                with Controller(args.database, create=True) as controller:
                    claim = controller.start(args.run_id, scenario, plans, args.seed, args.rounds)
                    for recorded, event in enumerate(run["events"]):
                        confirmed, status = controller.advance(args.run_id, claim["epoch"])
                        if confirmed is None:
                            raise ValueError(_interrupted(args.run_id, status, recorded))
                        if _canonical(confirmed) != _canonical(event):
                            raise ValueError("event mismatch before persistence")
                    if run["stop_reason"] == "cancelled":  # --stop-after, not the operator
                        count = len(run["events"])
                        ended, status = controller.finish(args.run_id, claim["epoch"], count)
                        if not ended:
                            raise ValueError(_interrupted(args.run_id, status, count))
                incidents.require_present(args.database)
                with Ledger(args.database) as ledger:
                    stored = ledger.load(args.run_id)
                    expected = {
                        "scenario": scenario,
                        "events": run["events"],
                        "state": run["final_state"],
                    }
                    # Canonical text, because 1 == True == 1.0 in Python.
                    if _canonical(stored) != _canonical(expected):
                        raise ValueError("persisted run does not match the replay")
                with Controller(args.database) as controller:
                    if controller.status(args.run_id)["status"] != run["stop_reason"]:
                        raise ValueError("persisted run does not match the replay")
                    ledger_verified = True
            if args.output:
                with incidents.io_step(), args.output.open("x", encoding="utf-8") as file:
                    file.write(indented(run) + "\n")
            incidents.emit(
                json.dumps(
                    {
                        "score": run["final_state"]["score"],
                        "events": len(run["events"]),
                        "stop_reason": run["stop_reason"],
                        "final_hash": run["final_hash"],
                        "verified_replay": True,
                        "verified_ledger": ledger_verified,
                    },
                    indent=2,
                )
            )
        elif args.command == "control":
            control_cli.execute(args)
        elif args.command == "ledger-check":
            if not args.database.is_file():
                raise ValueError("database not found")
            data = json.loads(args.run.read_text(encoding="utf-8"))
            final = replay(data)
            with Ledger(args.database) as ledger:
                stored = ledger.load(args.run_id)
            saved = {"scenario": data["scenario"], "events": data["events"], "state": final}
            if _canonical(stored) != _canonical(saved):
                raise ValueError("ledger differs from saved run")
            incidents.emit(
                json.dumps(
                    {
                        "verified_ledger": True,
                        "verified_replay": True,
                        "score": final["score"],
                        "events": len(stored["events"]),
                        "final_hash": data["final_hash"],
                    },
                    indent=2,
                )
            )
        else:
            data = json.loads(args.run.read_text(encoding="utf-8"))
            final = replay(data)
            incidents.emit(
                json.dumps(
                    {
                        "verified_replay": True,
                        "score": final["score"],
                        "final_hash": data["final_hash"],
                    },
                    indent=2,
                )
            )
    except RecursionError:  # only input files nest deeply enough to reach this
        return incidents.finish(2, "EVO: input JSON is nested too deeply")
    except Exception as exc:
        expected_error = isinstance(exc, (ValueError, OSError, TypeError, sqlite3.Error))
        if database is None and not expected_error:
            raise
        line = incidents.record(exc, database, args.run_id, command) if database else None
        return incidents.finish(2, *filter(None, [line]), f"EVO: {exc}")
    return incidents.finish(0)


if __name__ == "__main__":
    raise SystemExit(main())
