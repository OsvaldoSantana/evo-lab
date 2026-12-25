"""Dependency and secret scans (PIT-001 section 06). Records, never uploads files.

Dependencies: `uv audit --locked` asks an external vulnerability database about
the locked package names and versions; no project file is sent. Secrets:
detect-secrets 1.5.0 with --no-verify (nothing leaves the machine) on the
tracked tree of HEAD and on every blob of the history. A secret value is never
printed or stored: a hit is located by comparing digests and explained by one of
the rules below, or left unexplained, which exits 1.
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

ROOT = Path(__file__).resolve().parents[1]
DETECT_SECRETS = "detect-secrets==1.5.0"
HEX64 = re.compile(r"[0-9a-f]{64}")
# A JSON key or a Python name that says the value beside it is a digest.
DIGEST_NAME = re.compile(
    r"""["']?[\w./-]*(?:hash|sha256|digest)\w*["']?\s*[:=]\s*["']$""", re.IGNORECASE
)
TOKEN = re.compile(r"[A-Za-z0-9+/=_\-.:]{6,}")


def git(*args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(
        ["git", *args], cwd=ROOT, input=data, capture_output=True, check=True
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


def write_history(folder: Path) -> dict[str, list[str]]:
    """Every blob reachable from any ref, one file each, keeping its base name."""
    listed: dict[str, list[str]] = {}
    for line in git("rev-list", "--objects", "--all").decode().splitlines():
        sha, _, path = line.partition(" ")
        listed.setdefault(sha, []).append(path)
    wanted = "".join(sha + "\n" for sha in listed).encode()
    stream = io.BytesIO(git("cat-file", "--batch", data=wanted))
    blobs: dict[str, list[str]] = {}
    for sha in listed:
        _, kind, size = stream.readline().split()
        content = stream.read(int(size) + 1)[:-1]
        if kind == b"blob":
            name = f"{sha[:16]}__{Path(listed[sha][0]).name}"
            (folder / name).write_bytes(content)
            blobs[name] = sorted(set(listed[sha]))
    return blobs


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


def source_digests(content: str) -> set:
    """Values of the source_files_sha256 map that a mutation report carries."""
    try:
        return set(json.loads(content)["source_files_sha256"].values())
    except (ValueError, KeyError, TypeError, AttributeError):
        return set()


def explain(
    content: str, line: str, token: str, name: str, file_digests: set, objects: set
) -> str | None:
    """The explicit rule that makes this exact token public data, or None."""
    before = line.split(token)[0]
    # The keyword detector reads the name of the constant that holds the pin.
    if token == DETECT_SECRETS and name == "scan_g01.py":
        return "the scanner's own pinned package requirement"
    if re.fullmatch(r"[0-9a-f]{16}", token) and before.endswith('"diff_key": "'):
        return "diff_key of a surviving mutant: truncated SHA-256 of its changed lines"
    # SQLite's documented rollback-journal header, asserted by test_control.py.
    if token == "d9d505f920a163d7":
        return "SQLite rollback journal magic number (public file format constant)"
    if (
        name.endswith(".xml")
        and re.search(r'<property name="[^"]*::runTest" value="$', before)
        and hypothesis_statistics(token)
    ):
        return "Hypothesis statistics that pytest wrote to the JUnit report (base64 text)"
    if (
        name.endswith(".json")
        and re.fullmatch(r"[0-9a-f]{40}", token)
        and re.search(r'"(commit|base|candidate)": "$', before)
    ):
        return "Git commit id recorded as evidence metadata"
    if HEX64.fullmatch(token) and token in source_digests(content):
        return "SHA-256 listed in a report's source_files_sha256 map"
    if HEX64.fullmatch(token):
        if name == "uv.lock" and before.endswith("sha256:"):
            return 'uv.lock package digest (hash = "sha256:...")'
        if DIGEST_NAME.search(before):  # the name of this very value
            return "64 hex digits assigned to a name that says hash, sha256 or digest"
        if token in file_digests:
            return "SHA-256 of a file in this repository's history"
        if name == "test_export.py" and re.search(r'"(complete|limit|cancelled)": "$', before):
            return "V1_AT_BASE: digest of the v1 export recorded at 04c781d"
    if token.removeprefix("sha256:") != token and HEX64.fullmatch(token[7:]):
        return 'uv.lock package digest (hash = "sha256:...")' if name == "uv.lock" else None
    if re.fullmatch(r"[0-9a-f]{40}", token) and token in objects:
        return "Git object id of this repository"
    return None


def classify(results: dict, folder: Path, file_digests: set, objects: set) -> list[dict]:
    findings = []
    for filename, hits in sorted(results.items()):
        content = (folder / filename).read_bytes().decode("utf-8", "replace")
        lines = content.splitlines()
        name = Path(filename).name.split("__", 1)[-1]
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
            rule = (
                None
                if token is None
                else explain(content, line, token, name, file_digests, objects)
            )
            findings.append(
                {
                    "file": filename,
                    "line": hit["line_number"],
                    "type": hit["type"],
                    "rule": rule or "UNEXPLAINED",
                }
            )
    return findings


def secrets() -> dict:
    with tempfile.TemporaryDirectory(prefix="evo-scan-") as temp:
        tree, history = Path(temp) / "tree", Path(temp) / "history"
        tree.mkdir()
        history.mkdir()
        with tarfile.open(fileobj=io.BytesIO(git("archive", "HEAD"))) as archive:
            archive.extractall(tree, filter="data")
        blobs = write_history(history)
        file_digests = {hashlib.sha256((history / n).read_bytes()).hexdigest() for n in blobs}
        objects = {
            line.split()[0] for line in git("rev-list", "--objects", "--all").decode().splitlines()
        }
        scans = {}
        for label, folder in (("tree", tree), ("history", history)):
            findings = classify(detect(folder), folder, file_digests, objects)
            if label == "history":
                for finding in findings:
                    finding["paths"] = blobs[finding["file"]]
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
