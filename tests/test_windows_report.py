"""verify_windows.py always writes its report once the run has begun (W-02).

The Windows-only refusal is replaced so that the failure paths run anywhere; no
drill here is evidence about Windows.
"""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock

from open_files import guarded_folder

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import verify_windows as windows  # noqa: E402


class FakeRunner:
    def __init__(self, error: Exception | None = None) -> None:
        self.error, self.closed = error, False

    def close(self) -> None:
        self.closed = True
        if self.error:
            raise self.error


def passing(drill) -> dict:
    return {"done": True}


def failing(drill) -> dict:
    raise AssertionError("the drill's own failure")


class Report(unittest.TestCase):
    def setUp(self) -> None:
        self.out = guarded_folder(self) / "out"
        self.patch(windows, "refusal", lambda: None)
        self.patch(windows, "clean_tree", lambda out: {"passed": True, "dirty": []})
        self.patch(windows, "suite", lambda out: {"passed": True})
        self.patch(windows, "CLEANUP_SECONDS", 0.3)

    def patch(self, target: object, name: str, value: object) -> None:
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_main(self, *drills) -> tuple[int, dict]:
        self.patch(windows, "DRILLS", drills)
        with mock.patch.object(sys, "argv", ["verify_windows", "--output", str(self.out)]):
            with redirect_stdout(io.StringIO()):
                code = windows.main()
        return code, json.loads((self.out / "windows.json").read_text(encoding="utf-8"))

    def assertFailed(self, code: int, report: dict) -> None:
        self.assertEqual((code, report["passed"]), (1, False), report)

    def test_everything_passing_exits_zero(self) -> None:
        code, report = self.run_main(passing)
        self.assertEqual((code, report["passed"]), (0, True), report)

    def test_a_failing_drill_is_recorded(self) -> None:
        code, report = self.run_main(failing, passing)
        self.assertFailed(code, report)
        self.assertIn("own failure", report["checks"]["failing"]["error"])
        self.assertTrue(report["checks"]["passing"]["passed"])

    def test_a_failing_close_is_recorded_and_the_others_still_close(self) -> None:
        runners = [FakeRunner(OSError("still running")), FakeRunner()]

        def closing_fails(drill) -> dict:
            drill.runners.extend(runners)
            return {}

        code, report = self.run_main(closing_fails)
        self.assertFailed(code, report)
        record = report["checks"]["closing_fails"]
        self.assertIn("still running", record["close_errors"][0])
        self.assertTrue(all(runner.closed for runner in runners))

    def test_a_failing_cleanup_is_retried_and_recorded(self) -> None:
        calls, remove = [], shutil.rmtree

        def locked(path, *args, **kwargs) -> None:
            calls.append(path)
            raise PermissionError("file in use")

        self.patch(windows.shutil, "rmtree", locked)
        code, report = self.run_main(passing)
        self.assertFailed(code, report)
        self.assertIn("file in use", report["checks"]["passing"]["cleanup_error"])
        self.assertGreater(len(calls), 1)
        remove(calls[0])

    def test_a_cleanup_that_succeeds_on_retry_passes(self) -> None:
        calls, remove = [], shutil.rmtree

        def locked_once(path, *args, **kwargs) -> None:
            calls.append(path)
            if len(calls) == 1:
                raise PermissionError("file in use")
            remove(path, *args, **kwargs)

        self.patch(windows.shutil, "rmtree", locked_once)
        code, report = self.run_main(passing)
        self.assertEqual((code, len(calls)), (0, 2), report)
        self.assertFalse(Path(calls[0]).exists())

    def test_a_later_failure_keeps_the_original_error(self) -> None:
        def failing_twice(drill) -> dict:
            drill.runners.append(FakeRunner(OSError("still running")))
            raise AssertionError("the drill's own failure")

        def locked(path, *args, **kwargs) -> None:
            raise PermissionError("file in use")

        remove = shutil.rmtree
        folders = []
        self.patch(windows.shutil, "rmtree", lambda p, *a, **k: folders.append(p) or locked(p))
        code, report = self.run_main(failing_twice)
        remove(folders[0])
        self.assertFailed(code, report)
        record = report["checks"]["failing_twice"]
        self.assertIn("own failure", record["error"])
        self.assertIn("still running", record["close_errors"][0])
        self.assertIn("file in use", record["cleanup_error"])

    def test_a_failure_outside_a_drill_still_writes_the_report(self) -> None:
        def broken(out) -> dict:
            raise OSError("git is gone")

        self.patch(windows, "clean_tree", broken)
        code, report = self.run_main(passing)
        self.assertFailed(code, report)
        self.assertIn("git is gone", report["checks"]["clean_tree"]["error"])

    def test_an_interruption_still_writes_a_failed_report(self) -> None:
        def interrupted(drill) -> dict:
            raise KeyboardInterrupt

        self.patch(windows, "DRILLS", (passing, interrupted))
        with mock.patch.object(sys, "argv", ["verify_windows", "--output", str(self.out)]):
            with redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
                windows.main()
        report = json.loads((self.out / "windows.json").read_text(encoding="utf-8"))
        self.assertFalse(report["passed"], report)


class Refusal(unittest.TestCase):
    def test_outside_windows_nothing_runs(self) -> None:
        out = guarded_folder(self) / "out"
        with mock.patch.object(sys, "platform", "linux"):
            with mock.patch.object(sys, "argv", ["verify_windows", "--output", str(out)]):
                with redirect_stdout(io.StringIO()) as printed:
                    self.assertEqual(windows.main(), 2)
        self.assertIn("refused", printed.getvalue())
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
