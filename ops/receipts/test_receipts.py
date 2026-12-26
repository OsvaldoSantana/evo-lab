"""Impressão, recibos e regra de decisão do A/B, sem rodar os gates reais."""

import ast
import importlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts/verify_g01.py"
PROTECTED = next(
    ast.literal_eval(node.value)
    for node in ast.parse(GATE.read_text(encoding="utf-8")).body
    if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "PROTECTED"
)
ENV = {"python": "3.12.3", "sqlite": "3.45.1", "system": "Linux x86_64"}
FILES = ["src/evo/a.py", "tests/t.py", "contracts/c.md", "uv.lock", "docs/d.md", ".gitignore"]
REPRO = "evidence/gates/D00-D01/findings/repro.txt"
SHAS = ("a" * 40, "b" * 40, "c" * 40)
PRINT = "1234567" + "0" * 57


class Repo(unittest.TestCase):
    def setUp(self):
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
        return importlib.import_module("fingerprint").fingerprint(
            self.repo, gate, ["run", gate], env, commit
        )


class Fingerprint(Repo):
    def test_same_input_same_print_and_docs_do_not_count(self):
        before = self.of()
        self.assertRegex(before, r"^[0-9a-f]{64}$")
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

    def test_environment_accepts_only_non_empty_text(self):
        for value in (True, ["3.45"], 3):
            self.assertIsNone(self.of(env={**ENV, "sqlite": value}), value)
        fp = importlib.import_module("fingerprint")
        for out in ("not json", '{"python": true}', "[]"):
            done = subprocess.CompletedProcess([], 0, out, "")
            with mock.patch.object(fp.subprocess, "run", return_value=done):
                self.assertIsNone(fp.environment(self.repo), out)

    def test_non_literal_protected_or_missing_input_gives_no_print(self):
        for source in ("sorted(['uv.lock'])", "['uv.lock', 'missing.py']", "[", "'uv.lock'"):
            self.write("scripts/verify_g01.py", f"PROTECTED = {source}\n")
            with self.subTest(source=source):
                self.assertIsNone(self.of())
        self.write("scripts/verify_g01.py", "PROTECTED = ['uv.lock']\nPROTECTED += ['x']\n")
        self.assertIsNone(self.of())
        self.git("rm", "-rq", "contracts")
        self.git("commit", "-qm", "c")
        self.assertIsNone(self.of("release"))

    def test_only_repro_may_be_absent_and_it_is_part_of_the_print(self):
        before = self.of("release")
        self.assertIsNotNone(before)
        self.write(REPRO, "x\n")
        self.assertNotEqual(self.of("release"), before)


class GitState(Repo):
    def setUp(self):
        super().setUp()
        self.base = self.head()
        self.write("scripts/verify_g01.py", f"BASE = {self.base!r}\n")

    def head(self, repo=None):
        command = ["git", "rev-parse", "HEAD"]
        return subprocess.check_output(command, cwd=repo or self.repo, text=True).strip()

    def safe(self, repo=None, sha=None):
        repo = repo or self.repo
        rc = importlib.import_module("receipts")
        return rc.safe_to_reuse(repo, sha or self.head(repo))

    def test_clean_full_state_is_safe_and_dirty_or_other_head_is_not(self):
        self.assertTrue(self.safe())
        self.assertFalse(self.safe(sha=self.base))
        self.assertFalse(self.safe(sha=self.head()[:7]))
        (self.repo / "evidence/new log").parent.mkdir(exist_ok=True)
        (self.repo / "evidence/new log").write_text("x")
        self.assertTrue(self.safe())
        (self.repo / "conftest.py").write_text("x")
        self.assertFalse(self.safe())

    def test_hidden_index_flags_are_not_safe(self):
        for flag in ("assume-unchanged", "skip-worktree"):
            self.git("update-index", f"--{flag}", "uv.lock")
            (self.repo / "uv.lock").write_text("changed")
            with self.subTest(flag=flag):
                self.assertFalse(self.safe())
            self.git("update-index", f"--no-{flag}", "uv.lock")
            self.git("checkout", "--", "uv.lock")

    def test_shallow_clone_or_absent_base_is_not_safe(self):
        with tempfile.TemporaryDirectory() as temp:
            url = self.repo.as_uri()
            command = ["git", "clone", "-q", "--depth=1", url, temp]
            subprocess.run(command, check=True, capture_output=True)
            self.assertFalse(self.safe(Path(temp)))
        for source in (f"BASE = {'0' * 40!r}\n", "BASE = str(1)\n", ""):
            self.write("scripts/verify_g01.py", source)
            with self.subTest(source=source):
                self.assertFalse(self.safe())


class Receipts(unittest.TestCase):
    def setUp(self):
        self.rc = importlib.import_module("receipts")
        self.ran, self.store = [], []

    def unit(
        self, sha=SHAS[0], fail=(), safe=True, arm="B", phase="m1", par=1, forged={}, drop=None
    ):
        def run(gate):
            self.ran.append(gate)
            code = int(gate in fail)
            data = {"exit_code": code, "result": "FAIL" if code else "PASS", "segundos": 10.0}
            data = {**data, **forged}
            data.pop(drop, None)
            return data

        context = {"fase": phase, "par": par, "estado": sha[:7], "sha": sha[:7]}
        args = (arm, context, sha, SHAS, self.store, run, lambda g: PRINT, lambda: safe)
        return self.rc.run_unit(*args)

    def reused(self, rows):
        return [r["gate"] for r in rows if r["reaproveitado"]]

    def receipt(self, **change):
        base = {"phase": "m1", "arm": "B", "par": 1, "gate": "g01", "digest": PRINT}
        base |= {"sha": SHAS[0], "exit_code": 0, "result": "PASS"}
        return self.rc.Receipt(**base | change)

    def hit(self, receipt, gate="g01", digest=PRINT, sha=SHAS[1], par=1):
        return self.rc.reusable([receipt], par, SHAS, sha, gate, digest)

    def test_scan_and_previous_fail_are_never_reused(self):
        self.assertTrue(self.hit(self.receipt()))
        # fmt: off
        for key, value in (
            ("gate", "scan"), ("result", "FAIL"), ("arm", "A"), ("phase", "m2"), ("par", 2),
            ("par", True), ("exit_code", 1), ("exit_code", False), ("digest", "f" * 64),
            ("digest", PRINT[:7] + "f" * 57), ("sha", SHAS[1]), ("sha", SHAS[2]), ("sha", "d" * 40),
        ):
            # fmt: on
            change = {key: value}
            with self.subTest(change=change):
                gate = change.get("gate", "g01")
                self.assertFalse(self.hit(self.receipt(**change), gate))
        for digest in (None, "", "N/D", PRINT[:7]):
            self.assertFalse(self.hit(self.receipt(digest=digest), digest=digest), digest)

    def test_an_external_dictionary_never_authorizes_reuse(self):
        row = {"fase": "m1", "par": 1, "braco": "B", "gate": "g01", "inputs": PRINT}
        row |= {"result": "PASS", "reaproveitado": 0}
        for extra in ({}, {"exit_code": 1}, {"exit_code": 0}, {"par": True}):
            self.assertFalse(self.hit(row | extra), extra)

    def test_only_a_completed_passing_run_creates_a_receipt(self):
        for change in ({"exit_code": None}, {"exit_code": 1}, {"exit_code": False}):
            self.unit(forged=change)
        self.unit(drop="exit_code")
        self.unit(par=True)
        self.unit(arm="A")
        self.unit(phase="m2")
        self.unit(safe=False)
        self.assertEqual(self.store, [])

    def test_the_gate_return_cannot_override_identity(self):
        forged = {"braco": "A", "gate": "scan", "estado": "x", "sha": "x", "par": 9}
        forged |= {"fase": "x", "inputs": "N/D", "reaproveitado": True}
        rows = self.unit(forged=forged)
        self.assertEqual({r["braco"] for r in rows}, {"B"})
        self.assertEqual({(r["par"], r["fase"], r["sha"]) for r in rows}, {(1, "m1", "aaaaaaa")})
        self.assertEqual({r["inputs"] for r in rows}, {"1234567"})
        self.assertEqual(self.reused(rows), [])
        self.assertIn("release", [r["gate"] for r in rows])

    def test_preflight_pass_does_not_skip_a_gate_without_receipt(self):
        self.unit()
        self.assertEqual(self.ran, [*self.rc.PREFLIGHT, "release", "g01"])

    def test_receipt_reuses_gates_but_never_the_scan_or_an_unsafe_tree(self):
        self.unit()
        self.ran.clear()
        rows = self.unit(SHAS[1])
        self.assertEqual(self.ran, list(self.rc.PREFLIGHT))
        self.assertEqual(self.reused(rows), ["release", "g01"])
        self.assertEqual(len(self.store), 2)  # reaproveitar não cria recibo
        self.assertEqual(self.reused(self.unit(SHAS[1], par=2)), [])
        self.ran.clear()
        self.unit(SHAS[2], safe=False)
        self.assertIn("g01", self.ran)

    def test_preflight_stops_at_the_first_fail(self):
        self.unit(fail=("preflight_lint",))
        self.assertEqual(self.ran, ["preflight_lint"])


if __name__ == "__main__":
    unittest.main()
