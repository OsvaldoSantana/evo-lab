"""`replay` checks the settings of the document it reads, not only of new runs."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from evo.scheduler import replay, run_scripted

ROOT = Path(__file__).resolve().parents[1]
S = json.loads((ROOT / "fixtures/p0.json").read_text(encoding="utf-8"))
P = json.loads((ROOT / "fixtures/p0_plans.json").read_text(encoding="utf-8"))


class StoredSettings(unittest.TestCase):
    def test_a_stop_after_that_is_not_a_count_is_refused(self) -> None:
        run = run_scripted(S, P, stop_after=5)
        replay(run)
        # 5.0 equals the number of events, so only the check of its type refuses it.
        for value in (5.0, -1, "5"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "^invalid stop_after$"):
                    replay(dict(run, stop_after=value))


if __name__ == "__main__":
    unittest.main()
