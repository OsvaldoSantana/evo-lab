"""Mutation score of control.py alone, over the wrapper of correcao-015 (EVO-PROMPT-017).

Usage: as that wrapper, with --output and --work.
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "correcao-015" / "mutation"))
from measure import measure  # noqa: E402  (that wrapper adjusts the script on import)

ONLY = "src/evo/control.py"
listed = "".join(f"    {path}\n" for path in measure.CRITICAL + measure.SEPARATE)
if measure.SETTINGS.count(f"only_mutate=\n{listed}") != 1:
    raise SystemExit("the settings of measure_mutation.py changed")
measure.SETTINGS = measure.SETTINGS.replace(listed, f"    {ONLY}\n")
measure.CRITICAL[:], measure.SEPARATE[:] = [ONLY], []

if __name__ == "__main__":
    raise SystemExit(measure.main())
