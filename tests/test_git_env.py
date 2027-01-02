"""The tests and the secret scan must not use the repository named by GIT_DIR (JZ-10).

The variables only ever point at a disposable repository built here, without them.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))  # the scripts import one another


def load(name: str, root: Path = ROOT):
    """The script of this tree, run as if it lived in `root`."""
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(root / f"scripts/{name}.py")
    spec.loader.exec_module(module)
    return module


scan = load("scan_g01")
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


def variables(repo: Path, every_variable: bool) -> dict[str, str]:
    pointed = {"GIT_DIR": str(repo / ".git")}
    if every_variable:
        pointed |= {
            "GIT_WORK_TREE": str(repo),
            "GIT_INDEX_FILE": str(repo / ".git/index"),
            "GIT_OBJECT_DIRECTORY": str(repo / ".git/objects"),
            "GIT_COMMON_DIR": str(repo / ".git"),
        }
    return pointed


def clone(folder: Path, name: str) -> Path:
    git(ROOT, "clone", "-q", str(ROOT), str(folder / name))
    return folder / name


def snapshot(repo: Path) -> dict[str, bytes | None]:
    """Every entry of the repository, .git included; None for a directory."""
    return {
        path.relative_to(repo).as_posix(): None if path.is_dir() else path.read_bytes()
        for path in repo.rglob("*")
    }


@pytest.mark.parametrize("every_variable", [False, True], ids=["git_dir", "every_variable"])
def test_tests_leave_the_pointed_repository_alone(tmp_path: Path, every_variable: bool) -> None:
    repo = disposable(tmp_path)
    pointed = variables(repo, every_variable)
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


@pytest.mark.parametrize("every_variable", [False, True], ids=["git_dir", "every_variable"])
def test_scan_reads_its_own_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, every_variable: bool
) -> None:
    repo = disposable(tmp_path)
    expected = git(ROOT, "rev-parse", "HEAD")
    assert git(repo, "rev-parse", "HEAD") != expected
    for key, value in variables(repo, every_variable).items():
        monkeypatch.setenv(key, value)
    assert scan.git("rev-parse", "HEAD", repo=ROOT).decode().strip() == expected


def altered_and_pointed_elsewhere(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, str]:
    """A clone with changes, while GIT_DIR and GIT_WORK_TREE name a clean one."""
    clean, altered = clone(folder, "clean"), clone(folder, "altered")
    (altered / "src/marker.txt").write_text("committed only here\n", encoding="utf-8")
    git(altered, "add", "src/marker.txt")
    git(altered, "commit", "-qm", "marker")
    head = git(altered, "rev-parse", "HEAD")
    for name in ("contracts/P0.md", "src/evo/domain.py"):
        with (altered / name).open("a", encoding="utf-8") as stream:
            stream.write("\n# altered\n")
    (altered / "untracked.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setenv("GIT_DIR", str(clean / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(clean))
    return altered, head


def test_gate_judges_its_own_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    altered, head = altered_and_pointed_elsewhere(tmp_path, monkeypatch)
    gate = load("verify_g01", altered)
    tree = gate.clean_tree(altered, root=altered)
    assert not tree["passed"], tree
    assert any(line.endswith("untracked.py") for line in tree["dirty"]), tree
    protected = gate.protected(altered)
    assert not protected["passed"], protected
    assert {"contracts/P0.md", "src/evo/domain.py"} <= set(protected["changed"]), protected
    assert gate.call(["git", "rev-parse", "HEAD"]).stdout.strip() == head


@pytest.mark.parametrize("script", ["verify_windows", "measure_mutation", "bench_g01"])
def test_script_reads_its_own_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: str
) -> None:
    altered, head = altered_and_pointed_elsewhere(tmp_path, monkeypatch)
    module = load(script, altered)
    if script == "bench_g01":  # it archives a commit of its repository
        module.extract("HEAD", tmp_path / "out")
        assert (tmp_path / "out/src/marker.txt").is_file()
    elif script == "verify_windows":
        assert module.output_of("git", "rev-parse", "HEAD") == head
    else:
        assert module.git("rev-parse", "HEAD").strip() == head


@pytest.mark.parametrize("mark", ["--assume-unchanged", "--skip-worktree"])
def test_clean_tree_sees_what_git_status_hides(tmp_path: Path, mark: str) -> None:
    gate = load("verify_g01")
    repo = clone(tmp_path, "marked")
    assert gate.clean_tree(repo, root=repo) == {"passed": True, "dirty": []}
    git(repo, "update-index", mark, "README.md")
    (repo / "README.md").write_text("altered\n", encoding="utf-8")
    result = gate.clean_tree(repo, root=repo)
    assert not result["passed"], result
    assert any(line.endswith("README.md") for line in result["dirty"]), result


@pytest.mark.parametrize("mark", ["--assume-unchanged", "--skip-worktree"])
def test_meter_refuses_what_git_status_hides(tmp_path: Path, mark: str) -> None:
    repo = clone(tmp_path, "marked")
    meter = load("measure_mutation", repo)
    assert meter.prepare(tmp_path / "clean")["commit"] == git(repo, "rev-parse", "HEAD")
    git(repo, "update-index", mark, "src/evo/domain.py")
    with (repo / "src/evo/domain.py").open("a", encoding="utf-8") as stream:
        stream.write("# altered\n")
    refusal = None
    try:
        meter.prepare(tmp_path / "marked-work")
    except SystemExit as stopped:
        refusal = str(stopped)
    assert refusal is not None and "unmark" in refusal, refusal
    assert not (tmp_path / "marked-work").exists()
