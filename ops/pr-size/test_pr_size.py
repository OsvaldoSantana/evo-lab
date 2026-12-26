import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

GUARD = Path(__file__).with_name("pr_size.py")
ALLOW = {"branch": "feature", "max_lines": 500, "approved_by": "tech lead", "reason": "schema"}


def git(repo, *args):
    ident = ["-c", "user.name=t", "-c", "user.email=t@noreply", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", *ident, *args], cwd=repo, check=True, capture_output=True)


def commit(repo, files):
    for name, body in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_bytes(b"x\n" * body if isinstance(body, int) else body)
    git(repo, "add", "-A")
    git(repo, "commit", "--allow-empty", "-m", "c")


def guard(repo, *args):
    done = subprocess.run([sys.executable, GUARD, *args], cwd=repo, capture_output=True, text=True)
    return done.returncode, json.loads(done.stdout)


@pytest.fixture(autouse=True)
def without_git_variables(monkeypatch):
    """GIT_DIR and the like would send this file's commits to another repository."""
    for key in [key for key in os.environ if key.startswith("GIT_")]:
        monkeypatch.delenv(key)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-b", "main")
    commit(tmp_path, {"exc.json": json.dumps(ALLOW).encode()})
    git(tmp_path, "checkout", "-b", "feature")
    return tmp_path


@pytest.mark.parametrize(
    "lines,status,code",
    [(200, "ALVO", 0), (201, "NORMAL", 0), (400, "NORMAL", 0), (401, "BLOQUEADO", 1)],
)
def test_thresholds(repo, lines, status, code):
    commit(repo, {"src/a.py": lines})
    got, out = guard(repo, "main")
    assert (got, out["situacao"], out["revisaveis"]) == (code, status, lines)


@pytest.mark.parametrize("lines,status", [(500, "EXCECAO"), (501, "BLOQUEADO")])
def test_exception_from_merge_base(repo, lines, status):
    commit(repo, {"src/a.py": lines})
    assert guard(repo / "src", "main", "--exception", "exc.json")[1]["situacao"] == status
    git(repo, "checkout", "-b", "other")
    assert guard(repo, "main", "--exception", "exc.json")[1]["situacao"] == "BLOQUEADO"


def test_exception_created_on_branch_is_refused(repo):
    commit(repo, {"src/a.py": 450, "new.json": json.dumps(ALLOW).encode()})
    code, out = guard(repo, "main", "HEAD", "--exception", "new.json")
    assert (code, out["situacao"]) == (1, "BLOQUEADO")


def test_classes(repo):
    counted = [
        "evidence/a.py.txt",
        "evidence/b.sh.txt",
        "evidence/noext",
        "c.toml",
        "fixtures/d.jsonl",
    ]
    aside = ["n.md", "contracts/c.json", "evidence/e.json", "uv.lock", "ops/eventos.jsonl"]
    commit(repo, dict.fromkeys(counted, 1) | dict.fromkeys(aside, 10))
    out = guard(repo, "main")[1]
    assert out["revisaveis"] == 5
    assert out["por_classe"] == {"evidencia": 3, "outros": 2}
    assert out["a_parte"] == {"contratos": 10, "documentos": 10, "gerados": 30}


@pytest.mark.parametrize("args", [("main",), ("absent",), ("main", "absent")])
def test_indeterminate(repo, args):
    commit(repo, {"blob.bin": b"\0\1"})
    code, out = guard(repo, *args)
    assert (code, out["situacao"], out["revisaveis"]) == (2, "INDETERMINADO", None)
    assert out["indeterminados"]


def test_shallow_clone_is_indeterminate(repo, tmp_path_factory):
    clone = tmp_path_factory.mktemp("shallow")
    git(repo, "clone", "--depth", "1", repo.as_uri(), str(clone))
    assert guard(clone, "HEAD")[0] == 2


def lines_of(repo, *args):
    out = guard(repo, *args)[1]
    return out["situacao"], out["revisaveis"]


@pytest.mark.parametrize("local", ["relative", "replace", "git_dir"])
def test_local_state_does_not_change_count(repo, monkeypatch, local):
    commit(repo, {"big.py": 401, "src/a.py": 1})
    if local == "relative":
        git(repo, "config", "diff.relative", "true")
    elif local == "replace":
        git(repo, "replace", "HEAD", "main")
    else:
        monkeypatch.setenv("GIT_DIR", str(repo / "absent"))
    assert lines_of(repo / "src", "main") == ("BLOQUEADO", 402)


@pytest.mark.parametrize("where", [".git/info/attributes", ".gitattributes", "xdg/git/attributes"])
def test_attributes_do_not_hide_binary(repo, monkeypatch, where):
    commit(repo, {"blob.bin": b"\0\1"})
    target = repo / where
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("*.bin diff\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(repo / "xdg"))
    assert guard(repo, "main")[0] == 2


def test_tag_named_like_branch_is_ambiguous(repo):
    commit(repo, {"a.py": 401})
    git(repo, "tag", "feature", "main")
    assert guard(repo, "main", "feature")[0] == 2


def test_submodule_is_indeterminate(repo):
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},sub")
    git(repo, "commit", "-m", "c")
    assert guard(repo, "main")[0] == 2


@pytest.mark.parametrize("kind", ["sha256", "partial"])
def test_unsupported_repository(repo, tmp_path_factory, kind):
    other = tmp_path_factory.mktemp(kind)
    if kind == "sha256":
        git(other, "init", "--object-format=sha256", "-b", "main")
        commit(other, {"a.py": 1})
    else:
        git(repo, "config", "uploadpack.allowFilter", "true")
        git(repo, "clone", "--filter=blob:none", repo.as_uri(), str(other))
    assert guard(other, "HEAD")[0] == 2


def test_symlink_counts_one_line(repo):
    (repo / "link").symlink_to("exc.json")
    commit(repo, {})
    assert lines_of(repo, "main") == ("ALVO", 1)


def rebase_rule(repo, text):
    git(repo, "checkout", "main")
    commit(repo, {"exc.json": text.encode()})
    git(repo, "checkout", "-B", "feature")
    commit(repo, {"src/a.py": 450})


@pytest.mark.parametrize(
    "extra", [', "max_lines": 900}', ', "branch": "feature"}', ', "extra": 1}', None]
)
def test_ambiguous_exception_is_indeterminate(repo, extra):
    text = json.dumps(ALLOW)
    rebase_rule(repo, text[:-1] + extra if extra else text.replace("500", "0"))
    assert guard(repo, "main", "--exception", "exc.json")[0] == 2


@pytest.mark.parametrize(
    "ref,head", [("refs/tags/x", "x"), ("refs/remotes/up/feature", "up/feature")]
)
def test_only_branches_use_exception(repo, ref, head):
    rebase_rule(repo, json.dumps(ALLOW | {"branch": ref}))
    git(repo, "update-ref", ref, "HEAD")
    assert lines_of(repo, "main", head, "--exception", "exc.json") == ("BLOQUEADO", 450)


@pytest.mark.parametrize("every_variable", [False, True], ids=["git_dir", "every_variable"])
def test_this_file_leaves_the_pointed_repository_alone(tmp_path, every_variable):
    other = tmp_path / "disposable"
    other.mkdir()
    git(other, "init", "-b", "main")
    commit(other, {})
    pointed = {"GIT_DIR": str(other / ".git")}
    if every_variable:
        pointed |= {
            "GIT_WORK_TREE": str(other),
            "GIT_INDEX_FILE": str(other / ".git/index"),
            "GIT_OBJECT_DIRECTORY": str(other / ".git/objects"),
            "GIT_COMMON_DIR": str(other / ".git"),
        }

    def snapshot():
        return {str(p): None if p.is_dir() else p.read_bytes() for p in other.rglob("*")}

    before = snapshot()
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", __file__]
    command += [f"--basetemp={tmp_path / 'inner'}", "-k", "not leaves_the_pointed_repository"]
    done = subprocess.run(command, env=os.environ | pointed, capture_output=True, text=True)
    after = snapshot()
    changed = sorted(n for n in before.keys() | after.keys() if before.get(n, 0) != after.get(n, 0))
    assert not changed, changed
    assert done.returncode == 0, done.stdout[-3000:]
