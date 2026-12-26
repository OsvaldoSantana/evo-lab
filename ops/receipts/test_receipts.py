"""Impressão, recibos e regra de decisão do A/B, sem rodar os gates reais."""

import ast
import importlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ops/metrics"))
GATE = ROOT / "scripts/verify_g01.py"
PROTECTED = next(
    ast.literal_eval(node.value)
    for node in ast.parse(GATE.read_text(encoding="utf-8")).body
    if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "PROTECTED"
)
ENV = {"python": "3.12.3", "sqlite": "3.45.1", "system": "Linux x86_64"}
FILES = ["src/evo/a.py", "tests/t.py", "contracts/c.md", "uv.lock", "docs/d.md"]


class Fingerprint(unittest.TestCase):
    def setUp(self):
        self.fp = importlib.import_module("fingerprint")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.git("init", "-q")
        self.protected = [p if "." in Path(p).name else f"{p}/f" for p in PROTECTED]
        for name in FILES + self.protected:
            self.write(name, "x\n")
        self.write("scripts/verify_g01.py", f"PROTECTED = {PROTECTED!r}\n")

    def git(self, *args):
        base = ["git", "-c", "user.name=t", "-c", "user.email=t@noreply", "-c", "commit.gpgsign=0"]
        subprocess.run([*base, *args], cwd=self.repo, check=True, capture_output=True)

    def write(self, name, text):
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "c", "--allow-empty")

    def of(self, gate="g01", env=ENV, commit="HEAD"):
        return self.fp.fingerprint(self.repo, gate, ["run", gate], env, commit)

    def test_same_input_same_print_and_docs_do_not_count(self):
        before = self.of()
        self.assertRegex(before, r"^[0-9a-f]{7}$")
        self.write("docs/d.md", "y\n")
        self.assertEqual(self.of(), before)

    def test_one_byte_changes_the_g01_print(self):
        for name in FILES[:4] + self.protected:
            before = self.of()
            self.write(name, (self.repo / name).read_text() + "y")
            with self.subTest(name=name):
                self.assertNotEqual(self.of(), before)

    def test_python_version_changes_the_print(self):
        self.assertNotEqual(self.of(env={**ENV, "python": "3.12.4"}), self.of())

    def test_unknown_environment_and_missing_commit_give_no_print(self):
        self.assertIsNone(self.of(env=None))
        self.assertIsNone(self.of(env={**ENV, "sqlite": ""}))
        self.assertIsNone(self.of(commit="0" * 40))


def passed(gate, inputs="abc1234", result="PASS", **extra):
    base = {"fase": "m1", "par": 1, "braco": "B", "gate": gate, "result": result}
    return {**base, "inputs": inputs, "reaproveitado": False, **extra}


class Receipts(unittest.TestCase):
    def setUp(self):
        self.ab = importlib.import_module("ab")
        self.ran = []

    def unit(self, rows, fail=(), clean=True, arm="B", phase="m1"):
        def run(gate):
            self.ran.append(gate)
            code = int(gate in fail)
            stamp = f"2026-12-26T10:00:{len(self.ran):02d}Z"
            result = "FAIL" if code else "PASS"
            data = {"exit_code": code, "result": result, "segundos": 10.0}
            return {**data, "inicio": stamp, "fim": stamp}

        context = {"fase": phase, "par": 1, "estado": "a4957c7", "sha": "a4957c7"}
        return self.ab.run_unit(arm, rows, context, run, lambda g: "abc1234", lambda: clean)

    def test_scan_and_previous_fail_are_never_reused(self):
        rows = [passed("scan"), passed("release", result="FAIL"), passed("g01", braco="A")]
        rows += [passed("g01", par=2), passed("g01", inputs="fff0000"), passed("g01", inputs=None)]
        for gate in ("scan", "release", "g01"):
            self.assertFalse(self.ab.reusable(rows, 1, gate, "abc1234"), gate)
        self.assertFalse(self.ab.reusable([passed("g01", inputs=None)], 1, "g01", None))

    def test_preflight_pass_does_not_skip_a_gate_without_receipt(self):
        self.unit([])
        self.assertEqual(self.ran, [*self.ab.PREFLIGHT, "release", "g01"])

    def test_receipt_reuses_gates_but_never_the_scan_or_a_dirty_tree(self):
        receipts = [passed("release"), passed("g01")]
        rows = self.unit(receipts)
        self.assertEqual(self.ran, list(self.ab.PREFLIGHT))
        self.assertEqual([r["gate"] for r in rows if r["reaproveitado"]], ["release", "g01"])
        self.ran.clear()
        self.unit(receipts, clean=False)
        self.assertIn("g01", self.ran)

    def test_preflight_stops_at_the_first_fail(self):
        self.unit([], fail=("preflight_lint",))
        self.assertEqual(self.ran, ["preflight_lint"])

    def test_events_are_accepted_and_reuse_is_not_an_execution(self):
        rows = self.unit([], arm="A") + self.unit([passed("release"), passed("g01")])
        events = self.ab.events(rows)
        self.assertEqual(len(events), 4)  # A: release, g01, scan; B: só a varredura
        self.assertEqual(importlib.import_module("evo_metrics").validate(events), [])

    def test_divergence_and_bands(self):
        rows = self.unit([], arm="A") + self.unit([], fail=("release",))
        self.assertEqual(self.ab.summarize(rows)["decisao"], "não adotar")
        self.assertIsNone(self.ab.summarize(rows)["reducao_mediana"])  # menos de 3 pares
        for value, word in ((0.2, "apto"), (0.19, "justificar"), (0.09, "descartar")):
            self.assertTrue(self.ab.decide(value, [], []).startswith(word))
        self.assertEqual(self.ab.decide(0.5, [], ["a4957c7 g01"]), "INDETERMINADO")


if __name__ == "__main__":
    unittest.main()
