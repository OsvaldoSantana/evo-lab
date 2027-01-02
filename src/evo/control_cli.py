"""Operator commands `python -m evo control ...`: one JSON object per line."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from evo.control import Controller
from evo.incidents import emit, io_step
from evo.jsontree import indented
from evo.manifest import check_export, parse_export
from evo.report import build_report, check_report, verified_with


def add_commands(commands: Any) -> None:
    control = commands.add_parser("control", help="Start, pause, resume or cancel a persisted run")
    actions = control.add_subparsers(dest="action", required=True)
    descriptions = {
        "start": "Create a controlled run and execute it",
        "resume": "Authorize a paused run to continue and execute it",
        "pause": "Freeze a run; success means the pause is confirmed",
        "cancel": "End a run permanently",
        "status": "Describe the confirmed progress of a run",
        "export": "Write the v1 document of a final run",
        "report": "Write the derived report of a final run",
    }
    for name, description in descriptions.items():
        command = actions.add_parser(name, help=description)
        command.add_argument("database", type=Path)
        command.add_argument("run_id")
        if name == "start":
            command.add_argument("--scenario", type=Path, default=Path("fixtures/p0.json"))
            command.add_argument("--plans", type=Path, default=Path("fixtures/p0_plans.json"))
            command.add_argument("--seed", type=int, default=42)
            command.add_argument("--rounds", type=int, default=12)
        if name in ("start", "resume"):
            command.add_argument(
                "--step", action="store_true", help="Wait for one input line per opportunity"
            )
        if name in ("export", "report"):
            command.add_argument("output", type=Path)
        if name == "export":
            command.add_argument(
                "--with-manifest",
                action="store_true",
                help="Bind the v1 document to the seed, limit and plans that produced it",
            )
    for name, subject in (("check-export", "a bound export"), ("check-report", "a report")):
        check = actions.add_parser(name, help=f"Verify {subject}; reads the file and no database")
        check.add_argument("file", type=Path)
        check.add_argument(
            "--expect-manifest", help="Manifest hash the operator kept outside the database"
        )


def _emit(value: dict) -> None:
    emit(json.dumps(value))


def _confirmed(event: dict) -> None:
    _emit(
        {
            "confirmed": event["seq"],
            "round": event["round"],
            "actor_id": event["actor_id"],
            "accepted": event["result"]["accepted"],
            "state_hash": event["state_hash"],
        }
    )


def _wait_for_operator(seq: int) -> None:
    _emit({"awaiting": seq})
    if not sys.stdin.readline():
        raise ValueError("operator input closed; run left running (pause, then resume)")


def execute(args: argparse.Namespace) -> None:
    """Run one command; every failure reaches the CLI as an ordinary error."""
    try:
        _execute(args)
    except KeyboardInterrupt as exc:
        raise ValueError("interrupted; use status to see what was confirmed") from exc
    except RecursionError as exc:
        raise ValueError("input JSON is nested too deeply") from exc


def _execute(args: argparse.Namespace) -> None:
    if args.action in ("check-export", "check-report"):
        document = parse_export(args.file.read_text(encoding="utf-8"))
        if args.action == "check-export":
            _emit(check_export(document, args.expect_manifest))
        else:
            _emit(check_report(document, args.expect_manifest))
        return
    run_id = args.run_id
    with Controller(args.database, create=args.action == "start") as controller:
        if args.action in ("start", "resume"):
            if args.action == "start":
                scenario = json.loads(args.scenario.read_text(encoding="utf-8"))
                plans = json.loads(args.plans.read_text(encoding="utf-8"))
                claim = controller.start(run_id, scenario, plans, args.seed, args.rounds)
            else:
                claim = controller.resume(run_id)
            gate = _wait_for_operator if args.step else None
            _emit(controller.run(claim, gate, _confirmed))
        elif args.action in ("export", "report"):
            if args.action == "report":
                document = build_report(controller.export_bound(run_id), verified_with())
            else:
                export = controller.export_bound if args.with_manifest else controller.export
                document = export(run_id)
            with io_step(), args.output.open("x", encoding="utf-8") as file:
                file.write(indented(document) + "\n")
            _emit(controller.status(run_id))
        else:
            _emit(getattr(controller, args.action)(run_id))
