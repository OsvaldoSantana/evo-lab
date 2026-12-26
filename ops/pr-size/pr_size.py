"""Guard local de tamanho revisável de PR (REC-001). Ver README.md."""

import argparse
import json
from pathlib import PurePosixPath
import subprocess
import sys

CODE = {".py", ".sh", ".ps1", ".js", ".ts"}
DATA = {".json", ".jsonl", ".log", ".txt", ".csv"}
TOPS = {"src": "src", "tests": "testes", "scripts": "scripts", "ops": "scripts"}


class Indeterminate(Exception):
    pass


def git(*args, ok=(0,)):
    try:
        done = subprocess.run(["git", *args], capture_output=True)
    except OSError as error:
        raise Indeterminate(f"git: {error}") from error
    if done.returncode not in ok:
        raise Indeterminate(f"git {args[0]}: exit {done.returncode}")
    return done.stdout.decode("utf-8", "surrogateescape").strip("\n")


def classify(name):
    """(à parte?, classe). Sufixo de código conta antes de qualquer lista."""
    path = PurePosixPath(name)
    top, last = name.split("/")[0], path.suffix
    if not CODE & {suffix.lower() for suffix in path.suffixes}:
        if top == "contracts" and last in {".md", ".json"}:
            return True, "contratos"
        if last == ".md" or (top == "docs" and last == ".csv"):
            return True, "documentos"
        if path.name in {"uv.lock", "eventos.jsonl"} or (top == "evidence" and last in DATA):
            return True, "gerados"
    if top == "evidence":
        return False, "evidencia"
    if path.name.startswith("test_") and last == ".py":
        return False, "testes"
    return False, TOPS.get(top, "outros")


def allowed(path, base, head_ref):
    """Teto da exceção lida no merge-base para a branch de HEAD, ou 0."""
    name = git("rev-parse", "--symbolic-full-name", head_ref)
    branch = name.removeprefix("refs/heads/").removeprefix("refs/remotes/origin/")
    if not git("ls-tree", "--full-tree", base, "--", path):
        return 0
    try:
        rule = json.loads(git("show", f"{base}:{path}"))
        texts = [rule["branch"], rule["approved_by"], rule["reason"]]
        limit = rule["max_lines"]
        if type(limit) is not int or not all(isinstance(t, str) and t.strip() for t in texts):
            raise ValueError("campo inválido")
    except (ValueError, KeyError, TypeError) as error:
        raise Indeterminate(f"exceção malformada: {error!r}") from error
    return limit if rule["branch"] == branch else 0


def measure(args, out):
    if git("rev-parse", "--is-shallow-repository") != "false":
        raise Indeterminate("clone raso")
    verify = ["rev-parse", "--verify", "--end-of-options"]
    base, head = (git(*verify, f"{ref}^{{commit}}") for ref in (args.base, args.head))
    out["head"] = head[:7]
    bases = git("merge-base", "--all", base, head, ok=(0, 1)).split()
    if len(bases) != 1:
        raise Indeterminate(f"merge-base ausente ou ambíguo: {len(bases)}")
    out["merge_base"] = bases[0][:7]
    flags = ["--numstat", "-z", "--no-renames", "--no-ext-diff", "--diff-algorithm=myers"]
    total = 0
    for entry in filter(None, git("diff", *flags, bases[0], head, "--").split("\0")):
        added, deleted, name = entry.split("\t", 2)
        if added == "-" or deleted == "-":
            out["indeterminados"].append(f"binário: {name}")
            continue
        aside, label = classify(name)
        lines = int(added) + int(deleted)
        group = out["a_parte" if aside else "por_classe"]
        group[label] = group.get(label, 0) + lines
        total += 0 if aside else lines
    if out["indeterminados"]:
        return
    out["revisaveis"] = total
    out["situacao"] = "ALVO" if total <= 200 else "NORMAL" if total <= 400 else "BLOQUEADO"
    if args.exception and total > 400 and total <= allowed(args.exception, bases[0], args.head):
        out["situacao"] = "EXCECAO"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("head", nargs="?", default="HEAD")
    parser.add_argument("--exception", metavar="CAMINHO")
    out = dict.fromkeys(["merge_base", "head", "revisaveis"])
    out |= {"situacao": "INDETERMINADO", "por_classe": {}, "a_parte": {}, "indeterminados": []}
    try:
        measure(parser.parse_args(), out)
    except Indeterminate as error:
        out |= {"situacao": "INDETERMINADO", "revisaveis": None}
        out["indeterminados"].append(str(error))
    print(json.dumps(out, sort_keys=True))
    return {"INDETERMINADO": 2, "BLOQUEADO": 1}.get(out["situacao"], 0)


if __name__ == "__main__":
    sys.exit(main())
