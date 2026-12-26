"""Run scripts/measure_mutation.py unchanged, adjusted for the current tests.

The secret rule tests read contracts/, which that script does not put in the
mutated copy, so it is added. One more test is left out: it reads a file under
evidence/, which the script never copies. The depth tests stay in the
measurement: since revision 6 nothing they exercise depends on the Python stack.

Usage, from the repository root, with the arguments of measure_mutation.py:
    uv run --locked --with mutmut==3.10.0 python \\
        evidence/gates/correcao-015/mutation/measure.py --output DIR --work WORKDIR
"""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))

import measure_mutation as measure  # noqa: E402

LEFT_OUT = "tests/test_secret_rules.py::Rules::test_the_repro_output_hash_is_recomputed"

copied = "also_copy=\n    fixtures/\n"
if measure.SETTINGS.count(copied) != 1:
    raise SystemExit("the settings of measure_mutation.py changed")
measure.SETTINGS = measure.SETTINGS.replace(copied, copied + "    contracts/\n")

anchor = f"    --deselect={measure.DESELECTED}\n"
if measure.SETTINGS.count(anchor) != 1:
    raise SystemExit("the settings of measure_mutation.py changed")
measure.SETTINGS = measure.SETTINGS.replace(anchor, anchor + f"    --deselect={LEFT_OUT}\n")
measure.DESELECTED = [measure.DESELECTED, LEFT_OUT]  # recorded in the report

if __name__ == "__main__":
    raise SystemExit(measure.main())
