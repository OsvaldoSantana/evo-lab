"""Derived report evo-report/1: contracts/CONTROL_G01.md section 11."""

from __future__ import annotations

from copy import deepcopy
import json
import subprocess
import tomllib
import unittest

from evo.manifest import check_export
from evo.report import build_report, integrity, verified_with
from test_control import ROOT, S
from test_export import ENVELOPE_KEYS, ExportCase

REPORT_KEYS = {"format", "run_id", "export", "events", "metrics", "verified_with"}
EVENT_KEYS = set(
    "run_id event_id round turn_id actor_id type payload status rule_id"
    " previous_hash state_hash".split()
)
UNITS = {
    "score_s": "percent",
    "efficiency": "per_100_opportunities",
    "waste_invalid": "proportion",
    "waste_timeout": "proportion",
    "integrity_out_of_order": "count",
    "integrity_duplicates": "count",
    "integrity_hash_mismatches": "count",
    "integrity_invariant_failures": "count",
}
ZEROS = {name: 0 for name in UNITS if name.startswith("integrity_")}
# A01 proposes, one per round: the exact timeout, things that look like it or are not
# even objects (none of them a timeout), an unknown id and an out-of-range value.
ODD_ACTIONS = [
    {"type": "TIMEOUT"},
    {"type": "TIMEOUT", "x": 1},
    1,
    "TIMEOUT",
    None,
    {},
    {"type": "PICK", "item_id": "ZZ"},
    {"type": "MOVE", "x": 9, "y": 9},
]
ODD_PLANS = {"A01": ODD_ACTIONS, "A02": [{"type": "TIMEOUT"}]}
ODD_OUTCOMES = [
    ("TIMEOUT", "TIMEOUT"),
    ("UNKNOWN", "INVALID_SCHEMA"),
    ("UNKNOWN", "INVALID_SCHEMA"),
    ("UNKNOWN", "INVALID_SCHEMA"),
    ("UNKNOWN", "INVALID_SCHEMA"),
    ("UNKNOWN", "INVALID_SCHEMA"),
    ("PICK", "UNKNOWN_ITEM"),
    ("MOVE", "OUT_OF_BOUNDS"),
]
# The fixture plus a second set nobody delivers: 1 of 2, ended by the round limit.
TWO_TASKS = deepcopy(S)
TWO_TASKS["tasks"]["T02"] = {"destination": [0, 0], "recipe": {"X": 9}}


def values(report: dict) -> dict:
    return {metric["metric_name"]: metric["value"] for metric in report["metrics"]}


def ratio(numerator: int, denominator: int) -> dict:
    return {"numerator": numerator, "denominator": denominator}


class ReportCase(ExportCase):
    def report(self, ending: str = "complete", **kwargs) -> dict:
        return build_report(self.bound(ending, **kwargs), verified_with())

    def mixed(self, plans: dict, scenario: dict = S, rounds: int = 8) -> dict:
        self.db = self.dir / f"mixed-{len(list(self.dir.iterdir()))}.db"
        claim = self.begin(plans=plans, max_rounds=rounds, scenario=scenario)
        self.open().run(claim)
        return build_report(self.open().export_bound("r"), verified_with())

    def assertRefused(self, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertTrue(result.stderr.startswith("EVO: "), result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class Content(ReportCase):
    def test_keys_units_and_exported_envelope(self) -> None:
        envelope = self.bound()
        report = build_report(envelope, verified_with())
        self.assertEqual(set(report), REPORT_KEYS)
        self.assertEqual((report["format"], report["run_id"]), ("evo-report/1", "r"))
        self.assertSame(report["export"], envelope)
        self.assertEqual(set(report["export"]), ENVELOPE_KEYS)
        self.assertEqual(
            [(m["metric_name"], m["unit"], m["definition_version"]) for m in report["metrics"]],
            [(name, unit, "1") for name, unit in UNITS.items()],
        )
        for metric in report["metrics"]:
            self.assertEqual(set(metric), {"metric_name", "value", "unit", "definition_version"})

    def test_metrics_of_hand_counted_runs(self) -> None:
        # Seed 42, fixture plans: the only set is delivered at the 19th opportunity.
        self.assertSame(
            values(self.report()),
            {
                "score_s": ratio(100, 1),
                "efficiency": ratio(100, 19),
                "waste_invalid": ratio(0, 19),
                "waste_timeout": ratio(0, 19),
                **ZEROS,
            },
        )
        # One of two sets, and all 12 rounds of 4 actors used: 48 opportunities.
        plans = json.loads((ROOT / "fixtures/p0_plans.json").read_text(encoding="utf-8"))
        partial = values(self.mixed(plans, scenario=TWO_TASKS, rounds=12))
        self.assertSame(partial["score_s"], ratio(100, 2))
        self.assertSame(partial["efficiency"], ratio(100, 48))

    def test_events_project_every_field(self) -> None:
        report = self.mixed(ODD_PLANS)
        recorded = report["export"]["run"]["events"]
        self.assertEqual(len(report["events"]), 32)
        for event, source in zip(report["events"], recorded):
            self.assertEqual(set(event), EVENT_KEYS)
            expected = {
                "run_id": "r",
                "event_id": source["seq"],
                "turn_id": source["seq"],
                "round": source["round"],
                "actor_id": source["actor_id"],
                "payload": source["action"],
                "status": "accepted" if source["result"]["accepted"] else "rejected",
                "previous_hash": source["previous_hash"],
                "state_hash": source["state_hash"],
            }
            self.assertSame({key: event[key] for key in expected}, expected)
        first = [event for event in report["events"] if event["actor_id"] == "A01"]
        self.assertSame([event["payload"] for event in first], ODD_ACTIONS)
        self.assertEqual([(e["type"], e["rule_id"]) for e in first], ODD_OUTCOMES)
        self.assertEqual({event["status"] for event in first}, {"rejected"})
        waited = next(e for e in report["events"] if e["actor_id"] == "A03")
        self.assertEqual(
            (waited["type"], waited["rule_id"], waited["status"]), ("WAIT", "OK", "accepted")
        )

    def test_waste_tells_timeouts_from_invalid_actions(self) -> None:
        metrics = values(self.mixed(ODD_PLANS))  # A01: 1 timeout and 7 invalid; A02: 1 timeout
        self.assertSame(metrics["waste_timeout"], ratio(2, 32))
        self.assertSame(metrics["waste_invalid"], ratio(7, 32))
        self.assertSame(metrics["score_s"], ratio(0, 1))
        self.assertSame(metrics["efficiency"], ratio(0, 32))

    def test_cancelled_without_events_has_no_denominator(self) -> None:
        self.begin()
        self.open().cancel("r")
        report = build_report(self.open().export_bound("r"), verified_with())
        self.assertEqual(report["events"], [])
        self.assertSame(
            values(report),
            {
                "score_s": ratio(0, 1),
                "efficiency": "N/A",
                "waste_invalid": "N/A",
                "waste_timeout": "N/A",
                **ZEROS,
            },
        )

    def test_verified_with_and_dependencies(self) -> None:
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        environment = verified_with()
        self.assertEqual(set(environment), {"python", "sqlite", "runtime_dependencies"})
        self.assertEqual(environment["runtime_dependencies"], project["project"]["dependencies"])
        for key in ("python", "sqlite"):
            self.assertRegex(environment[key], r"^\d+\.\d+\.\d+$")


def _set(*path_and_value):
    *path, value = path_and_value

    def apply(report: dict) -> None:
        node = report
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return apply


class Integrity(ReportCase):
    def test_each_integrity_counter_counts_and_its_document_is_refused(self) -> None:
        envelope = self.bound()
        events = envelope["run"]["events"]

        def swapped(run: dict) -> None:
            run["events"][0], run["events"][1] = events[1], events[0]

        def repeated(run: dict) -> None:
            run["events"].append(deepcopy(events[-1]))

        self.assertEqual(integrity(envelope), ZEROS)
        for counter, expected, defect in (
            ("integrity_out_of_order", 1, swapped),
            ("integrity_duplicates", 1, repeated),
            ("integrity_hash_mismatches", 1, _set("events", 3, "previous_hash", "0" * 64)),
            ("integrity_invariant_failures", 1, _set("final_state", "score", 0)),
        ):
            with self.subTest(counter=counter):
                broken = deepcopy(envelope)
                defect(broken["run"])
                self.assertEqual(integrity(broken)[counter], expected)
                with self.assertRaises(ValueError):
                    check_export(broken)


class Commands(ReportCase):
    def test_only_a_final_run_and_never_over_a_file(self) -> None:
        self.paused_at(3)
        output = self.dir / "report.json"
        early = self.cli("report", self.db, "r", output)
        self.assertRefused(early)
        self.assertFalse(output.exists())
        self.finish()
        done = self.cli("report", self.db, "r", output)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["status"], "complete")
        original = output.read_bytes()
        expected = build_report(self.open().export_bound("r"), verified_with())
        self.assertSame(json.loads(original), expected)
        self.assertRefused(self.cli("report", self.db, "r", output))
        self.assertEqual(output.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
