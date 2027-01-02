"""Dependency and secret scans (PIT-001 section 06). Records, never uploads files.

Dependencies: `uv audit --locked` asks an external vulnerability database about
the locked package names and versions; no project file is sent. Secrets:
detect-secrets 1.5.0 with --no-verify (nothing leaves the machine) on the
tracked tree of HEAD and on every blob of the history. A secret value is never
printed or stored: a hit is located by comparing digests and explained by one of
the rules below, or left unexplained, which exits 1.

A rule names the exact field and the place where it is expected and, wherever the
value can be recomputed from the repository or the kernel, checks the value: a
name alone never makes a value public. A blob of the history must satisfy a rule
at every path it ever had. Evidence of a new kind stays unexplained until a rule
is written for it.

A hash in contracts/examples/ is public only if the kernel reproduces it, under
the same field, from that same document. The invalid examples may also hold the
two constants they plant on purpose: 64 zeros and a reproduced hash in capitals.
Usage: uv run --locked python scripts/scan_g01.py --output DIR
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib

from check_mutations import MUTATIONS
from measure_mutation import diff_key
from verify_g01 import SEED_42_HASH

ROOT = Path(__file__).resolve().parents[1]
DETECT_SECRETS = "detect-secrets==1.5.0"
HEX64 = re.compile(r"[0-9a-f]{64}")
TOKEN = re.compile(r"[A-Za-z0-9+/=_\-.:]{6,}")
# SQLite's documented rollback-journal header, asserted by test_control.py.
SQLITE_JOURNAL_MAGIC = "d9d505f920a163d7"
# Digests of the v1 export that test_export.py recorded at 04c781d.
V1_AT_BASE = {
    "complete": "cede952c9a59d03fab6500b55e3f252a01ac9af38c10cef1820bd916d65bed58",
    "limit": "439f1d4840e23f2a7fe8d19060a3615c1545ada0484f763a72e7ed93f9937b78",
    "cancelled": "04f258500f1449320aa933d7067c5215a9627be53a5e19f4f367d3be16f8dfe2",
}
# Two values of old evidence that the published history cannot reproduce.
UNPUBLISHED_COMMIT = "d27d70aad3eeedbcc48fa2b65d3fb98c6894c48d"
UNPUBLISHED_TEST_DIGEST = "46da67b8578f71ec49d42d072c25b8f38cda69ad91a3f2da2d71114b8a721cad"
EXCEPTIONS = {
    UNPUBLISHED_COMMIT: (
        "evidence/gates/clean-d27d70a/verification.json",
        "R01-pre commit that was never part of the remote history",
    ),
    UNPUBLISHED_TEST_DIGEST: (
        "evidence/gates/mutation_results.json",
        "digest of a tests/test_reference.py version that was never committed",
    ),
}
THIS_SCRIPT = "scripts/scan_g01.py"
EVIDENCE = r"evidence/(?:[^/]+/)*"
MUTATION_REPORT = EVIDENCE + r"mutation_results(?:_candidate)?\.json"
# The kinds of example that carry hashes, and the fields that carry them.
EXAMPLE = (
    r"contracts/examples/(?:valid|invalid_schema|invalid_engine)/"
    r"(?:event|run|control-export)/[^/]+\.json"
)
INVALID_EXAMPLE = r"contracts/examples/invalid_(?:schema|engine)/.+"
EXAMPLE_FIELDS = ("previous_hash", "state_hash", "final_hash", "manifest_hash")
# The one hash that a recorded reproduction prints, and the run of repro.sh that
# yields it: these plans with the fixture scenario, seed 42, one round.
REPRO_OUTPUT = "evidence/gates/D00-D01/findings/repro.txt"
REPRO_PLANS = {"A01": [{"type": "DANCE", "v": 1}]}
# field: (where evidence writes it, which recomputed set holds its real values)
DIGEST_FIELDS = {
    "mutant_source_sha256": (MUTATION_REPORT, "mutants"),
    "state_hash": (EVIDENCE + r"p0_run\.json", "kernel"),
    "previous_hash": (EVIDENCE + r"p0_run\.json", "kernel"),
    "final_hash": (EVIDENCE + r"cli-and-rollback\.log", "kernel"),
    "continuous_hash": (EVIDENCE + r"(?:g01|replay-checks)\.json", "kernel"),
    "lock_sha256": (EVIDENCE + r"verification\.json", "locks"),
    "classification_sha256": (EVIDENCE + r"mutation-score\.json", "classifications"),
}


def git(*args: str, data: bytes | None = None, repo: Path = ROOT) -> bytes:
    """Git on `repo`: an inherited GIT_DIR or the like would name another repository."""
    import os

    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, input=data, capture_output=True, check=True
    ).stdout


def audit(out: Path) -> dict:
    command = ["uv", "audit", "--locked", "--preview-features", "audit-command"]
    command += ["--output-format", "json"]
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=300)
    (out / "uv-audit.json").write_text(result.stdout, encoding="utf-8")
    (out / "uv-audit.log").write_text(result.stderr, encoding="utf-8")
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    version = subprocess.run(["uv", "--version"], text=True, capture_output=True).stdout.strip()
    try:
        report = json.loads(result.stdout)
    except ValueError:
        report = None
    return {
        "command": command,
        "exit_code": result.returncode,
        "uv": version,
        "locked_packages": sorted(
            f"{p['name']}=={p.get('version', '?')}" for p in lock.get("package", [])
        ),
        "report": report,
        "passed": result.returncode == 0 and report is not None,
    }


def history(repo: Path = ROOT) -> dict[str, tuple[list[str], bytes]]:
    """Every blob reachable from any ref: all the paths it ever had, and its bytes."""
    listed: dict[str, set[str]] = {}
    for line in git("rev-list", "--objects", "--all", repo=repo).decode().splitlines():
        sha, _, path = line.partition(" ")
        listed.setdefault(sha, set()).add(path)
    # rev-list names each object once; the trees of all commits give every path.
    for commit in git("rev-list", "--all", repo=repo).decode().split():
        for entry in git("ls-tree", "-r", "-z", "--full-tree", commit, repo=repo).split(b"\0"):
            if entry:
                meta, path = entry.split(b"\t", 1)
                listed.setdefault(meta.split()[2].decode(), set()).add(path.decode())
    wanted = "".join(sha + "\n" for sha in listed).encode()
    stream = io.BytesIO(git("cat-file", "--batch", data=wanted, repo=repo))
    blobs = {}
    for sha in listed:
        _, kind, size = stream.readline().split()
        content = stream.read(int(size) + 1)[:-1]
        if kind == b"blob":
            blobs[sha] = (sorted(listed[sha] - {""}) or [""], content)
    return blobs


def write_history(folder: Path, blobs: dict) -> dict[str, list[str]]:
    """One file per blob, keeping a base name; returns the paths of each file."""
    names = {}
    for sha, (paths, content) in blobs.items():
        name = f"{sha[:16]}__{Path(paths[0]).name}"
        (folder / name).write_bytes(content)
        names[name] = paths
    return names


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def walk(value: object):
    """Every dictionary inside a parsed JSON document."""
    pending = [value]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            yield node
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)


class Known:
    """Public values that the repository and the kernel let us recompute."""

    def __init__(self, blobs: dict, commits: set[str]) -> None:
        self.commits = commits
        self.digests: dict[str, set[str]] = {}
        self.classifications: set[str] = set()
        self.diff_keys: set[str] = set()
        self.mutants: set[str] = set()
        documents = []
        for paths, content in blobs.values():
            for path in paths:
                self.digests.setdefault(path, set()).add(sha256(content))
            if "src/evo/domain.py" in paths:
                self._mutants_of(content.decode("utf-8", "replace").replace("\r\n", "\n"))
            evidence = [p for p in paths if p.startswith("evidence/") and p.endswith(".json")]
            if not evidence:
                continue
            names = {Path(p).name for p in evidence}
            if "classification.json" in names:
                self.classifications.add(sha256(content))
            try:
                document = json.loads(content)
            except (ValueError, RecursionError):
                continue
            documents.append(document)
            if names & {"mutation-results.json", "undetected-mutants.json"}:
                self.diff_keys.update(
                    diff_key(node["diff"])
                    for node in walk(document)
                    if isinstance(node.get("diff"), str)
                )
        self.locks = self.digests.get("uv.lock", set())
        self.kernel = self._kernel_hashes(documents)
        self.starts, self.repro = self._example_inputs()
        self._examples: dict[str, dict[str, set[str]]] = {}

    @staticmethod
    def _example_inputs() -> tuple[list[dict], str]:
        """Initial states a lone example event may start from, and the repro hash."""
        from evo.domain import initial_state
        from evo.scheduler import run_scripted

        fixture, *examples = (
            json.loads(path.read_text(encoding="utf-8"))
            for path in (
                ROOT / "fixtures/p0.json",
                *sorted(ROOT.glob("contracts/examples/valid/scenario/*.json")),
            )
        )
        starts = [initial_state(scenario) for scenario in (fixture, *examples)]
        return starts, run_scripted(fixture, REPRO_PLANS, 42, 1)["final_hash"]

    def example(self, content: str) -> dict[str, set[str]]:
        """What reproduced() finds in this document, computed once."""
        if content not in self._examples:
            self._examples[content] = reproduced(content, self.starts)
        return self._examples[content]

    def _mutants_of(self, source: str) -> None:
        """What check_mutations.py hashes: this kernel, whole or with one substitution."""
        self.mutants.add(sha256(source.encode()))
        for old, new in MUTATIONS.values():
            if source.count(old) == 1:
                self.mutants.add(sha256(source.replace(old, new).encode()))

    @staticmethod
    def _kernel_hashes(documents: list) -> set[str]:
        """State hashes the kernel produces for the fixture and the recorded runs."""
        sys.path.insert(0, str(ROOT / "src"))
        from evo.scheduler import replay, run_scripted

        scenario, plans = (
            json.loads((ROOT / name).read_text(encoding="utf-8"))
            for name in ("fixtures/p0.json", "fixtures/p0_plans.json")
        )
        runs, settings = [], set()
        for document in documents:
            for node in walk(document):
                seed, rounds = node.get("seed"), node.get("max_rounds")
                if type(seed) is int and type(rounds) is int:
                    settings.add((seed, rounds))
                    if "events" in node:
                        try:
                            replay(node)  # accepts only what the kernel reproduces
                        except (ValueError, KeyError, TypeError):
                            continue
                        runs.append(node)
        for seed, rounds in settings:
            try:
                runs.append(run_scripted(scenario, plans, seed, rounds))
            except ValueError:
                continue
        found = set()
        for run in runs:
            found.add(run["final_hash"])
            for event in run["events"]:
                found.update(event[k] for k in ("state_hash", "previous_hash") if k in event)
        return found


def reproduced(content: str, starts: list[dict]) -> dict[str, set[str]]:
    """Per field, the hashes the kernel reproduces from one example document.

    A run is stepped from its own scenario, action by action. Its final_state,
    once validated, is hashed too: a run with an event removed records the hash
    of a state that its remaining events no longer reach. A bound export also
    yields its manifest hash. A lone event carries no scenario, so its action is
    applied to each of `starts` that matches its previous_hash (to all of them
    when the example omits that field). What cannot be computed is left out, so
    the recorded value stays unexplained.
    """
    from evo.domain import initial_state, step, validate_state
    from evo.manifest import manifest_hash
    from evo.scheduler import state_hash

    found: dict[str, set[str]] = {field: set() for field in EXAMPLE_FIELDS}
    try:
        document = json.loads(content)
        if "manifest" in document:
            run = document["run"]
            digest = manifest_hash(document["run_id"], run["scenario"], document["manifest"])
            found["manifest_hash"].add(digest)
            document = run
        if "events" in document:
            state = initial_state(document["scenario"])
            for event in document["events"]:
                found["previous_hash"].add(state_hash(state))
                state = step(state, event["actor_id"], event["action"])[0]
                found["state_hash"].add(state_hash(state))
            found["final_hash"].add(state_hash(state))
            validate_state(document["final_state"])
            found["final_hash"].add(state_hash(document["final_state"]))
        elif "actor_id" in document:
            for start in starts:
                before = state_hash(start)
                if document.get("previous_hash", before) == before:
                    after = step(start, document["actor_id"], document["action"])[0]
                    found["previous_hash"].add(before)
                    found["state_hash"].add(state_hash(after))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    return found


def detect(folder: Path) -> dict:
    command = ["uvx", DETECT_SECRETS, "scan", "--all-files", "--no-verify"]
    result = subprocess.run(
        command, cwd=folder, text=True, capture_output=True, timeout=900, check=True
    )
    return json.loads(result.stdout)["results"]


def hypothesis_statistics(token: str) -> bool:
    try:
        return "Stopped because" in base64.b64decode(token, validate=True).decode("utf-8")
    except (ValueError, UnicodeError):
        return False


def source_digests(content: str) -> dict:
    """The source_files_sha256 map that a mutation report carries."""
    try:
        found = json.loads(content)["source_files_sha256"]
    except (ValueError, KeyError, TypeError):
        return {}
    return found if isinstance(found, dict) else {}


def explain(path: str, content: str, line: str, token: str, known: Known) -> str | None:
    """The rule that makes this exact token public data at this path, or None."""
    before = line.split(token)[0]
    quoted = re.search(r'"([^"]*)": "$', before)
    field = quoted.group(1) if quoted else None  # the complete name of the key

    def at(pattern: str) -> bool:
        return re.fullmatch(pattern, path) is not None

    if token == DETECT_SECRETS and path == THIS_SCRIPT:
        return "the scanner's own pinned package requirement"
    if token == SQLITE_JOURNAL_MAGIC:
        return "SQLite rollback journal magic number (public file format constant)"
    if token in EXCEPTIONS:
        place, reason = EXCEPTIONS[token]
        return f"exact-value exception: {reason}" if path in (place, THIS_SCRIPT) else None
    if (
        token == SEED_42_HASH
        and path in ("scripts/verify_g01.py", "tests/test_control.py")
        and before == 'SEED_42_HASH = "'
    ):
        return "SEED_42_HASH, the final hash of the seed 42 fixture run"
    if field in V1_AT_BASE and token == V1_AT_BASE[field]:
        if path in ("tests/test_export.py", THIS_SCRIPT):
            return "V1_AT_BASE: digest of the v1 export recorded at 04c781d"
        return None
    if at(EVIDENCE + r"[^/]+\.xml") and re.search(
        r'<property name="[^"]*::runTest" value="$', before
    ):
        if hypothesis_statistics(token):
            return "Hypothesis statistics that pytest wrote to the JUnit report (base64 text)"
        return None
    if field == "diff_key" and at(EVIDENCE + r"[^/]+\.json") and token in known.diff_keys:
        return "diff_key recomputed from the diff of a recorded mutant"
    if field in ("commit", "base", "candidate") and at(EVIDENCE + r"[^/]+\.json"):
        return (
            "a commit of this repository, as evidence metadata" if token in known.commits else None
        )
    if before == 'BASE = "' and at(r"scripts/(?:bench|verify)_g01\.py"):
        return (
            "the base commit that the gate scripts compare with" if token in known.commits else None
        )
    if (
        at(MUTATION_REPORT)
        and source_digests(content).get(field) == token
        and token in known.digests.get(field, ())
    ):
        return "digest of a committed version of the file named in source_files_sha256"
    if field in EXAMPLE_FIELDS and at(EXAMPLE):
        hashes = known.example(content)[field]
        if token in hashes:
            return f"{field}, reproduced by the kernel from this example"
        if at(INVALID_EXAMPLE):
            if token == "0" * 64:
                return f"{field}: 64 zeros, planted on purpose in an invalid example"
            if token == token.upper() and token.lower() in hashes:
                return f"{field}: a reproduced hash in capitals, planted in an invalid example"
        return None
    if field == "final_hash" and path == REPRO_OUTPUT and token == known.repro:
        return "final_hash of the run that findings/repro.sh makes, recomputed"
    if field in DIGEST_FIELDS:
        place, values = DIGEST_FIELDS[field]
        if at(place) and token in getattr(known, values):
            return f"{field}, recomputed from the repository or the kernel"
        return None
    if path == "uv.lock" and re.search(r'hash = "(?:sha256:)?$', before):
        if HEX64.fullmatch(token.removeprefix("sha256:")):
            return 'uv.lock package digest (hash = "sha256:...")'
    return None


def classify(results: dict, folder: Path, paths_of: dict, known: Known) -> list[dict]:
    findings = []
    for filename, hits in sorted(results.items()):
        content = (folder / filename).read_bytes().decode("utf-8", "replace")
        lines = content.splitlines()
        for hit in hits:
            line = lines[hit["line_number"] - 1]
            candidates = set()
            for match in TOKEN.finditer(line):
                text = match.group()
                candidates |= {text, text.strip(".:=-"), *re.split(r"[:=]", text)}
                candidates |= set(HEX64.findall(text))
            token = next(
                (
                    value
                    for value in sorted(candidates, key=len)
                    if hashlib.sha1(value.encode()).hexdigest() == hit["hashed_secret"]
                ),
                None,
            )
            rules = (
                []
                if token is None
                else [explain(path, content, line, token, known) for path in paths_of[filename]]
            )
            findings.append(
                {
                    "file": filename,
                    "line": hit["line_number"],
                    "type": hit["type"],
                    "rule": rules[0] if rules and all(rules) else "UNEXPLAINED",
                }
            )
    return findings


def secrets() -> dict:
    with tempfile.TemporaryDirectory(prefix="evo-scan-") as temp:
        tree, past = Path(temp) / "tree", Path(temp) / "history"
        tree.mkdir()
        past.mkdir()
        with tarfile.open(fileobj=io.BytesIO(git("archive", "HEAD"))) as archive:
            archive.extractall(tree, filter="data")
        blobs = history()
        names = write_history(past, blobs)
        known = Known(blobs, set(git("rev-list", "--all").decode().split()))
        scans = {}
        for label, folder in (("tree", tree), ("history", past)):
            results = detect(folder)
            paths_of = names if label == "history" else {name: [name] for name in results}
            findings = classify(results, folder, paths_of, known)
            if label == "history":
                for finding in findings:
                    finding["paths"] = names[finding["file"]]
            rules: dict[str, int] = {}
            for finding in findings:
                rules[finding["rule"]] = rules.get(finding["rule"], 0) + 1
            scans[label] = {
                "files": sum(1 for p in folder.rglob("*") if p.is_file()),
                "findings": len(findings),
                "by_rule": rules,
                "unexplained": [f for f in findings if f["rule"] == "UNEXPLAINED"],
                "all": findings,
            }
    return {
        "tool": DETECT_SECRETS,
        "command": ["uvx", DETECT_SECRETS, "scan", "--all-files", "--no-verify"],
        "refs": git("for-each-ref", "--format=%(refname) %(objectname)").decode().splitlines(),
        "scans": scans,
        "passed": not any(scan["unexplained"] for scan in scans.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    out = parser.parse_args().output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "commit": git("rev-parse", "HEAD").decode().strip(),
        "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": sys.version,
    }
    for name, check in (("dependencies", lambda: audit(out)), ("secrets", secrets)):
        try:
            report[name] = check()
        except Exception as exc:  # a scan that did not run is not a pass
            report[name] = {"passed": False, "error": type(exc).__name__}
        print(f"{name}: {'PASS' if report[name]['passed'] else 'FAIL'}", flush=True)
    report["passed"] = report["dependencies"]["passed"] and report["secrets"]["passed"]
    (out / "scans.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for label, scan in report["secrets"].get("scans", {}).items():
        print(label, scan["files"], "files", scan["findings"], "findings")
        for finding in scan["unexplained"]:
            print("  UNEXPLAINED", finding["type"], finding["file"], finding["line"])
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
