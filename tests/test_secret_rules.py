"""A name alone never makes a value public to the secret scan (SEC-01).

A small repository is built for the test, so nothing depends on this one's
history. Every planted value is assembled at run time: written literally, it
would be a finding of the real scan.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from evo.scheduler import run_scripted

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import scan_g01 as scan  # noqa: E402

DIFF = "--- a\n+++ b\n@@ -1 +1 @@\n-    return 1\n+    return 2\n"
LOCK = 'name = "evo-lab"\n'
SHARED = "evidence/dup/p0_run.json"
FIELDS = sorted(scan.DIGEST_FIELDS)


def planted(length: int = 64, seed: str = "planted") -> str:
    return hashlib.sha256(seed.encode()).hexdigest()[:length]


def pair(field: str, value: str) -> str:
    return f'  "{field}": "{value}",'


EXAMPLES = "contracts/examples/"
# One example per kind, and the fields whose first occurrence is checked in it.
HASHED = (
    ("valid/run/complete.json", ("previous_hash", "state_hash", "final_hash")),
    ("valid/control-export/complete.json", ("manifest_hash", "previous_hash", "state_hash")),
    ("valid/event/accepted.json", ("previous_hash", "state_hash")),
    ("invalid_engine/run/event-removed.json", ("previous_hash", "state_hash", "final_hash")),
)


def document(name: str) -> str:
    return (ROOT / EXAMPLES / name).read_text(encoding="utf-8")


def first(content: str, field: str) -> tuple[str, str]:
    """The first line that writes the field, and the value on it."""
    line = next(row for row in content.splitlines() if f'"{field}": "' in row)
    return line, line.split(f'"{field}": "')[1].split('"')[0]


def replaced(content: str, field: str, value: str) -> tuple[str, str]:
    """The document with another value in that first line; returns it and the line."""
    line, old = first(content, field)
    changed = line.replace(old, value)
    return content.replace(line, changed, 1), changed


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # GIT_DIR and the like would send this commit to another repository.
        cls.enterClassContext(mock.patch.dict(os.environ))
        for key in [key for key in os.environ if key.startswith("GIT_")]:
            del os.environ[key]
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name) / "scanned"
        cls.folder.mkdir()
        repo = Path(temp.name) / "repo with spaces"
        # A stand-in kernel: the mutation measurement instruments the real file.
        old, new = next(iter(scan.MUTATIONS.values()))
        kernel = f"{old}\n".encode()
        scenario = json.loads((ROOT / "fixtures/p0.json").read_text(encoding="utf-8"))
        plans = json.loads((ROOT / "fixtures/p0_plans.json").read_text(encoding="utf-8"))
        run = run_scripted(scenario, plans, 42, 12)
        classification = '{"mutants": []}\n'
        cls.kernel_digest = hashlib.sha256(kernel).hexdigest()
        report = {"source_files_sha256": {"src/evo/domain.py": cls.kernel_digest}}
        state = run["events"][0]["state_hash"]
        files = {
            "uv.lock": LOCK.encode(),
            "src/evo/domain.py": kernel,
            "evidence/p0_run.json": json.dumps(run).encode(),
            "evidence/mutation/undetected-mutants.json": json.dumps([{"diff": DIFF}]).encode(),
            "evidence/mutation/classification.json": classification.encode(),
            "evidence/mutation_results.json": json.dumps(report).encode(),
            SHARED: (pair("state_hash", state) + "\n").encode(),
            "config/settings.txt": (pair("state_hash", state) + "\n").encode(),
        }
        for name, content in files.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_bytes(content)
        identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]
        for command in (
            ["init", "-q"],
            ["config", "core.autocrlf", "false"],
            ["add", "-A"],
            [*identity, "-c", "commit.gpgsign=false", "commit", "-qm", "base"],
        ):
            subprocess.run(["git", *command], cwd=repo, check=True, capture_output=True)
        cls.head = scan.git("rev-parse", "HEAD", repo=repo).decode().strip()
        cls.blobs = scan.history(repo)
        cls.known = scan.Known(cls.blobs, {cls.head})
        cls.state = state
        cls.final = run["final_hash"]
        mutated = kernel.decode()
        cls.values = {
            "mutant_source_sha256": hashlib.sha256(mutated.replace(old, new).encode()).hexdigest(),
            "state_hash": state,
            "previous_hash": run["events"][1]["previous_hash"],
            "final_hash": cls.final,
            "continuous_hash": cls.final,
            "lock_sha256": hashlib.sha256(LOCK.encode()).hexdigest(),
            "classification_sha256": hashlib.sha256(classification.encode()).hexdigest(),
        }
        cls.places = {
            "mutant_source_sha256": "evidence/x/mutation_results.json",
            "state_hash": "evidence/p0_run.json",
            "previous_hash": "evidence/p0_run.json",
            "final_hash": "evidence/x/cli-and-rollback.log",
            "continuous_hash": "evidence/x/replay-checks.json",
            "lock_sha256": "evidence/x/release/verification.json",
            "classification_sha256": "evidence/x/mutation/mutation-score.json",
        }

    def rule(self, paths: list[str] | str, line: str, token: str, content: str = "") -> str:
        """Through classify, so that locating the value in the line is exercised."""
        (self.folder / "file").write_text(content or line, encoding="utf-8")
        number = (content or line).splitlines().index(line) + 1
        hit = {"line_number": number, "hashed_secret": hashlib.sha1(token.encode()).hexdigest()}
        results = {"file": [{**hit, "type": "test"}]}
        paths_of = {"file": [paths] if isinstance(paths, str) else paths}
        return scan.classify(results, self.folder, paths_of, self.known)[0]["rule"]

    def assertExplained(self, path: str, line: str, token: str, content: str = "") -> None:
        self.assertNotEqual(self.rule(path, line, token, content), "UNEXPLAINED", (path, line))

    def assertUnexplained(self, path: str, line: str, token: str, content: str = "") -> None:
        self.assertEqual(self.rule(path, line, token, content), "UNEXPLAINED", (path, line))

    def test_each_digest_field_needs_name_place_and_value(self) -> None:
        for field in FIELDS:
            value, place = self.values[field], self.places[field]
            with self.subTest(field=field):
                self.assertExplained(place, pair(field, value), value)
                self.assertUnexplained(place, pair(field, planted()), planted())
                self.assertUnexplained("src/settings.json", pair(field, value), value)
                self.assertUnexplained("evidence/x/other.json", pair(field, value), value)
                self.assertUnexplained(place, pair("my_" + field, value), value)
                self.assertUnexplained(place, pair(field + "_key", value), value)

    def test_names_that_only_sound_like_digests_explain_nothing(self) -> None:
        for field in ("private_key_hash", "oauth_token_digest", "session_hash", "my_state_hash"):
            for path, line in (
                ("evidence/p0_run.json", pair(field, planted())),
                ("src/settings.py", f'{field} = "{planted()}"'),
                ("evidence/x/verification.json", pair(field, self.final)),
            ):
                token = planted() if planted() in line else self.final
                with self.subTest(field=field, path=path):
                    self.assertUnexplained(path, line, token)

    def test_credentials_stay_unexplained(self) -> None:
        aws = "AKIA" + "Q" * 16
        github = "ghp_" + "a1" * 18
        header = "BEGIN " + "RSA PRIVATE KEY"
        for token, line in (
            (aws, pair("commit", aws)),
            (github, pair("state_hash", github)),
            (header, f"-----{header}-----"),
        ):
            for path in ("evidence/p0_run.json", "scripts/scan_g01.py"):
                with self.subTest(path=path, line=line[:12]):
                    self.assertUnexplained(path, line, token)

    def test_commit_fields_need_an_existing_commit(self) -> None:
        for field in ("commit", "base", "candidate"):
            with self.subTest(field=field):
                place = "evidence/x/g01.json"
                self.assertExplained(place, pair(field, self.head), self.head)
                self.assertUnexplained(place, pair(field, planted(40)), planted(40))
                self.assertUnexplained("src/g01.json", pair(field, self.head), self.head)
        line = f'BASE = "{self.head}"'
        self.assertExplained("scripts/verify_g01.py", line, self.head)
        self.assertUnexplained("scripts/other.py", line, self.head)
        line = f'BASE = "{planted(40)}"'
        self.assertUnexplained("scripts/verify_g01.py", line, planted(40))

    def test_diff_key_needs_the_diff_it_names(self) -> None:
        key, place = scan.diff_key(DIFF), "evidence/x/mutation/classification.json"
        self.assertExplained(place, pair("diff_key", key), key)
        self.assertUnexplained(place, pair("diff_key", planted(16)), planted(16))
        self.assertUnexplained("src/settings.json", pair("diff_key", key), key)

    def test_source_map_needs_the_file_it_names(self) -> None:
        name, value = "src/evo/domain.py", self.kernel_digest
        place = "evidence/x/mutation_results.json"
        for path, mapped, token, expected in (
            (place, name, value, True),
            (place, "uv.lock", value, False),
            (place, name, planted(), False),
            ("src/report.json", name, value, False),
        ):
            content = json.dumps({"source_files_sha256": {mapped: token}}, indent=1)
            line = next(row for row in content.splitlines() if token in row)
            with self.subTest(path=path, mapped=mapped, expected=expected):
                check = self.assertExplained if expected else self.assertUnexplained
                check(path, line, token, content)

    def test_exact_value_rules(self) -> None:
        journal = f'assert header == "{scan.SQLITE_JOURNAL_MAGIC}"'
        self.assertExplained("tests/test_control.py", journal, scan.SQLITE_JOURNAL_MAGIC)
        pin = f'DETECT_SECRETS = "{scan.DETECT_SECRETS}"'
        self.assertExplained("scripts/scan_g01.py", pin, scan.DETECT_SECRETS)
        self.assertUnexplained("src/settings.py", pin, scan.DETECT_SECRETS)
        seed = f'SEED_42_HASH = "{scan.SEED_42_HASH}"'
        self.assertExplained("scripts/verify_g01.py", seed, scan.SEED_42_HASH)
        self.assertExplained("tests/test_control.py", seed, scan.SEED_42_HASH)
        self.assertUnexplained("src/settings.py", seed, scan.SEED_42_HASH)
        other = f'SEED_42_HASH = "{planted()}"'
        self.assertUnexplained("scripts/verify_g01.py", other, planted())
        for ending, value in scan.V1_AT_BASE.items():
            self.assertExplained("tests/test_export.py", pair(ending, value), value)
            self.assertUnexplained("src/settings.json", pair(ending, value), value)
            self.assertUnexplained("tests/test_export.py", pair(ending, planted()), planted())
        for value, (place, _) in scan.EXCEPTIONS.items():
            self.assertExplained(place, pair("commit", value), value)
            self.assertUnexplained("evidence/x/g01.json", pair("commit", value), value)

    def test_hypothesis_statistics(self) -> None:
        text = base64.b64encode(b"100 passing examples. Stopped because settings").decode()
        line = f'<property name="t.py::Machine::runTest" value="{text}"/>'
        self.assertExplained("evidence/x/tests.xml", line, text)
        self.assertUnexplained("reports/tests.xml", line, text)
        opaque = base64.b64encode(planted().encode()).decode()
        line = f'<property name="t.py::Machine::runTest" value="{opaque}"/>'
        self.assertUnexplained("evidence/x/tests.xml", line, opaque)

    def test_lock_digest_only_in_the_lock(self) -> None:
        line = f'wheel = {{ hash = "sha256:{planted()}" }}'
        self.assertExplained("uv.lock", line, planted())
        self.assertUnexplained("src/settings.toml", line, planted())

    def test_every_hash_of_every_example_is_reproduced(self) -> None:
        checked = 0
        for file in sorted((ROOT / EXAMPLES).rglob("*.json")):
            content = file.read_text(encoding="utf-8")
            path = file.relative_to(ROOT).as_posix()
            for line in content.splitlines():
                for field in scan.EXAMPLE_FIELDS:
                    if f'"{field}": "' in line:
                        value = line.split(f'"{field}": "')[1].split('"')[0]
                        with self.subTest(path=path, field=field):
                            self.assertExplained(path, line, value, content)
                        checked += 1
        self.assertGreater(checked, 100)

    def test_a_planted_hash_in_an_example_stays_unexplained(self) -> None:
        for name, fields in HASHED:
            for field in fields:
                path, content = EXAMPLES + name, document(name)
                line, real = first(content, field)
                changed, planted_line = replaced(content, field, planted())
                with self.subTest(name=name, field=field):
                    self.assertExplained(path, line, real, content)
                    self.assertUnexplained(path, planted_line, planted(), changed)

    def test_a_hash_of_another_example_stays_unexplained(self) -> None:
        # p0-seed42 and complete start from different scenarios, so no hash is shared.
        other = document("valid/run/p0-seed42.json")
        for field in ("previous_hash", "state_hash", "final_hash"):
            foreign = first(other, field)[1]
            changed, line = replaced(document("valid/run/complete.json"), field, foreign)
            with self.subTest(field=field):
                self.assertUnexplained(EXAMPLES + "valid/run/complete.json", line, foreign, changed)

    def test_an_example_hash_needs_its_field_and_place(self) -> None:
        content = document("valid/run/complete.json")
        line, real = first(content, "state_hash")
        self.assertExplained(EXAMPLES + "valid/run/complete.json", line, real, content)
        for path in (
            EXAMPLES + "valid/action/complete.json",
            EXAMPLES + "complete.json",
            "src/settings.json",
            "docs/" + EXAMPLES + "valid/run/complete.json",
        ):
            with self.subTest(path=path):
                self.assertUnexplained(path, line, real, content)
        for field in ("my_state_hash", "final_hash", "manifest_hash"):
            changed = content.replace(line, line.replace("state_hash", field), 1)
            renamed = line.replace("state_hash", field)
            with self.subTest(field=field):
                path = EXAMPLES + "valid/run/complete.json"
                self.assertUnexplained(path, renamed, real, changed)

    def test_planted_constants_only_in_invalid_examples(self) -> None:
        run = document("valid/run/complete.json")
        event = document("valid/event/accepted.json")
        cases = (
            ("run", run, "final_hash", "0" * 64),
            ("event", event, "state_hash", first(event, "state_hash")[1].upper()),
        )
        for kind, content, field, value in cases:
            changed, line = replaced(content, field, value)
            with self.subTest(kind=kind, field=field):
                invalid = f"{EXAMPLES}invalid_schema/{kind}/x.json"
                self.assertExplained(invalid, line, value, changed)
                self.assertUnexplained(f"{EXAMPLES}valid/{kind}/x.json", line, value, changed)
                self.assertUnexplained("src/settings.json", line, value, changed)
        for value in (planted().upper(), "f" * 64):
            changed, line = replaced(event, "state_hash", value)
            with self.subTest(value=value[:4]):
                self.assertUnexplained(
                    EXAMPLES + "invalid_schema/event/x.json", line, value, changed
                )

    def test_a_planted_credential_in_an_example_stays_unexplained(self) -> None:
        aws = "AKIA" + "Q" * 16
        github = "ghp_" + "a1" * 18
        for name, fields in HASHED:
            for field, token in ((fields[0], aws), (fields[-1], github)):
                changed, line = replaced(document(name), field, token)
                for folder in ("valid", "invalid_schema", "invalid_engine"):
                    path = EXAMPLES + folder + "/" + name.split("/", 1)[1]
                    with self.subTest(path=path, field=field):
                        self.assertUnexplained(path, line, token, changed)
        header = "BEGIN " + "RSA PRIVATE KEY"
        line = f"-----{header}-----"
        self.assertUnexplained(EXAMPLES + "valid/run/x.json", line, header)

    def test_the_repro_output_hash_is_recomputed(self) -> None:
        path = scan.REPRO_OUTPUT
        content = (ROOT / path).read_text(encoding="utf-8")
        line, real = first(content, "final_hash")
        self.assertExplained(path, line, real, content)
        self.assertUnexplained(path, pair("final_hash", planted()), planted())
        self.assertUnexplained(path, pair("state_hash", real), real)
        self.assertUnexplained("evidence/x/repro.txt", line, real, content)

    def test_a_blob_must_satisfy_a_rule_at_every_path(self) -> None:
        paths = next(paths for paths, _ in self.blobs.values() if SHARED in paths)
        self.assertEqual(paths, ["config/settings.txt", SHARED])
        line = pair("state_hash", self.state)
        self.assertExplained(SHARED, line, self.state)
        self.assertEqual(self.rule(paths, line, self.state), "UNEXPLAINED")


if __name__ == "__main__":
    unittest.main()
