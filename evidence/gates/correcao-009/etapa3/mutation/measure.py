"""Run scripts/measure_mutation.py unchanged, adjusted for the current tests.

The secret rule tests read contracts/, which that script does not put in the
mutated copy, so it is added. Three tests are left out. One reads a file under
evidence/, which the script never copies. Two depend on how many Python frames
fit below the recursion limit: mutmut wraps every function in a trampoline,
which moves that point. All three fail before any mutant is applied, and the
statistics run stops. They are left out of the measurement only, never of the
gates. Fewer tests can only lower the score.

Usage, from the repository root, with the arguments of measure_mutation.py:
    uv run --locked --with mutmut==3.10.0 python \\
        evidence/gates/correcao-009/etapa3/mutation/measure.py --output DIR --work WORKDIR
"""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[5] / "scripts"))

import measure_mutation as measure  # noqa: E402

LEFT_OUT = [
    "tests/test_secret_rules.py::Rules::test_the_repro_output_hash_is_recomputed",
    "tests/test_cli_refusals.py::DeeplyNestedInput"
    "::test_nesting_the_parser_accepts_but_the_run_cannot_copy",
    "tests/test_checkpoint_processes.py::Demo"
    "::test_the_database_does_not_lower_the_accepted_nesting",
]

copied = "also_copy=\n    fixtures/\n"
if measure.SETTINGS.count(copied) != 1:
    raise SystemExit("the settings of measure_mutation.py changed")
measure.SETTINGS = measure.SETTINGS.replace(copied, copied + "    contracts/\n")

anchor = f"    --deselect={measure.DESELECTED}\n"
if measure.SETTINGS.count(anchor) != 1:
    raise SystemExit("the settings of measure_mutation.py changed")
extra = "".join(f"    --deselect={name}\n" for name in LEFT_OUT)
measure.SETTINGS = measure.SETTINGS.replace(anchor, anchor + extra)
measure.DESELECTED = [measure.DESELECTED, *LEFT_OUT]  # recorded in the report

if __name__ == "__main__":
    raise SystemExit(measure.main())
