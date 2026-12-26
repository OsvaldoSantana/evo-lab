"""Braços do A/B: quando um recibo vale e o que cada braço executa."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import re
import time

from fingerprint import git, literal

GATES = ("release", "g01", "scan")
PREFLIGHT = ("preflight_lint", "preflight_format", "preflight_typing", "scan")
REUSABLE = ("release", "g01")
OUTCOME = ("exit_code", "result", "segundos", "inicio", "fim")  # o que o gate pode informar


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_hex(value: object, size: int) -> bool:
    return type(value) is str and re.fullmatch(f"[0-9a-f]{{{size}}}", value) is not None


@dataclass(frozen=True)
class Receipt:
    """Uma execução concluída. Vive só na memória do processo que a fez."""

    phase: str
    arm: str
    par: int
    gate: str
    digest: str
    sha: str
    exit_code: int
    result: str

    def valid(self) -> bool:
        if (self.phase, self.arm, self.result) != ("m1", "B", "PASS"):
            return False
        if type(self.exit_code) is not int or self.exit_code != 0:
            return False
        if type(self.par) is not int or self.par < 1 or self.gate not in REUSABLE:
            return False
        return is_hex(self.digest, 64) and is_hex(self.sha, 40)


def reusable(receipts: list, par: int, sequence: tuple, sha: str, gate: str, digest) -> bool:
    """Só um recibo válido da mesma repetição e de um estado anterior da sequência."""
    if type(par) is not int or sha not in sequence:
        return False
    earlier = sequence[: sequence.index(sha)]
    wanted = (par, gate, digest)
    return any(
        type(r) is Receipt
        and r.valid()
        and (r.par, r.gate, r.digest) == wanted
        and r.sha in earlier
        for r in receipts
    )


def safe_to_reuse(repo: Path, sha: str) -> bool:
    """HEAD no estado, clone completo, BASE ancestral, árvore limpa e índice sem marcas."""
    base = literal(repo, "HEAD", "BASE")
    if not is_hex(sha, 40) or not is_hex(base, 40):
        return False
    head = git(repo, "rev-parse", "HEAD")
    shallow = git(repo, "rev-parse", "--is-shallow-repository")
    ancestor = git(repo, "merge-base", "--is-ancestor", base, "HEAD")
    changed = git(repo, "status", "--porcelain", "-z", "--untracked-files=no")
    others = git(repo, "ls-files", "-z", "--others", "--exclude-from=.gitignore")
    index = git(repo, "ls-files", "-v", "-z")
    if head != f"{sha}\n" or shallow != "false\n" or ancestor is None or changed != "":
        return False
    if others is None or index is None:
        return False
    if not all(entry.startswith("H ") for entry in index.split("\0") if entry):
        return False  # minúscula é assume-unchanged; S é skip-worktree
    return all(path.startswith("evidence/") for path in others.split("\0") if path)


def run_unit(
    arm: str, context: dict, sha: str, sequence: tuple, receipts: list, run, impression, is_safe
) -> list:
    """Uma passada de um braço num estado. Só B em M1 cria e consulta recibos."""
    rows = []

    def add(gate, data, digest, reused=False):
        outcome = {key: data[key] for key in OUTCOME if key in data}
        inputs = digest[:7] if is_hex(digest, 64) else None
        identity = {"braco": arm, "gate": gate, "inputs": inputs, "reaproveitado": reused}
        rows.append({**outcome, **context, **identity})

    for gate in GATES if arm == "A" else PREFLIGHT:
        add(gate, run(gate), impression(gate))
        if arm == "B" and rows[-1].get("result") != "PASS":
            return rows
    for gate in REUSABLE if arm == "B" else ():
        start, clock = now(), time.monotonic()
        digest = impression(gate)
        phase, par = context["fase"], context["par"]
        safe = phase == "m1" and is_safe()  # também antes de executar: o recibo é do commit
        hit = safe and reusable(receipts, par, sequence, sha, gate, digest)
        spent = {"exit_code": 0, "result": "PASS", "inicio": start, "fim": now()}
        add("recibo", {**spent, "segundos": round(time.monotonic() - clock, 3)}, digest)
        if hit:
            add(gate, {**spent, "segundos": 0.0}, digest, reused=True)
            continue
        data = run(gate)
        add(gate, data, digest)
        done = Receipt(
            phase, arm, par, gate, digest, sha, data.get("exit_code"), data.get("result")
        )
        if safe and done.valid():
            receipts.append(done)
    return rows
