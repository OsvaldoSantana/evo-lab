"""Derived report evo-report/1: contracts/CONTROL_G01.md section 11."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tomllib
import unittest
from unittest import mock

from evo.jsontree import MAX_ACTION_DEPTH
from evo.manifest import check_export
from evo.report import build_report, check_report, integrity, verified_with
from test_control import ROOT, S, canonical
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

    def written(self, report: object, *args: str) -> subprocess.CompletedProcess:
        file = self.dir / "report.json"
        file.write_text(json.dumps(report), encoding="utf-8")
        return self.cli("check-report", file, *args)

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
        self.assertEqual(check_report(report)["events"], 0)

    def test_verified_with_and_dependencies(self) -> None:
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        environment = verified_with()
        self.assertEqual(set(environment), {"python", "sqlite", "runtime_dependencies"})
        self.assertEqual(environment["runtime_dependencies"], project["project"]["dependencies"])
        for key in ("python", "sqlite"):
            self.assertRegex(environment[key], r"^\d+\.\d+\.\d+$")

    def test_verified_with_follows_the_running_environment(self) -> None:
        with mock.patch.object(sys, "version_info", (9, 8, 7, "final", 0)):
            self.assertEqual(verified_with()["python"], "9.8.7")
        with mock.patch.object(sqlite3, "sqlite_version", "6.5.4"):
            self.assertEqual(verified_with()["sqlite"], "6.5.4")


def _set(*path_and_value):
    *path, value = path_and_value

    def apply(report: dict) -> None:
        node = report
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return apply


def _delete(*path):
    def apply(report: dict) -> None:
        node = report
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]

    return apply


# Each edit of a valid report of the complete run must be refused.
REFUSED = {
    "format": _set("format", "evo-report/2"),
    "run_id": _set("run_id", "other"),
    "export hash": _set("export", "manifest_hash", "0" * 64),
    "export plan": _set("export", "manifest", "plans", {}),
    "extra key": _set("extra", 1),
    "missing events": _delete("events"),
    "missing verified_with": _delete("verified_with"),
    "events not a list": _set("events", {}),
    "event removed": _delete("events", -1),
    **{f"event {key}": _set("events", 0, key, "x") for key in EVENT_KEYS},
    "event key added": _set("events", 0, "extra", 1),
    "event_id as float": _set("events", 0, "event_id", 1.0),
    "turn_id as bool": _set("events", 0, "turn_id", True),
    "metric removed": _delete("metrics", -1),
    "metric_name": _set("metrics", 0, "metric_name", "score"),
    "unit": _set("metrics", 0, "unit", "count"),
    "definition_version": _set("metrics", 0, "definition_version", 1),
    "numerator": _set("metrics", 0, "value", "numerator", 1),
    "numerator as float": _set("metrics", 0, "value", "numerator", 100.0),
    "denominator as bool": _set("metrics", 0, "value", "denominator", True),
    "counter": _set("metrics", 4, "value", 1),
    "counter as false": _set("metrics", 4, "value", False),
    "N/A over a number": _set("metrics", 1, "value", "N/A"),
    "verified_with not an object": _set("verified_with", []),
    "verified_with extra": _set("verified_with", "host", "x"),
    "python empty": _set("verified_with", "python", ""),
    "python with a path": _set("verified_with", "python", "/usr/bin/python"),
    "python in other digits": _set("verified_with", "python", "\u0663.\u0661"),
    "sqlite as number": _set("verified_with", "sqlite", 3),
    "dependencies not a list": _set("verified_with", "runtime_dependencies", ""),
    "dependency not text": _set("verified_with", "runtime_dependencies", [1]),
}


class Verification(ReportCase):
    def test_positive_and_external_hash(self) -> None:
        report = self.report()
        digest = report["export"]["manifest_hash"]
        answer = check_report(report, digest)
        self.assertEqual(
            (answer["format"], answer["verified"], answer["external_hash_compared"]),
            ("evo-report/1", True, True),
        )
        self.assertSame(answer["metrics"], report["metrics"])
        self.assertFalse(check_report(report)["external_hash_compared"])
        with self.assertRaises(ValueError):
            check_report(report, "0" * 64)
        # Only the form of verified_with is checked: another environment passes.
        report["verified_with"] = {"python": "3.0", "sqlite": "1", "runtime_dependencies": ["a"]}
        self.assertTrue(check_report(report)["verified"])

    def test_one_field_at_a_time(self) -> None:
        original = self.report()
        for name, edit in REFUSED.items():
            with self.subTest(edit=name):
                report = deepcopy(original)
                edit(report)
                self.assertNotEqual(canonical(report), canonical(original))
                with self.assertRaises(ValueError):
                    check_report(report)
        for other in (None, [], "x", 1):
            with self.subTest(document=other), self.assertRaises(ValueError):
                check_report(other)

    def test_command_refuses_without_a_traceback(self) -> None:
        report = self.report()
        self.assertEqual(self.written(report).returncode, 0)
        for name in ("numerator as float", "turn_id as bool", "verified_with not an object"):
            with self.subTest(edit=name):
                edited = deepcopy(report)
                REFUSED[name](edited)
                self.assertRefused(self.written(edited))
        file = self.dir / "report.json"
        text = json.dumps(report)
        for name, content in {
            "repeated key": ('{"format": "evo-report/1", ' + text[1:]).encode(),
            "not UTF-8": b"\xff\xfe",
            "not JSON": b"{",
            "NaN": text.replace('"definition_version": "1"', '"definition_version": NaN').encode(),
            "deep": b"[" * 100000,
        }.items():
            with self.subTest(content=name):
                file.write_bytes(content)
                self.assertRefused(self.cli("check-report", file))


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
                report = build_report(envelope, verified_with())
                report["export"] = broken
                self.assertRefused(self.written(report))

    def test_what_each_counter_compares(self) -> None:
        envelope = self.bound()
        first = envelope["run"]["events"][0]

        def counted(*edit) -> dict:
            broken = deepcopy(envelope)
            _set(*edit)(broken["run"])
            return integrity(broken)

        # Both ends of the chain are links: the initial state and final_hash.
        for edit in (("events", 0, "previous_hash", "0" * 64), ("final_hash", "0" * 64)):
            with self.subTest(link=edit[:-1]):
                self.assertEqual(counted(*edit), {**ZEROS, "integrity_hash_mismatches": 1})
        # An opportunity is (round, actor), whatever the seq says.
        repeated = deepcopy(envelope)
        repeated["run"]["events"][1].update(round=first["round"], actor_id=first["actor_id"])
        self.assertEqual(integrity(repeated), {**ZEROS, "integrity_duplicates": 1})
        # An equal seq is not out of order; only a smaller one is.
        self.assertEqual(counted("events", 1, "seq", first["seq"]), ZEROS)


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

    def test_new_process_in_another_folder_without_a_database(self) -> None:
        """AT-10: manifest, hashes, state and metrics reproduced from the file alone."""
        self.finished("complete")
        output = self.dir / "report.json"
        written = self.cli("report", self.db, "r", output)
        self.assertEqual(written.returncode, 0, written.stderr)
        kept_outside = json.loads(written.stdout)["manifest_hash"]
        report = json.loads(output.read_text(encoding="utf-8"))
        elsewhere = self.dir / "other folder"
        elsewhere.mkdir()
        (elsewhere / "copy.json").write_bytes(output.read_bytes())
        result = subprocess.run(
            self.command("check-report", "copy.json", "--expect-manifest", kept_outside),
            **self.process({"cwd": elsewhere}, capture_output=True),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        answer = json.loads(result.stdout)
        self.assertSame(answer["metrics"], report["metrics"])
        self.assertEqual(answer["manifest_hash"], kept_outside)
        self.assertEqual(answer["final_hash"], report["export"]["run"]["final_hash"])
        self.assertEqual([path.name for path in Path(elsewhere).iterdir()], ["copy.json"])
        wrong = self.cli("check-report", output, "--expect-manifest", "0" * 64)
        self.assertRefused(wrong)

    def test_action_at_the_nesting_limit(self) -> None:
        action: list = []
        for _ in range(MAX_ACTION_DEPTH - 1):
            action = [action]
        claim = self.begin(plans={"A01": [action]}, max_rounds=1)
        self.open().run(claim)
        output = self.dir / "deep.json"
        written = self.cli("report", self.db, "r", output)
        self.assertEqual(written.returncode, 0, written.stderr)
        checked = self.cli("check-report", output)
        self.assertEqual(checked.returncode, 0, checked.stderr)


if __name__ == "__main__":
    unittest.main()
