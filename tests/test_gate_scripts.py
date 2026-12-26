"""The G01 gate only counts as evidence of a commit on an unchanged tree (IR-02)."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load_gate():
    spec = importlib.util.spec_from_file_location("verify_g01", ROOT / "scripts/verify_g01.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CleanTree(unittest.TestCase):
    def setUp(self) -> None:
        # GIT_DIR and the like would send these commits to another repository.
        self.enterContext(mock.patch.dict(os.environ))
        for key in [key for key in os.environ if key.startswith("GIT_")]:
            del os.environ[key]
        self.gate = load_gate()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name) / "repo with spaces"
        self.write("src/evo/module.py", "VALUE = 1\n")
        self.write("evidence/old/gate.log", "PASS\n")
        shutil.copy2(ROOT / ".gitignore", self.repo / ".gitignore")
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.commit()

    def write(self, name: str, text: str = "x = 1\n") -> Path:
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)

    def commit(self) -> None:
        identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]
        self.git("add", "-A")
        self.git(*identity, "-c", "commit.gpgsign=false", "commit", "-qm", "base")

    def check(self) -> dict:
        return self.gate.clean_tree(self.repo, root=self.repo)

    def assertDirty(self, name: str) -> None:
        result = self.check()
        self.assertFalse(result["passed"], result)
        self.assertTrue(any(line.endswith(name) for line in result["dirty"]), result)

    def test_clean_tree_passes(self) -> None:
        self.assertEqual(self.check(), {"passed": True, "dirty": []})

    def test_untracked_files_outside_evidence_fail(self) -> None:
        for name in (
            "conftest.py",
            "pytest.ini",
            "setup.cfg",
            "src/evo/extra.py",
            "tests/conftest.py",
            "docs/note.md",
            "evidence-copy/gate.log",
            "evidence",
        ):
            with self.subTest(name=name):
                if name == "evidence":
                    shutil.rmtree(self.repo / "evidence")
                    self.git("rm", "-rq", "--cached", "evidence")
                    self.commit()
                path = self.write(name)
                self.assertDirty(name)
                path.unlink()

    def test_new_evidence_does_not_fail(self) -> None:
        self.write("evidence/retest-release/verification.json", "{}\n")
        self.write("evidence/retest-release/tests.log", "ok\n")
        self.assertEqual(self.check(), {"passed": True, "dirty": []})

    def test_changed_or_staged_files_fail(self) -> None:
        for name, content in (
            ("src/evo/module.py", "VALUE = 2\n"),
            ("evidence/old/gate.log", "edited\n"),
            (".gitignore", "conftest.py\n"),
        ):
            with self.subTest(name=name):
                original = (self.repo / name).read_bytes()
                self.write(name, content)
                self.assertDirty(name)
                (self.repo / name).write_bytes(original)
        (self.repo / "evidence/old/gate.log").unlink()
        self.assertDirty("evidence/old/gate.log")
        self.git("checkout", "--", ".")
        self.write("evidence/new.log")
        self.git("add", "evidence/new.log")
        self.assertDirty("evidence/new.log")

    def test_local_ignore_rules_cannot_hide_a_file(self) -> None:
        self.write("tests/.gitignore", "*\n")
        self.write("tests/conftest.py")
        self.assertDirty("tests/conftest.py")
        shutil.rmtree(self.repo / "tests")
        self.write(".git/info/exclude", "conftest.py\n")
        self.write("conftest.py")
        self.assertDirty("conftest.py")

    def test_outside_a_repository_fails_closed(self) -> None:
        plain = self.repo.parent / "not a repository"
        plain.mkdir()
        self.assertFalse(self.gate.clean_tree(plain, root=plain)["passed"])


if __name__ == "__main__":
    unittest.main()
