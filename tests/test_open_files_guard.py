"""The open-file guard detects what Windows would refuse to delete (W-01).

On Linux it must report a file left open; elsewhere it must report nothing and
let the folder go. Neither branch is skipped.
"""

from __future__ import annotations

import gc
from pathlib import Path
import sqlite3
import sys
import unittest

from open_files import GuardedFolder, open_inside

LINUX = sys.platform == "linux"


class Guard(unittest.TestCase):
    def test_a_file_left_open_is_detected(self) -> None:
        folder = GuardedFolder()
        stream = (folder.path / "left.db").open("w", encoding="utf-8")
        try:
            self.assertEqual(open_inside(folder.path), ["left.db"] if LINUX else [])
            if LINUX:
                with self.assertRaisesRegex(AssertionError, "left.db"):
                    folder.close()
                self.assertFalse(folder.path.exists())
        finally:
            stream.close()
        if not LINUX:
            folder.close()

    def test_closed_files_pass(self) -> None:
        folder = GuardedFolder()
        (folder.path / "done.db").write_text("x", encoding="utf-8")
        self.assertEqual(open_inside(folder.path), [])
        folder.close()
        self.assertFalse(folder.path.exists())

    def test_a_connection_in_a_reference_cycle_is_not_released_by_chance(self) -> None:
        class Holder:
            def __init__(self, path: Path) -> None:
                self.db = sqlite3.connect(path)
                self.db.execute("CREATE TABLE t (x)")
                self.cycle = self

        folder = GuardedFolder()
        try:
            self.assertEqual(gc.isenabled(), not LINUX)
            connection = Holder(folder.path / "cycle.db").db  # only the cycle keeps the holder
            del connection
            for _ in range(20_000):
                [[]]  # allocations that would trigger an automatic collection
            self.assertEqual(open_inside(folder.path), ["cycle.db"] if LINUX else [])
        finally:
            gc.collect()  # after the check: releases the leak this test made
            folder.close()
        self.assertTrue(gc.isenabled())

    def test_a_test_case_that_leaks_is_reported(self) -> None:
        from test_control import ControlCase

        class Leaking(ControlCase):
            def runTest(self) -> None:
                self.stream = (self.dir / "lab.db").open("w", encoding="utf-8")
                if not LINUX:
                    self.stream.close()  # elsewhere an open file would break the removal

        case = Leaking()
        result = unittest.TestResult()
        try:
            case.run(result)
        finally:
            case.stream.close()
        self.assertEqual(result.failures + result.errors != [], LINUX, result.errors)


if __name__ == "__main__":
    unittest.main()
