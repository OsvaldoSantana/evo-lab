"""Guard local de tamanho revisável de PR (REC-001). Ver README.md."""

import argparse
from functools import partial
import json
import os
from pathlib import PurePosixPath
import re
import subprocess
import sys
import tempfile

CODE = {".py", ".sh", ".ps1", ".js", ".ts"}
DATA = {".json", ".jsonl", ".log", ".txt", ".csv"}
KEYS = {"branch", "max_lines", "approved_by", "reason"}
NO_CONFIG = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
TOPS = {"src": "src", "tests": "testes", "scripts": "scripts", "ops": "scripts"}


class Indeterminate(Exception):
    pass


def environment(**extra):
    """Ambiente sem as variáveis GIT_* herdadas, sem replace, grafts ou locale."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    fixed = {"GIT_NO_REPLACE_OBJECTS": "1", "GIT_LITERAL_PATHSPECS": "1", "LC_ALL": "C"}
    return env | fixed | {"GIT_GRAFT_FILE": os.devnull} | extra


def git(*args, env=None, cwd=None, ok=(0,)):
    command = ["git", "-c", "core.warnAmbiguousRefs=true", "-c", "core.commitGraph=false", *args]
    try:
        done = subprocess.run(command, capture_output=True, cwd=cwd, env=env or environment())
    except OSError as error:
        raise Indeterminate(f"git: {error}") from error
    if done.returncode not in ok:
        raise Indeterminate(f"git {args[0]}: exit {done.returncode}")
    if b"is ambiguous" in done.stderr:
        raise Indeterminate("referência ambígua")
    return done.stdout.decode("utf-8", "surrogateescape").strip("\n")


def isolated(home):
    """git num repositório vazio que só enxerga os objetos do original."""
    objects = git("rev-parse", "--path-format=absolute", "--git-path", "objects")
    env = environment(HOME=home, XDG_CONFIG_HOME=home, **NO_CONFIG)
    git("init", "-q", "--bare", "--template=", home, env=env)
    env |= {"GIT_DIR": home, "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects}
    return partial(git, env=env, cwd=home)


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


def unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("chave repetida")
    return dict(pairs)


def allowed(run, path, base, head_ref):
    """Teto da exceção lida no merge-base para a branch de HEAD, ou 0."""
    name = git("rev-parse", "--symbolic-full-name", head_ref)
    branch = re.match(r"refs/(?:heads|remotes/origin)/(.+)", name)
    if not run("ls-tree", base, "--", path):
        return 0
    try:
        rule = json.loads(run("cat-file", "blob", f"{base}:{path}"), object_pairs_hook=unique)
        if not isinstance(rule, dict) or set(rule) != KEYS:
            raise ValueError("chaves diferentes das quatro previstas")
        limit = rule["max_lines"]
        texts = [rule[key] for key in KEYS - {"max_lines"}]
        if type(limit) is not int or limit <= 0:
            raise ValueError("max_lines deve ser inteiro positivo")
        if not all(isinstance(text, str) and text.strip() for text in texts):
            raise ValueError("texto vazio")
    except (ValueError, RecursionError) as error:
        raise Indeterminate(f"exceção malformada: {error}") from error
    return limit if branch and rule["branch"] == branch[1] else 0


def check_supported():
    if git("rev-parse", "--is-shallow-repository") != "false":
        raise Indeterminate("clone raso")
    if git("rev-parse", "--show-object-format") != "sha1":
        raise Indeterminate("repositório SHA-256")
    pattern = r"^(extensions\.partialclone|remote\..*\.promisor)$"
    if git("config", "--get-regexp", pattern, ok=(0, 1)):
        raise Indeterminate("clone parcial")


def compare(run, args, base, head, out):
    bases = run("merge-base", "--all", base, head, ok=(0, 1)).split()
    if len(bases) != 1:
        raise Indeterminate(f"merge-base ausente ou ambíguo: {len(bases)}")
    out["merge_base"] = bases[0][:7]
    diff = partial(run, "diff-tree", "-r", "-z", "--no-renames", "--ignore-submodules=none")
    raw = diff("--raw", bases[0], head).split("\0")
    for modes, name in zip(raw[::2], raw[1::2]):
        if "160000" in modes.lstrip(":").split()[:2]:
            out["indeterminados"].append(f"submódulo: {name}")
    total = 0
    numstat = diff("--numstat", "--diff-algorithm=myers", bases[0], head)
    for entry in filter(None, numstat.split("\0")):
        added, deleted, name = entry.split("\t", 2)
        if added == "-" or deleted == "-":
            out["indeterminados"].append(f"binário: {name}")
            continue
        aside, label = classify(name)
        lines = int(added) + int(deleted)
        group = out["a_parte" if aside else "por_classe"]
        group[label] = group.get(label, 0) + lines
        total += 0 if aside else lines
    limit = allowed(run, args.exception, bases[0], args.head) if args.exception else 0
    if out["indeterminados"]:
        return
    out["revisaveis"] = total
    out["situacao"] = "ALVO" if total <= 200 else "NORMAL" if total <= 400 else "BLOQUEADO"
    if 400 < total <= limit:
        out["situacao"] = "EXCECAO"


def measure(args, out):
    check_supported()
    verify = ["rev-parse", "--verify", "--end-of-options"]
    base, head = (git(*verify, f"{ref}^{{commit}}") for ref in (args.base, args.head))
    out["head"] = head[:7]
    with tempfile.TemporaryDirectory() as home:
        compare(isolated(home), args, base, head, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("head", nargs="?", default="HEAD")
    parser.add_argument("--exception", metavar="CAMINHO")
    out = dict.fromkeys(["merge_base", "head", "revisaveis"])
    out |= {"situacao": "INDETERMINADO", "por_classe": {}, "a_parte": {}, "indeterminados": []}
    try:
        measure(parser.parse_args(), out)
    except (Indeterminate, OSError) as error:
        out |= {"situacao": "INDETERMINADO", "revisaveis": None}
        out["indeterminados"].append(str(error))
    print(json.dumps(out, sort_keys=True))
    return {"INDETERMINADO": 2, "BLOQUEADO": 1}.get(out["situacao"], 0)


if __name__ == "__main__":
    sys.exit(main())
