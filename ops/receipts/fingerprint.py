"""Impressão de um gate: SHA-256 das entradas. None quando algo é desconhecido."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import subprocess

PATHS = ["src", "tests", "scripts", "fixtures", "contracts", "pyproject.toml", "uv.lock"]
PATHS += [".gitignore"]
# Lido por tests/test_secret_rules.py (via scan_g01.REPRO_OUTPUT) fora das pastas acima.
REPRO = "evidence/gates/D00-D01/findings/repro.txt"  # única ausência esperada
PROBE = (
    "import json,platform,sqlite3,sys;print(json.dumps({'python':sys.version,"
    "'sqlite':sqlite3.sqlite_version,'system':' '.join([platform.system(),"
    "platform.release(),platform.machine()])}))"
)


def git(repo: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    except (OSError, ValueError):
        return None
    return result.stdout if result.returncode == 0 else None


def known(env: object) -> bool:
    keys = {"python", "sqlite", "system"}
    if not isinstance(env, dict) or set(env) != keys:
        return False
    return all(isinstance(value, str) and value for value in env.values())


def environment(repo: Path) -> dict | None:
    """O ambiente do interpretador que roda os gates, não o deste processo."""
    command = ["uv", "run", "--locked", "python", "-c", PROBE]
    try:
        result = subprocess.run(command, cwd=repo, capture_output=True, text=True)
        env = json.loads(result.stdout) if result.returncode == 0 else None
    except (OSError, ValueError, RecursionError):
        return None
    return env if known(env) else None


def literal(repo: Path, commit: str, name: str) -> object:
    """Valor de uma constante atribuída uma única vez, por literal, no verify_g01.py."""
    try:
        module = ast.parse(git(repo, "show", f"{commit}:scripts/verify_g01.py") or "")
        stores = [n for n in ast.walk(module) if isinstance(n, ast.Name) and n.id == name]
        if sum(isinstance(n.ctx, ast.Store) for n in stores) != 1:
            return None
        for node in module.body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == name:
                return ast.literal_eval(node.value)
    except (SyntaxError, ValueError, TypeError, RecursionError):
        return None
    return None


def fingerprint(
    repo: Path, gate: str, command: list[str], env: dict | None, commit: str = "HEAD"
) -> str | None:
    extra = literal(repo, commit, "PROTECTED") if gate == "g01" else []
    if not known(env) or not isinstance(extra, list):
        return None
    if not all(isinstance(path, str) and path for path in extra):
        return None
    listing = []
    for path in [*PATHS, *extra, REPRO]:  # ls-tree omite o que falta: um caminho por vez
        found = git(repo, "ls-tree", "-r", "--full-tree", commit, "--", path)
        if found is None or (not found and path != REPRO):
            return None
        listing.append(found or "ausente")
    payload = json.dumps([gate, command, env, listing], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()
