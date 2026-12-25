"""Guard of the temporary folders of tests that open databases (W-01).

Windows cannot delete a file that SQLite still holds open; Linux can, so a
leaked connection passes unseen here. Before a folder is deleted, the guard
asks Linux which files this process still has open inside it. The garbage
collector is paused while the test runs, so that a connection kept alive only
by a reference cycle is not released by chance before the check. It is never
forced to run, which would hide the defect. Outside Linux there is no
/proc/self/fd: the guard only creates and removes the folder.
"""

from __future__ import annotations

import gc
import os
from pathlib import Path
import sys
import tempfile
import unittest


def open_inside(folder: Path) -> list[str]:
    """Files under `folder` that this process has open (Linux only)."""
    descriptors = Path("/proc/self/fd")
    if not descriptors.is_dir():
        return []
    prefix = os.path.realpath(folder) + os.sep
    found = []
    for entry in descriptors.iterdir():
        try:
            target = os.readlink(entry)
        except OSError:  # closed while we were listing
            continue
        if target.startswith(prefix):
            found.append(target[len(prefix) :])
    return sorted(found)


class GuardedFolder:
    """A temporary folder that must have no file left open when it is removed."""

    def __init__(self) -> None:
        self._collecting = sys.platform == "linux" and gc.isenabled()
        if self._collecting:
            gc.disable()
        self._temp = tempfile.TemporaryDirectory()
        self.path = Path(self._temp.name)

    def close(self) -> None:
        try:
            left = open_inside(self.path)
            self._temp.cleanup()
        finally:
            if self._collecting:
                gc.enable()
        if left:
            raise AssertionError(f"files left open in the temporary folder: {left}")


def guarded_folder(case: unittest.TestCase) -> Path:
    """Call first in setUp: cleanups run in reverse, so the check runs last."""
    folder = GuardedFolder()
    case.addCleanup(folder.close)
    return folder.path
