"""Complementary G01 gate: operator control only. Does not replace verify.py.

Runs the control and export tests, compares paused and continuous runs through
the real CLI, proves the accepted v1 artefacts are untouched since the base commit and
checks that selected defects of the controller are detected by its tests.
A check that did not run is a failure. Usage: python scripts/verify_g01.py
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from random import Random
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BASE = "17a2fa43292562ecb925967e9691609735f27844"
SEED_42_HASH = "f154d45b1f2227060f91651b0d8596d6e54bb0e0d4a76ac7e2f6084a1f3dd25d"
PROTECTED = [
    "contracts/P0.md",
    "contracts/RUNNER.md",
    "src/evo/domain.py",
    "fixtures",
    "scripts/verify.py",
    "scripts/check_mutations.py",
    "pyproject.toml",
    "uv.lock",
    "evidence/gates/ACCEPTANCE_R01_PRE.md",
    "evidence/gates/clean-d27d70a",
    "tests/reference_oracle.py",
    "tests/test_cli.py",
    "tests/test_domain_author.py",
    "tests/test_ledger.py",
    "tests/test_reference.py",
    "tests/test_scheduler.py",
    "tests/test_stateful.py",
]
CONTROL, LEDGER = "src/evo/control.py", "src/evo/ledger.py"
MANIFEST, CLI = "src/evo/manifest.py", "src/evo/control_cli.py"
MAIN = "src/evo/__main__.py"
FINISH = 'controller.finish(args.run_id, claim["epoch"], count)'
CLAIM = 'if (run.status, run.epoch, run.position) != ("running", epoch, position):'
JSONTREE, SCHEDULER = "src/evo/jsontree.py", "src/evo/scheduler.py"
REPORT = "src/evo/report.py"
INCIDENTS = "src/evo/incidents.py"
TESTS = ["tests/test_control.py", "tests/test_export.py"]
TESTS += ["tests/test_incidents.py"]
TESTS += ["tests/test_checkpoint.py", "tests/test_checkpoint_processes.py"]
TESTS += ["tests/test_cli_refusals.py", "tests/test_report.py"]
TESTS += ["tests/test_nesting.py", "tests/test_demo_operator.py", "tests/test_utf16.py"]
# Last: without a limit, its self-containing values never stop, so others must fail first.
TESTS += ["tests/test_jsontree.py"]
MUTATIONS = {
    "K01_IGNORE_PAUSE": (CONTROL, 'if run.status != "running" or run.epoch', "if run.epoch"),
    "K02_IGNORE_EPOCH": (CONTROL, "or run.epoch != epoch or", "or"),
    "K03_EPOCH_NOT_BUMPED": (CONTROL, '"running", run.epoch + 1,', '"running", run.epoch,'),
    "K04_CONTROL_HASH": (CONTROL, "if control_hash != _seal(", "if False and _seal("),
    "K05_POSITION_WITNESS": (CONTROL, "if position != len(events):", "if False:"),
    "K06_PLAN_TYPES": (
        MANIFEST,
        '_canonical(event["action"]) != _canonical(proposal)',
        'event["action"] != proposal',
    ),
    "K07_STATUS_COHERENCE": (CONTROL, "if not coherent:", "if False:"),
    "K08_EXPORT_PREFIX": (CONTROL, "if run.status not in TERMINAL:", "if False:"),
    "K09_CANCEL_EXPORT": (CONTROL, 'run.position if run.status == "cancelled" else None', "None"),
    "K10_LIMIT_NOT_STORED": (CONTROL, 'status = "limit"', 'status = "running"'),
    "K11_PAUSE_REOPENS": (
        CONTROL,
        'run_id, ("running",), "paused"',
        'run_id, ("running", "cancelled"), "paused"',
    ),
    "K12_GUARD_TRIGGER": (CONTROL, "position IS NOT NEW.seq", "0"),
    "K13_COMMIT_TIMEOUT": (CONTROL, "int(self._lock_timeout * 1000)", "0"),
    "K14_LOCK_DEADLINE": (
        CONTROL,
        'raise TimeoutError("write lock unavailable; command not confirmed") from exc',
        "return",
    ),
    "K15_CREATES_ON_READ": (CONTROL, "if not create:", "if False:"),
    "K16_START_NOT_ATOMIC": (
        CONTROL,
        "self._insert_run(run_id, scenario_text, state)\n",
        "self._insert_run(run_id, scenario_text, state)\n"
        '                self._conn.execute("COMMIT")\n'
        '                self._conn.execute("BEGIN")\n',
    ),
    "K17_EVENT_NOT_ATOMIC": (
        CONTROL,
        "self._write_control(run, status, epoch, seq)\n",
        "self._write_control(run, status, epoch, seq)\n"
        '            self._conn.execute("COMMIT")\n'
        '            self._conn.execute("BEGIN")\n',
    ),
    "K18_SNAPSHOT_NOT_ATOMIC": (
        LEDGER,
        '        self._conn.execute(\n            "UPDATE runs SET',
        '        self._conn.execute("COMMIT")\n        self._conn.execute("BEGIN")\n'
        '        self._conn.execute(\n            "UPDATE runs SET',
    ),
    "K19_TURN_UNCHECKED": (MANIFEST, "if not same_turn or _canonical(", "if _canonical("),
    "K20_EXPECTED_HASH_IGNORED": (
        MANIFEST,
        "if expect_manifest is not None and expect_manifest != digest:",
        "if False:",
    ),
    "K21_EMPTY_EXPECTED_HASH": (
        MANIFEST,
        "if expect_manifest is not None and",
        "if expect_manifest and",
    ),
    "K22_FILE_HASH_UNCHECKED": (
        MANIFEST,
        'if document["manifest_hash"] != digest:',
        "if False:",
    ),
    "K23_FILE_PLAN_UNCHECKED": (
        MANIFEST,
        'planned_turns(events, manifest, final["actors"])',
        "pass",
    ),
    "K24_FILE_LIMIT_UNCHECKED": (
        MANIFEST,
        'if (manifest["seed"], manifest["max_rounds"]) != (run["seed"], run["max_rounds"]):',
        "if False:",
    ),
    "K25_STOP_AFTER_UNCHECKED": (MANIFEST, 'if run["stop_after"] != stopped:', "if False:"),
    "K26_RUN_NOT_REPLAYED": (MANIFEST, "final = replay(run)", 'final = run["final_state"]'),
    "K27_REPEATED_KEY": (MANIFEST, "if len(value) != len(pairs):", "if False:"),
    "K28_SCENARIO_UNBOUND": (MANIFEST, '"scenario": scenario, "manifest"', '"manifest"'),
    "K29_CLI_EXPECT_DROPPED": (
        CLI,
        "check_export(document, args.expect_manifest)",
        "check_export(document)",
    ),
    "K30_CLI_MANIFEST_DROPPED": (
        CLI,
        "controller.export_bound if args.with_manifest else",
        "controller.export if args.with_manifest else",
    ),
    # Round checkpoint (contract section 9) and the recording done by `demo`.
    "K31_CHECKPOINT_NOT_WRITTEN": (
        CONTROL,
        "                self._write_checkpoint(run, event, state)\n",
        "                pass\n",
    ),
    "K32_BOUNDARY_SHIFTED": (
        CONTROL,
        'seq % len(state["actors"]) == 0',
        'seq % len(state["actors"]) == 1',
    ),
    "K33_CHECKPOINT_NOT_ATOMIC": (
        CONTROL,
        "self._append_checked(run_id, run.ledger, event, state)\n",
        "self._append_checked(run_id, run.ledger, event, state)\n"
        '            self._conn.execute("COMMIT")\n'
        '            self._conn.execute("BEGIN")\n',
    ),
    "K34_ROW_COUNT_UNCHECKED": (
        CONTROL,
        "if [event_id for (event_id,) in found] != closed:",
        "if False:",
    ),
    "K35_STATE_HASH_UNCHECKED": (CONTROL, "or digest != recorded.encode()", "or False"),
    "K36_STATE_TEXT_UNCHECKED": (
        CONTROL,
        "or hashlib.sha256(state).hexdigest() != recorded",
        "or False",
    ),
    "K37_COLUMN_TYPE_UNCHECKED": (CONTROL, 'columns[0::2] != ["text", "text", "text"]', "False"),
    "K38_RNG_UNCHECKED": (CONTROL, "or rng_state != expected.encode()", "or False"),
    "K39_DEFINITION_UNCHECKED": (
        CONTROL,
        'if found != ("table", _CHECKPOINTS.encode()):',
        "if False:",
    ),
    "K40_MISSING_TABLE_TOLERATED": (
        CONTROL,
        "            if required:\n"
        '                raise ValueError("Checkpoint table is missing")\n',
        "",
    ),
    "K41_START_RECREATES_TABLE": (CONTROL, "if marked is not None:", "if False:"),
    "K42_HASH_WITHOUT_MARKER": (
        CONTROL,
        '"contract": contract,\n',
        '"contract": CONTRACT,\n',
    ),
    "K43_ROW_TOLERATED_IN_PREVIOUS_RECORD": (
        CONTROL,
        '        actors = run.ledger["state"]["actors"]\n',
        "        if not required:\n            return\n"
        '        actors = run.ledger["state"]["actors"]\n',
    ),
    "K44_MEMO_WITHOUT_SEED": (
        CONTROL,
        "key = (seed, tuple(sorted(actors)))",
        "key = tuple(sorted(actors))",
    ),
    "K45_MEMO_WITHOUT_ACTORS": (CONTROL, "key = (seed, tuple(sorted(actors)))", "key = seed"),
    "K46_DEMO_WITHOUT_CANCEL": (MAIN, FINISH, '(True, "cancelled")'),
    "K47_DEMO_EVENT_PLAIN_EQUALITY": (
        MAIN,
        "if _canonical(confirmed) != _canonical(event):",
        "if confirmed != event:",
    ),
    "K48_DEMO_STORED_PLAIN_EQUALITY": (
        MAIN,
        "if _canonical(stored) != _canonical(expected):",
        "if stored != expected:",
    ),
    "K49_LEDGER_CHECK_PLAIN_EQUALITY": (
        MAIN,
        "if _canonical(stored) != _canonical(saved):",
        "if stored != saved:",
    ),
    "K50_DEMO_CHECKPOINTS_UNREAD": (
        MAIN,
        'if controller.status(args.run_id)["status"] != run["stop_reason"]:',
        "if False:",
    ),
    # One nesting limit (section 10), the cause of a stopped demo and the file encoding.
    "K51_NO_DEPTH_LIMIT": (JSONTREE, "if depth > limit:", "if False:"),
    "K52_LIMIT_LOWERED_TO_990": (
        JSONTREE,
        "MAX_ACTION_DEPTH = 1000\n",
        "MAX_ACTION_DEPTH = 990\n",
    ),
    "K53_LOOSE_MARGIN_OF_PLANS": (JSONTREE, "MAX_ACTION_DEPTH + 2 ", "MAX_ACTION_DEPTH + 3 "),
    "K54_LOOSE_MARGIN_OF_DOCUMENT": (JSONTREE, "MAX_ACTION_DEPTH + 3 ", "MAX_ACTION_DEPTH + 4 "),
    "K55_LOOSE_MARGIN_OF_EVENT": (JSONTREE, "MAX_ACTION_DEPTH + 1 ", "MAX_ACTION_DEPTH + 2 "),
    "K56_TIGHT_MARGIN_OF_SEAL": (JSONTREE, "MAX_ACTION_DEPTH + 4 ", "MAX_ACTION_DEPTH + 3 "),
    "K57_SHALLOW_COPY": (
        JSONTREE,
        "                pending.append(child)\n",
        "                pass\n",
    ),
    "K58_DEEPCOPY_BACK_IN_PROPOSAL": (
        SCHEDULER,
        "return copy_json(actions[round_no - 1])",
        "return deepcopy(actions[round_no - 1])",
    ),
    "K59_DEPTH_REPORTED_AS_INVALID_DATA": (
        LEDGER,
        "    except TooDeep:  # a refusal of its own, not invalid data\n        raise\n",
        "",
    ),
    "K60_UTF16_READ_AS_UTF8": (CONTROL, ".decode(encoding)", '.decode("utf-8")'),
    "K61_INTERRUPTION_CAUSE_IGNORED": (MAIN, "if confirmed is None:", "if False:"),
    "K62_EVERY_CAUSE_THE_SAME": (
        MAIN,
        'cause = causes.get(status, "taken over by another runner")',
        'cause = "taken over by another runner"',
    ),
    "K63_EVENT_COUNT_OFF_BY_ONE": (
        MAIN,
        'enumerate(run["events"])',
        'enumerate(run["events"], 1)',
    ),
    "K64_RECURSIVE_TEXT_IN_DEMO": (
        MAIN,
        "file.write(indented(run)",
        "file.write(json.dumps(run, ensure_ascii=False, indent=2)",
    ),
    "K65_RECURSIVE_TEXT_IN_EXPORT": (
        CLI,
        "file.write(indented(document)",
        "file.write(json.dumps(document, ensure_ascii=False, indent=2)",
    ),
    # The programmed end of --stop-after is fenced like the rest of the run (QA015-01).
    "K66_OPERATOR_CANCEL_BACK": (MAIN, FINISH, '(True, controller.cancel(args.run_id)["status"])'),
    "K67_END_WITHOUT_STATUS": (
        CONTROL,
        CLAIM,
        "if (run.epoch, run.position) != (epoch, position):",
    ),
    "K68_END_WITHOUT_EPOCH": (
        CONTROL,
        CLAIM,
        'if (run.status, run.position) != ("running", position):',
    ),
    "K69_END_WITHOUT_POSITION": (
        CONTROL,
        CLAIM,
        'if (run.status, run.epoch) != ("running", epoch):',
    ),
    "K70_END_CHECKED_AND_WRITTEN_APART": (
        CONTROL,
        """return False, run.status
            self._write_control(run, "cancelled", epoch, position)""",
        """return False, run.status
        with self._transaction(write=True):
            self._write_control(run, "cancelled", epoch, position)""",
    ),
    "K71_DEMO_IGNORES_REFUSAL": (MAIN, "if not ended:", "if False:"),
    # Derived report evo-report/1 (contract section 11).
    "K72_TIMEOUT_NOT_EXACT": (
        REPORT,
        '_canonical(event["action"], MAX_ACTION_DEPTH) == _TIMEOUT',
        '"TIMEOUT" in _canonical(event["action"], MAX_ACTION_DEPTH)',
    ),
    "K73_TIMEOUT_AS_INVALID": (REPORT, "for event in events) - timeouts", "for event in events)"),
    "K74_SCORE_WITHOUT_100": (
        REPORT,
        'ratio(100 * delivered, len(final["tasks"]))',
        'ratio(delivered, len(final["tasks"]))',
    ),
    "K75_EFFICIENCY_WITHOUT_100": (
        REPORT,
        "ratio(100 * delivered, len(events))",
        "ratio(delivered, len(events))",
    ),
    "K76_ZERO_DENOMINATOR": (REPORT, 'if denominator else "N/A"', 'if True else "N/A"'),
    "K77_ORDER_UNCOUNTED": (REPORT, 'b["seq"] < a["seq"] for', "False for"),
    "K78_DUPLICATES_UNCOUNTED": (REPORT, "len(events) - len({", "0 * len({"),
    "K79_LINKS_UNCOUNTED": (REPORT, "broken_links + (", "0 * broken_links + ("),
    "K80_INVARIANTS_UNCOUNTED": (REPORT, "invariant_failures = 1", "invariant_failures = 0"),
    # check-report (contract section 11.1).
    "K81_REPORT_NOT_COMPARED": (REPORT, "!= _canonical(rebuilt, _DEPTH):", "and False:"),
    "K82_REPORT_PYTHON_EQUALITY": (
        REPORT,
        "_canonical(document, _DEPTH) != _canonical(rebuilt, _DEPTH)",
        "document != rebuilt",
    ),
    "K83_REPORT_EXPORT_UNVERIFIED": (
        REPORT,
        'check_export(document["export"], expect_manifest)',
        '{"verified": True, "external_hash_compared": expect_manifest is not None}',
    ),
    "K84_REPORT_HASH_IGNORED": (REPORT, '["export"], expect_manifest)', '["export"])'),
    "K85_REPORT_FORM_UNCHECKED": (REPORT, '_check_environment(document["verified_with"])', "pass"),
    "K86_REPORT_ANY_VERSION": (
        REPORT,
        'all(part.isdecimal() for part in value.split("."))',
        "True",
    ),
    "K87_REPORT_ANY_DEPENDENCY": (
        REPORT,
        'or not all(isinstance(name, str) and name for name in value["runtime_dependencies"])',
        "",
    ),
    "K88_REPORT_CLI_HASH_DROPPED": (
        "src/evo/control_cli.py",
        "check_report(document, args.expect_manifest)",
        "check_report(document)",
    ),
    "K89_REPORT_DEPTH": (REPORT, "SEALED_DEPTH + 1  #", "SEALED_DEPTH  #"),
    # Record of an I/O failure (contract section 12).
    "K90_FAILURE_NOT_WRITTEN": (
        INCIDENTS,
        'entry["recorded"] = file.write(line) == len(line)',
        "pass",
    ),
    "K91_SHORT_WRITE_IGNORED": (INCIDENTS, "file.write(line) == len(line)", "file.write(line) > 0"),
    "K92_FAILED_WRITE_AS_RECORDED": (INCIDENTS, 'entry["recorded"] = False', "pass"),
    "K93_CUT_LINE_JOINED": (INCIDENTS, 'cut = b"\\n" if', 'cut = b"" if'),
    "K94_RUN_ID_NOT_ASCII": (
        INCIDENTS,
        'json.dumps(entry).encode("ascii")',
        'json.dumps(entry, ensure_ascii=False).encode("utf-8", "surrogatepass")',
    ),
    "K95_REFUSED_BY_EXTENDED_CODE": (
        INCIDENTS,
        "return code & 0xFF not in _REFUSED",
        "return code not in _REFUSED",
    ),
    "K96_EXTENDED_CANTOPEN": (INCIDENTS, "if code & 0xFF != sqlite3", "if code != sqlite3"),
    "K97_ABSENT_DATABASE_RECORDED": (INCIDENTS, "else kind == _REGULAR", "else True"),
    "K98_FOLDER_AS_DATABASE_RECORDED": (INCIDENTS, "return kind != _FOLDER if", "return True if"),
    "K99_DEFECT_AS_TRACEBACK": (
        MAIN,
        "if database is None and not expected_error:",
        "if not expected_error:",
    ),
    "K100_ERROR_OF_THE_PATH_REFUSED": (INCIDENTS, "return not _is_loop(error)", "return False"),
    "K101_LOOP_AS_FAILURE": (INCIDENTS, "return not _is_loop(error)", "return True"),
    "K102_LOOP_OF_WINDOWS_AS_FAILURE": (
        INCIDENTS,
        'or getattr(exc, "winerror", None) == _WINDOWS_LOOP',
        "",
    ),
    "K103_CAUSE_OF_THE_ERROR_IGNORED": (INCIDENTS, "else exc.__cause__\n", "else None\n"),
    "K104_EXISTING_OUTPUT_AS_FAILURE": (INCIDENTS, "not isinstance(exc, FileExistsError)", "True"),
    "K105_RESERVED_NAME_IN_CAPITALS": (INCIDENTS, "name.lower()", "name"),
    "K106_RESERVED_NAME_OF_A_LINK": (
        INCIDENTS,
        "(os.fspath(path), os.path.realpath(path))",
        "(os.fspath(path),)",
    ),
    "K107_DEMO_CREATES_ANOTHER_DATABASE": (
        MAIN,
        "incidents.require_present(args.database)",
        "pass",
    ),
    "K108_OUTPUT_OF_DEMO_UNRECORDED": (MAIN, "with incidents.io_step(), args", "with args"),
    "K109_OUTPUT_OF_CONTROL_UNRECORDED": (CLI, "with io_step(), args", "with args"),
    "K110_CORRUPT_AS_REFUSAL": (
        INCIDENTS,
        "_REFUSED = {",
        "_REFUSED = {\n    sqlite3.SQLITE_CORRUPT,",
    ),
}


def without_git_variables() -> dict[str, str]:
    """GIT_DIR and the like would make Git answer for another repository."""
    return {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}


def call(command: list, cwd: Path = ROOT, timeout: int = 240) -> subprocess.CompletedProcess:
    env = without_git_variables() | {"PYTHONPATH": str(cwd / "src")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [str(part) for part in command],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
    )


def tests(out: Path) -> dict:
    result = call(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        + [f"--junitxml={out / 'control-tests.xml'}"]
        + [*TESTS, "tests/test_control_stateful.py", "tests/test_gate_scripts.py"]
    )
    (out / "control-tests.log").write_text(result.stdout + result.stderr, encoding="utf-8")
    skipped = " skipped" in result.stdout or " xfailed" in result.stdout
    summary = result.stdout.strip().splitlines()[-1]
    return {"passed": result.returncode == 0 and not skipped, "summary": summary}


def protected(_: Path) -> dict:
    result = call(["git", "diff", "--name-status", BASE, "--", *PROTECTED])
    changed = result.stdout.split()
    return {"passed": result.returncode == 0 and not changed, "base": BASE, "changed": changed}


def replays(out: Path) -> dict:
    """Same manifest, continuous versus paused after every other event, via CLI."""
    records = []
    with tempfile.TemporaryDirectory() as temp:
        for seed, rounds in ((42, 12), (7, 12), (-3, 3)):
            base = Path(temp) / f"s{seed}"
            demo = [sys.executable, "-m", "evo", "demo", "--seed", seed, "--rounds", rounds]
            call([*demo, "--output", f"{base}-demo.json"])
            continuous = json.loads(Path(f"{base}-demo.json").read_text())
            control = [sys.executable, "-m", "evo", "control"]
            database, export = f"{base}.db", f"{base}-control.json"
            pauses, action = 0, ["start", database, "r", "--seed", seed, "--rounds", rounds]
            while True:
                runner = subprocess.Popen(
                    [str(part) for part in [*control, *action, "--step"]],
                    cwd=ROOT,
                    env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
                    text=True,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                )
                assert runner.stdin and runner.stdout
                final = None
                for turn in range(3):  # two opportunities, then pause at the third gate
                    line = json.loads(runner.stdout.readline())
                    if "awaiting" not in line:
                        final = line
                        break
                    if turn == 2:
                        paused = call([*control, "pause", database, "r"])
                        assert paused.returncode == 0, paused.stderr
                        pauses += 1
                    runner.stdin.write("\n")
                    runner.stdin.flush()
                    if turn < 2:
                        runner.stdout.readline()
                rest, _ = runner.communicate(timeout=60)
                final = final or json.loads(rest.splitlines()[-1])
                if final["final"]:
                    break
                action = ["resume", database, "r"]
            call([*control, "export", database, "r", export])
            document = json.loads(Path(export).read_text())
            check = call([sys.executable, "-m", "evo", "ledger-check", database, "r", export])
            bound = f"{base}-bound.json"
            call([*control, "export", database, "r", bound, "--with-manifest"])
            kept = json.loads(call([*control, "status", database, "r"]).stdout)["manifest_hash"]
            verified = call([*control, "check-export", bound, "--expect-manifest", kept])
            records.append(
                {
                    "seed": seed,
                    "max_rounds": rounds,
                    "pauses": pauses,
                    "events": len(document["events"]),
                    "stop_reason": document["stop_reason"],
                    "continuous_hash": continuous["final_hash"],
                    "controlled_hash": document["final_hash"],
                    "identical_document": json.dumps(document, sort_keys=True)
                    == json.dumps(continuous, sort_keys=True),
                    "ledger_check_exit": check.returncode,
                    "check_export_exit": verified.returncode,
                }
            )
    (out / "replay-checks.json").write_text(json.dumps(records, indent=2) + "\n")
    ok = all(
        r["identical_document"] and r["ledger_check_exit"] == 0 and r["check_export_exit"] == 0
        for r in records
    )
    return {"passed": ok and records[0]["controlled_hash"] == SEED_42_HASH, "runs": records}


def crash_case(seed: int, folder: Path) -> dict:
    """Kill a free runner at arbitrary instants until the run ends anyway."""
    rng, database, kills = Random(seed), folder / f"crash{seed}.db", 0
    control = [sys.executable, "-m", "evo", "control"]
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    position = 0
    while True:
        status = call([*control, "status", database, "r"])
        if status.returncode == 0:
            state = json.loads(status.stdout)
            assert state["position"] >= position, "confirmed progress was lost"
            position = state["position"]
            if state["final"]:
                break
            assert call([*control, "pause", database, "r"]).returncode == 0
            action = ["resume", database, "r"]
        else:  # killed before the run existed at all
            assert position == 0, status.stderr
            action = ["start", database, "r", "--seed", seed]
        runner = subprocess.Popen(
            [str(part) for part in [*control, *action]],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            runner.wait(timeout=rng.uniform(0.05, 0.3))
        except subprocess.TimeoutExpired:
            runner.kill()
            runner.wait()
            kills += 1
    return {"case": f"crash seed {seed}", "kills": kills, "same": same_as_demo(database, seed)}


def burst_case(seed: int, folder: Path) -> dict:
    """Competing pause and resume processes, so several runners overlap."""
    database = folder / f"burst{seed}.db"
    control = [sys.executable, "-m", "evo", "control"]
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    commands = [["start", database, "r", "--seed", seed], *[["pause", database, "r"]] * 6]
    commands += [["resume", database, "r"]] * 6
    order = commands[1:]
    Random(seed).shuffle(order)
    processes = [
        subprocess.Popen(
            [str(part) for part in [*control, *command]],
            cwd=ROOT,
            env=env,
            text=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        for command in [commands[0], *order]
    ]
    errors = [process.communicate(timeout=60)[1] for process in processes]
    codes = [process.returncode for process in processes]
    assert codes[0] == 0 and set(codes) <= {0, 2}, (codes, errors)
    assert not any("Traceback" in error for error in errors), errors
    if not json.loads(call([*control, "status", database, "r"]).stdout)["final"]:
        assert call([*control, "pause", database, "r"]).returncode == 0
        assert call([*control, "resume", database, "r"]).returncode == 0
    epoch = json.loads(call([*control, "status", database, "r"]).stdout)["epoch"]
    return {"case": f"burst seed {seed}", "epoch": epoch, "same": same_as_demo(database, seed)}


def same_as_demo(database: Path, seed: int) -> bool:
    export, demo = Path(f"{database}.json"), Path(f"{database}.demo.json")
    call([sys.executable, "-m", "evo", "control", "export", database, "r", export])
    call([sys.executable, "-m", "evo", "demo", "--seed", seed, "--output", demo])
    left, right = (json.loads(path.read_text()) for path in (export, demo))
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def stress(out: Path) -> dict:
    """Timing varies between executions; the asserted invariants must not."""
    with tempfile.TemporaryDirectory() as temp, ThreadPoolExecutor(max_workers=3) as pool:
        folder = Path(temp)
        jobs = [pool.submit(crash_case, seed, folder) for seed in range(8)]
        jobs += [pool.submit(burst_case, seed, folder) for seed in range(6)]
        results = [job.result() for job in jobs]
    (out / "stress.json").write_text(json.dumps(results, indent=2) + "\n")
    kills = sum(result.get("kills", 0) for result in results)
    return {
        "passed": all(result["same"] for result in results) and kills > 0,
        "cases": len(results),
        "random_kills": kills,
    }


def clean_tree(_: Path, root: Path = ROOT) -> dict:
    """Evidence only identifies a commit if the tested files are the commit's.

    The whole repository is examined. The only exception is untracked files
    under evidence/, where the release gate writes before this one runs. Only
    the committed root .gitignore excludes paths, so a local or nested ignore
    rule cannot hide a file.
    """
    changed = call(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root)
    others = call(["git", "ls-files", "-z", "--others", "--exclude-from=.gitignore"], cwd=root)
    flagged = call(["git", "ls-files", "-z", "-v"], cwd=root)
    untracked = [p for p in others.stdout.split("\0") if p and not p.startswith("evidence/")]
    dirty = changed.stdout.splitlines() + [f"?? {path}" for path in untracked]
    # assume-unchanged and skip-worktree hide an edit from git status.
    dirty += [entry for entry in flagged.stdout.split("\0") if entry and not entry.startswith("H ")]
    ran = changed.returncode == others.returncode == flagged.returncode == 0
    return {"passed": ran and not dirty, "dirty": dirty}


def mutant(name: str) -> dict:
    file, old, new = MUTATIONS.get(name, (CONTROL, "", ""))
    source = (ROOT / file).read_text(encoding="utf-8")
    if old and source.count(old) != 1:
        return {"id": name, "status": "INCONCLUSIVE", "reason": f"{source.count(old)} matches"}
    with tempfile.TemporaryDirectory(prefix="evo-g01-mutant-") as temp:
        copy = Path(temp)
        for folder in ("src", "tests", "fixtures"):
            shutil.copytree(
                ROOT / folder, copy / folder, ignore=shutil.ignore_patterns("__pycache__")
            )
        shutil.copy2(ROOT / "pyproject.toml", copy)
        (copy / file).write_text(source.replace(old, new) if old else source, encoding="utf-8")
        command = [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider"]
        try:
            result = call([*command, *TESTS], cwd=copy, timeout=180)
        except subprocess.TimeoutExpired:
            return {"id": name, "status": "INCONCLUSIVE", "reason": "timeout"}
    status = {0: "SURVIVED", 1: "DETECTED"}.get(result.returncode, "INCONCLUSIVE")
    failed = [line for line in result.stdout.splitlines() if line.startswith(("FAILED", "SUBFAIL"))]
    return {"id": name, "status": status, "detected_by": failed[0][:200] if failed else None}


def mutations(out: Path) -> dict:
    baseline = mutant("BASELINE")  # unmodified copy: failures below come from the mutation
    if baseline["status"] != "SURVIVED":
        return {"passed": False, "baseline": baseline}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(mutant, MUTATIONS))
    (out / "control-mutations.json").write_text(json.dumps(results, indent=2) + "\n")
    detected = sum(result["status"] == "DETECTED" for result in results)
    return {
        "passed": detected == len(MUTATIONS),
        "baseline_copy": "PASS",
        "detected": f"{detected}/{len(MUTATIONS)}",
        "others": [r for r in results if r["status"] != "DETECTED"],
        "scope": "selected controller defects, not a mutation score",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "evidence/gates/G01/verification")
    out = parser.parse_args().output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    checks = {}
    for check in (clean_tree, protected, tests, replays, stress, mutations):
        start = time.monotonic()
        try:
            record = check(out)
        except Exception as exc:  # an unfinished check is never a pass
            record = {"passed": False, "error": repr(exc)}
        checks[check.__name__] = {**record, "seconds": round(time.monotonic() - start, 1)}
        print(f"{check.__name__}: {'PASS' if record['passed'] else 'FAIL'}", flush=True)
    report = {
        "gate": "G01 operator control (complementary)",
        "commit": call(["git", "rev-parse", "HEAD"]).stdout.strip(),
        "python": sys.version,
        "checks": checks,
        "passed": all(record["passed"] for record in checks.values()),
        "not_covered": "real decider timeout, Windows (see verify_windows.py), power loss, "
        "death inside COMMIT, WAL, mutation score (see measure_mutation.py)",
    }
    (out / "g01.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"G01 control: {'PASS' if report['passed'] else 'FAIL'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
