"""Operator-controlled, local CLI for the P0 demonstrator."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from evo import control_cli
from evo.control import Controller
from evo.ledger import Ledger, _canonical
from evo.scheduler import replay, run_scripted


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
    try:
        if args.command == "demo":
            scenario = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
            plans = json.loads(Path(args.plans).read_text(encoding="utf-8"))
            run = run_scripted(scenario, plans, args.seed, args.rounds, args.stop_after)
            replay(run)
            if args.output and args.output.exists():
                raise ValueError("refusing to overwrite an existing run export")
            if args.database and args.output and args.database.resolve() == args.output.resolve():
                raise ValueError("database and export must be different files")
            ledger_verified = False
            if args.database:
                # `run` and `replay` accepted these inputs; the controller copies the same
                # actions a few frames deeper, which must not refuse them half recorded.
                limit = sys.getrecursionlimit()
                sys.setrecursionlimit(limit + 32)
                try:
                    # Recorded as a controlled run, so that closed rounds get checkpoints.
                    with Controller(args.database, create=True) as controller:
                        claim = controller.start(
                            args.run_id, scenario, plans, args.seed, args.rounds
                        )
                        for event in run["events"]:
                            confirmed, _ = controller.advance(args.run_id, claim["epoch"])
                            if _canonical(confirmed) != _canonical(event):
                                raise ValueError("event mismatch before persistence")
                        if run["stop_reason"] == "cancelled":
                            controller.cancel(args.run_id)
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
                finally:
                    sys.setrecursionlimit(limit)
            if args.output:
                with args.output.open("x", encoding="utf-8") as file:
                    file.write(json.dumps(run, ensure_ascii=False, indent=2) + "\n")
            print(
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
            print(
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
            print(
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
        cli.exit(2, "EVO: input JSON is nested too deeply\n")
    except (ValueError, OSError, TypeError, sqlite3.Error) as exc:
        cli.exit(2, f"EVO: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
