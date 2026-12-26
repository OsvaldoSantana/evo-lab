"""The tests and the secret scan must not use the repository named by GIT_DIR (JZ-10).

The variables only ever point at a disposable repository built here, without them.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import scan_g01 as scan  # noqa: E402

WRITERS = ("tests/test_gate_scripts.py", "tests/test_secret_rules.py")


def clean_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]
    command = ["git", *identity, "-c", "commit.gpgsign=false", *args]
    done = subprocess.run(command, cwd=repo, env=clean_env(), capture_output=True, check=True)
    return done.stdout.decode().strip()


def disposable(folder: Path) -> Path:
    repo = folder / "disposable"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    return repo


def snapshot(repo: Path) -> dict[str, bytes | None]:
    """Every entry of the repository, .git included; None for a directory."""
    return {
        path.relative_to(repo).as_posix(): None if path.is_dir() else path.read_bytes()
        for path in repo.rglob("*")
    }


@pytest.mark.parametrize("every_variable", [False, True], ids=["git_dir", "every_variable"])
def test_tests_leave_the_pointed_repository_alone(tmp_path: Path, every_variable: bool) -> None:
    repo = disposable(tmp_path)
    pointed = {"GIT_DIR": str(repo / ".git")}
    if every_variable:
        pointed |= {
            "GIT_WORK_TREE": str(repo),
            "GIT_INDEX_FILE": str(repo / ".git/index"),
            "GIT_OBJECT_DIRECTORY": str(repo / ".git/objects"),
            "GIT_COMMON_DIR": str(repo / ".git"),
        }
    before = snapshot(repo)
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    command += [f"--basetemp={tmp_path / 'inner'}", *WRITERS]
    done = subprocess.run(
        command, cwd=ROOT, env=clean_env() | pointed, capture_output=True, text=True, timeout=180
    )
    after = snapshot(repo)
    changed = sorted(n for n in before.keys() | after.keys() if before.get(n, 0) != after.get(n, 0))
    assert not changed, changed
    assert done.returncode == 0, done.stdout[-3000:]


def test_scan_reads_its_own_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = disposable(tmp_path)
    expected = git(ROOT, "rev-parse", "HEAD")
    assert git(repo, "rev-parse", "HEAD") != expected
    monkeypatch.setenv("GIT_DIR", str(repo / ".git"))
    assert scan.git("rev-parse", "HEAD", repo=ROOT).decode().strip() == expected
