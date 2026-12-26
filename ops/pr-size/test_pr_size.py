import json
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
