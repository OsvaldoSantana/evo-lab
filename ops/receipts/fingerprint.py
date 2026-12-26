"""Impressão de um gate: 7 hex do SHA-256 das entradas. None quando algo é desconhecido."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import subprocess

PATHS = ["src", "tests", "scripts", "fixtures", "contracts", "pyproject.toml", "uv.lock"]
PATHS += [".gitignore"]
# Lido por tests/test_secret_rules.py (via scan_g01.REPRO_OUTPUT) fora das pastas acima.
PATHS += ["evidence/gates/D00-D01/findings/repro.txt"]
PROBE = (
    "import json,platform,sqlite3,sys;print(json.dumps({'python':sys.version,"
    "'sqlite':sqlite3.sqlite_version,'system':' '.join([platform.system(),"
    "platform.release(),platform.machine()])}))"
)


def git(repo: Path, *args: str) -> str | None:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def environment(repo: Path) -> dict | None:
    """O ambiente do interpretador que roda os gates, não o deste processo."""
    command = ["uv", "run", "--locked", "python", "-c", PROBE]
    result = subprocess.run(command, cwd=repo, capture_output=True, text=True)
    return json.loads(result.stdout) if result.returncode == 0 else None


def protected(repo: Path, commit: str) -> list[str] | None:
    source = git(repo, "show", f"{commit}:scripts/verify_g01.py")
    for node in ast.parse(source or "").body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "PROTECTED":
            return ast.literal_eval(node.value)
    return None


def fingerprint(
    repo: Path, gate: str, command: list[str], env: dict | None, commit: str = "HEAD"
) -> str | None:
    if not env or not all(env.get(key) for key in ("python", "sqlite", "system")):
        return None
    extra = protected(repo, commit) if gate == "g01" else []
    if extra is None:
        return None
    listing = git(repo, "ls-tree", "-r", "--full-tree", commit, "--", *PATHS, *extra)
    if not listing:
        return None
    payload = json.dumps([gate, command, env, listing], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:7]
