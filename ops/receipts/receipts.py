"""Braços do A/B: quando um recibo vale e o que cada braço executa."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import time

from fingerprint import git

GATES = ("release", "g01", "scan")
PREFLIGHT = ("preflight_lint", "preflight_format", "preflight_typing", "scan")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def reusable(rows: list, par: int, gate: str, inputs: str | None) -> bool:
    """Só um PASS executado pelo próprio B na mesma repetição; a varredura nunca."""
    wanted = ("m1", par, "B", gate, inputs, "PASS", False)
    keys = ("fase", "par", "braco", "gate", "inputs", "result", "reaproveitado")
    hit = any(tuple(row.get(key) for key in keys) == wanted for row in rows)
    return gate in ("release", "g01") and inputs is not None and hit


def clean(repo: Path) -> bool:
    """A regra de clean_tree do verify_g01: só evidence/ pode ter arquivo novo."""
    changed = git(repo, "status", "--porcelain", "--untracked-files=no")
    others = git(repo, "ls-files", "--others", "--exclude-from=.gitignore")
    if changed is None or others is None:
        return False
    return not changed and all(p.startswith("evidence/") for p in others.splitlines())


def run_unit(arm: str, done: list, context: dict, run, impression, is_clean) -> list:
    """Uma passada de um braço num estado. Só B olha os recibos, e só em M1."""
    rows = []

    def add(gate, data, inputs, reused=False):
        extra = {"braco": arm, "gate": gate, "inputs": inputs, "reaproveitado": reused}
        rows.append({**context, **extra, **data})

    for gate in GATES if arm == "A" else PREFLIGHT:
        add(gate, run(gate), impression(gate))
        if arm == "B" and rows[-1]["result"] != "PASS":
            return rows
    for gate in ("release", "g01") if arm == "B" else ():
        start, clock = now(), time.monotonic()
        inputs = impression(gate)
        hit = context["fase"] == "m1" and reusable(done, context["par"], gate, inputs)
        hit = hit and is_clean()
        spent = {"exit_code": 0, "result": "PASS", "inicio": start, "fim": now()}
        add("recibo", {**spent, "segundos": round(time.monotonic() - clock, 3)}, inputs)
        if hit:
            add(gate, {**spent, "segundos": 0.0}, inputs, reused=True)
        else:
            add(gate, run(gate), inputs)
    return rows
