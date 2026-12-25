"""Bound export and its verifier: contracts/CONTROL_G01.md sections 6.1 and 6.2 (IR-03)."""

from __future__ import annotations

from contextlib import redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

from hypothesis import given, settings, strategies as st

from evo.__main__ import main
from evo.manifest import check_export, parse_export
from evo.scheduler import replay, run_scripted
from test_control import P, S, ControlCase, canonical

# SHA-256 (line endings normalised) of the file that `control export` wrote at
# 04c781d, before --with-manifest existed: run "r", fixture P0, seed 42.
V1_AT_BASE = {
    "complete": "cede952c9a59d03fab6500b55e3f252a01ac9af38c10cef1820bd916d65bed58",
    "limit": "439f1d4840e23f2a7fe8d19060a3615c1545ada0484f763a72e7ed93f9937b78",
    "cancelled": "04f258500f1449320aa933d7067c5215a9627be53a5e19f4f367d3be16f8dfe2",
}
# name -> (plans, max_rounds, cancel after this many opportunities)
ENDINGS = {"complete": (P, 12, None), "limit": ({}, 2, None), "cancelled": (P, 12, 5)}
ENVELOPE_KEYS = {"format", "run_id", "contract", "manifest", "manifest_hash", "run"}


def reference_hash(envelope: dict) -> str:
    """The contract's definition, computed without the code under test."""
    record = {
        "contract": envelope["contract"],
        "run_id": envelope["run_id"],
        "scenario": envelope["run"]["scenario"],
        "manifest": envelope["manifest"],
    }
    return hashlib.sha256(canonical(record).encode()).hexdigest()


def resealed(envelope: dict) -> dict:
    """What someone who rewrites a file can always do: recompute the hash."""
    envelope["manifest_hash"] = reference_hash(envelope)
    return envelope


class ExportCase(ControlCase):
    def finished(self, ending: str = "complete", pauses: bool = False, plans=None) -> None:
        default, max_rounds, cancel_at = ENDINGS[ending]
        claim = self.begin(plans=default if plans is None else plans, max_rounds=max_rounds)
        controller = self.open()
        done = 0
        while True:
            if done == cancel_at:
                controller.cancel("r")
                return
            event, status = controller.advance("r", claim["epoch"])
            done += 1
            if status != "running":
                return
            if pauses and done % 3 == 1:
                controller.pause("r")
                claim = controller.resume("r")

    def bound(self, ending: str = "complete", **kwargs) -> dict:
        self.db = self.dir / f"{ending}-{len(list(self.dir.iterdir()))}.db"
        self.finished(ending, **kwargs)
        return self.open().export_bound("r")

    def check(self, envelope: object, *args: str) -> subprocess.CompletedProcess:
        file = self.dir / "envelope.json"
        file.write_text(json.dumps(envelope), encoding="utf-8")
        return self.cli("check-export", file, *args)


class Verified(ExportCase):
    def test_every_ending_with_and_without_pauses(self) -> None:
        for ending, (plans, max_rounds, cancel_at) in ENDINGS.items():
            for pauses in (False, True):
                with self.subTest(ending=ending, pauses=pauses):
                    envelope = self.bound(ending, pauses=pauses)
                    self.assertEqual(set(envelope), ENVELOPE_KEYS)
                    self.assertEqual(envelope["format"], "evo-control-export/1")
                    self.assertEqual(envelope["contract"], "evo-control/1")
                    self.assertEqual(envelope["run_id"], "r")
                    self.assertSame(
                        envelope["manifest"],
                        {"seed": 42, "max_rounds": max_rounds, "plans": plans},
                    )
                    self.assertEqual(envelope["manifest_hash"], reference_hash(envelope))
                    controller = self.open()
                    self.assertEqual(
                        controller.status("r")["manifest_hash"], envelope["manifest_hash"]
                    )
                    self.assertSame(envelope["run"], controller.export("r"))
                    self.assertSame(
                        envelope["run"],
                        run_scripted(S, plans, max_rounds=max_rounds, stop_after=cancel_at),
                    )
                    events = envelope["run"]["events"]
                    expected = {
                        "verified": True,
                        "format": "evo-control-export/1",
                        "contract": "evo-control/1",
                        "run_id": "r",
                        "manifest_hash": envelope["manifest_hash"],
                        "external_hash_compared": False,
                        "stop_reason": ending,
                        "events": len(events),
                        "final_hash": envelope["run"]["final_hash"],
                    }
                    self.assertEqual(check_export(envelope), expected)
                    self.assertEqual(
                        check_export(envelope, envelope["manifest_hash"]),
                        {**expected, "external_hash_compared": True},
                    )

    def test_cancelled_before_any_event(self) -> None:
        self.begin()
        self.open().cancel("r")
        envelope = self.open().export_bound("r")
        self.assertEqual(check_export(envelope)["events"], 0)
        envelope["run"]["scenario"]["width"] = 4
        with self.assertRaises(ValueError):
            check_export(resealed(envelope))

    def test_new_process_in_another_folder_without_a_database(self) -> None:
        self.finished("complete")
        export = self.dir / "bound.json"
        written = self.cli("export", self.db, "r", export, "--with-manifest")
        self.assertEqual(written.returncode, 0, written.stderr)
        kept_outside = json.loads(written.stdout)["manifest_hash"]
        elsewhere = self.dir / "other folder"
        elsewhere.mkdir()
        (elsewhere / "copy.json").write_bytes(export.read_bytes())
        self.db.unlink()
        for extra, compared in (((), False), (("--expect-manifest", kept_outside), True)):
            with self.subTest(compared=compared):
                result = subprocess.run(
                    self.command("check-export", "copy.json", *extra),
                    **self.process({"cwd": elsewhere}, capture_output=True),
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                answer = json.loads(result.stdout)
                self.assertIs(answer["external_hash_compared"], compared)
                self.assertEqual(answer["manifest_hash"], kept_outside)
        self.assertEqual([path.name for path in elsewhere.iterdir()], ["copy.json"])

    def test_check_export_never_opens_a_database(self) -> None:
        envelope = self.bound()
        file = self.dir / "bound.json"
        file.write_text(json.dumps(envelope), encoding="utf-8")
        output = io.StringIO()
        argv = ["evo", "control", "check-export", str(file)]
        forbidden = mock.patch.object(sqlite3, "connect", side_effect=AssertionError("opened"))
        with forbidden, mock.patch.object(sys, "argv", argv), redirect_stdout(output):
            self.assertEqual(main(), 0)
        self.assertTrue(json.loads(output.getvalue())["verified"])

    def test_export_with_manifest_keeps_the_rules_of_v1_export(self) -> None:
        self.paused_at(3)
        export = self.dir / "bound.json"
        early = self.cli("export", self.db, "r", export, "--with-manifest")
        self.assertEqual(early.returncode, 2)
        self.assertFalse(export.exists())  # a paused prefix is not final
        self.finish()
        self.assertEqual(self.cli("export", self.db, "r", export, "--with-manifest").returncode, 0)
        original = export.read_bytes()
        again = self.cli("export", self.db, "r", export, "--with-manifest")
        self.assertEqual(again.returncode, 2)
        self.assertEqual(export.read_bytes(), original)

    def test_v1_readers_reject_the_envelope(self) -> None:
        envelope = self.bound()
        with self.assertRaises(ValueError):
            replay(envelope)
        file = self.dir / "bound.json"
        file.write_text(json.dumps(envelope), encoding="utf-8")
        for arguments in (["replay", str(file)], ["ledger-check", str(self.db), "r", str(file)]):
            result = subprocess.run(
                [sys.executable, "-m", "evo", *arguments],
                **self.process({}, capture_output=True),
            )
            self.assertEqual(result.returncode, 2, arguments)
            self.assertNotIn("Traceback", result.stderr)

    def test_export_without_the_option_is_unchanged_since_base(self) -> None:
        for ending, digest in V1_AT_BASE.items():
            with self.subTest(ending=ending):
                self.db = self.dir / f"{ending}.db"
                self.finished(ending)
                export = self.dir / f"{ending}.json"
                self.assertEqual(self.cli("export", self.db, "r", export).returncode, 0)
                data = export.read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest)


def _edit(*path_and_value):
    """Replace one node of the envelope."""
    *path, value = path_and_value

    def apply(envelope: dict) -> None:
        node = envelope
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return apply


def _drop(*path):
    def apply(envelope: dict) -> None:
        node = envelope
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]

    return apply


def _both_limits(envelope: dict) -> None:
    envelope["run"]["max_rounds"] = envelope["manifest"]["max_rounds"] = 11


def _both_seeds(envelope: dict) -> None:
    envelope["run"]["seed"] = envelope["manifest"]["seed"] = 7


def _negated_seed(envelope: dict) -> None:
    envelope["run"]["seed"] = envelope["manifest"]["seed"] = -42  # Random() uses abs(int)


def _executed_plan(envelope: dict) -> None:
    first = envelope["run"]["events"][0]["actor_id"]
    envelope["manifest"]["plans"][first][0] = {"type": "WAIT"}


def _unread_plan(envelope: dict) -> None:
    envelope["manifest"]["plans"]["A01"].append({"type": "WAIT"})


# Edits that no resealing can hide: a rule other than the hash rejects them.
ALWAYS_REJECTED = {
    "executed plan action": _executed_plan,
    "executed event action": _edit("run", "events", 0, "action", {"type": "WAIT"}),
    "seed in run": _edit("run", "seed", 7),
    "seed in manifest": _edit("manifest", "seed", 7),
    "seed in both": _both_seeds,
    "limit in run only": _edit("run", "max_rounds", 11),
    "limit in manifest only": _edit("manifest", "max_rounds", 11),
    "scenario": _edit("run", "scenario", "width", 4),
    "event result": _edit("run", "events", 2, "result", "reason", "CHANGED"),
    "event removed": _drop("run", "events", -1),
    "stop_reason": _edit("run", "stop_reason", "limit"),
    "final_hash": _edit("run", "final_hash", "0" * 64),
    "stop_after": _edit("run", "stop_after", 500),
    "extra envelope key": _edit("extra", 1),
    "extra manifest key": _edit("manifest", "extra", 1),
    "extra run key": _edit("run", "extra", 1),
    "missing envelope key": _drop("manifest_hash"),
    "missing format": _drop("format"),
    "missing manifest key": _drop("manifest", "plans"),
    "missing run key": _drop("run", "stop_after"),
    "1 in place of true": _edit("run", "events", 0, "result", "accepted", 1),
    "boolean seq": _edit("run", "events", 0, "seq", True),
    "unknown format": _edit("format", "evo-control-export/2"),
    "unknown contract": _edit("contract", "evo-control/2"),
    "numeric run_id": _edit("run_id", 1),
    "empty run_id": _edit("run_id", ""),
    "surrogate run_id": _edit("run_id", "\ud800"),
    "boolean seed": _edit("manifest", "seed", True),
    "float seed": _edit("manifest", "seed", 42.0),
    "zero limit": _edit("manifest", "max_rounds", 0),
    "plans as list": _edit("manifest", "plans", []),
    "unknown plan actor": _edit("manifest", "plans", "ghost", []),
    "manifest not an object": _edit("manifest", []),
    "run not an object": _edit("run", None),
}
# Edits only the manifest hash can notice: resealed, they pass without an
# external hash and fail with the one the operator kept (IR-04).
ONLY_THE_HASH = {
    "unread future action": _unread_plan,
    "round limit in both": _both_limits,
    "run_id": _edit("run_id", "other"),
    "seed sign in both": _negated_seed,
}


class Rejected(ExportCase):
    def test_one_field_at_a_time(self) -> None:
        for ending in ("complete", "cancelled"):
            original = self.bound(ending)
            for name, edit in ALWAYS_REJECTED.items():
                with self.subTest(ending=ending, edit=name):
                    envelope = deepcopy(original)
                    edit(envelope)
                    self.assertNotEqual(canonical(envelope), canonical(original))
                    variants = [envelope]
                    if "manifest_hash" in envelope:  # resealing would restore it
                        try:
                            variants.append(resealed(deepcopy(envelope)))
                        except (KeyError, TypeError, UnicodeError):
                            pass  # nothing left to hash
                    for variant in variants:
                        for expected in (None, original["manifest_hash"]):
                            with self.assertRaises(ValueError):
                                check_export(variant, expected)

    def test_manifest_hash_is_compared(self) -> None:
        envelope = self.bound()
        for value in ("0" * 64, envelope["manifest_hash"].upper(), "", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_export({**envelope, "manifest_hash": value})

    def test_expected_hash_is_never_ignored(self) -> None:
        envelope = self.bound()
        for expected in ("", "0" * 64, envelope["manifest_hash"].upper()):
            with self.subTest(expected=expected), self.assertRaises(ValueError):
                check_export(envelope, expected)
        self.assertEqual(self.check(envelope, "--expect-manifest", "").returncode, 2)

    def test_resealing_beats_only_the_self_check(self) -> None:
        for ending in ("complete", "cancelled"):
            original = self.bound(ending)
            for name, edit in ONLY_THE_HASH.items():
                with self.subTest(ending=ending, edit=name):
                    envelope = deepcopy(original)
                    edit(envelope)
                    with self.assertRaises(ValueError):
                        check_export(envelope)  # edit alone: stale hash
                    resealed(envelope)
                    self.assertTrue(check_export(envelope)["verified"])
                    with self.assertRaises(ValueError):
                        check_export(envelope, original["manifest_hash"])

    def test_max_rounds_change_that_v1_replay_accepts(self) -> None:
        """IR-03 itself: the v1 document alone cannot prove the limit."""
        envelope = self.bound()
        envelope["run"]["max_rounds"] = 11
        replay(envelope["run"])
        with self.assertRaises(ValueError):
            check_export(envelope)

    def test_plan_values_are_compared_as_canonical_json(self) -> None:
        plans = {actor: [{"type": "TIMEOUT", "ms": 1}] for actor in S["actors"]}
        envelope = self.bound("limit", plans=plans)
        check_export(envelope)
        first = envelope["run"]["events"][0]["actor_id"]
        envelope["manifest"]["plans"][first][0]["ms"] = True
        with self.assertRaisesRegex(ValueError, "Event 1 differs"):
            check_export(resealed(envelope))

    def test_stop_after_follows_the_way_the_run_ended(self) -> None:
        """v1 replay accepts these; section 6 says the export never writes them."""
        complete = self.bound("complete")
        cancelled = self.bound("cancelled")
        cases = {
            "complete with a count": (complete, len(complete["run"]["events"])),
            "complete beyond": (complete, 500),
        }
        for name, (envelope, value) in cases.items():
            with self.subTest(case=name):
                envelope = deepcopy(envelope)
                envelope["run"]["stop_after"] = value
                replay(envelope["run"])
                with self.assertRaisesRegex(ValueError, "stop_after"):
                    check_export(envelope)
        self.assertEqual(cancelled["run"]["stop_after"], 5)

    def test_longer_or_never_executed_run_is_a_declared_limit(self) -> None:
        """A run is a function of its manifest, so any length can be regenerated."""
        original = self.bound("cancelled")
        envelope = deepcopy(original)
        envelope["run"] = run_scripted(S, P)
        answer = check_export(envelope, original["manifest_hash"])
        self.assertEqual((answer["stop_reason"], answer["events"]), ("complete", 19))
        self.assertNotEqual(answer["final_hash"], original["run"]["final_hash"])

    def test_shorter_cancelled_prefix_is_a_declared_limit(self) -> None:
        """The manifest hash binds what was asked, not where the run stopped."""
        original = self.bound("complete")
        envelope = deepcopy(original)
        envelope["run"] = run_scripted(S, P, stop_after=5)
        answer = check_export(envelope, original["manifest_hash"])
        self.assertEqual((answer["stop_reason"], answer["events"]), ("cancelled", 5))
        self.assertNotEqual(answer["final_hash"], original["run"]["final_hash"])

    def test_cli_errors_are_clean(self) -> None:
        envelope = self.bound()
        deep = "[" * 200_000 + "]" * 200_000
        nested = json.dumps(envelope).replace('"plans": {', f'"plans": {{"A01": {deep}, ', 1)
        repeated = json.dumps(envelope).replace('"run_id": "r"', '"run_id": "x", "run_id": "r"')
        cases = {
            "deeply nested": deep.encode(),
            "nested inside": nested.encode(),
            "repeated key": repeated.encode(),
            "not json": b"{",
            "empty": b"",
            "not utf-8": b"\xff\xfe\x00",
            "huge integer": b'{"format": ' + b"9" * 10_000 + b"}",
            "scalar": b"1",
            "v1 document": json.dumps(envelope["run"]).encode(),
        }
        for name, data in cases.items():
            with self.subTest(case=name):
                file = self.dir / "bad.json"
                file.write_bytes(data)
                result = self.cli("check-export", file)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertTrue(result.stderr.startswith("EVO: "), result.stderr)
        missing = self.cli("check-export", self.dir / "missing.json")
        self.assertEqual(missing.returncode, 2)
        self.assertNotIn("Traceback", missing.stderr)

    def test_repeated_key_is_refused_by_the_parser(self) -> None:
        self.assertEqual(parse_export('{"a": 1, "b": {"a": 2}}'), {"a": 1, "b": {"a": 2}})
        for text in ('{"a": 1, "a": 1}', '{"b": {"a": 1, "a": 2}}'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_export(text)
        with self.assertRaises(ValueError):
            parse_export("[" * 200_000 + "]" * 200_000)


JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=8),
    lambda children: (
        st.lists(children, max_size=3) | st.dictionaries(st.text(max_size=8), children, max_size=3)
    ),
    max_leaves=6,
)


def _paths(value: object, prefix: tuple = ()):
    yield prefix
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _paths(child, (*prefix, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _paths(child, (*prefix, index))


class SingleNodeProperty(ExportCase):
    def test_any_changed_node_fails_against_the_kept_hash(self) -> None:
        original = self.bound("cancelled")
        paths = [path for path in _paths(original) if path]

        @settings(max_examples=600, deadline=None, derandomize=True, database=None)
        @given(st.sampled_from(paths), JSON_VALUES)
        def replace_node(path: tuple, value: object) -> None:
            envelope = deepcopy(original)
            _edit(*path, value)(envelope)
            if canonical(envelope) == canonical(original):
                return
            try:
                check_export(envelope, original["manifest_hash"])
            except ValueError:
                return
            raise AssertionError(f"accepted a changed {path}")

        replace_node()


if __name__ == "__main__":
    unittest.main()
