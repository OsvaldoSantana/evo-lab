"""Native Windows verification of the G01 operator control (PD-001).

Runs only on native Windows with CPython 3.12: WSL, Wine and other systems are
refused. It runs the whole test suite and four drills with real processes in a
folder whose path has spaces, then writes windows.json with SHA, system,
versions, commands and exit codes. Every skipped test is listed with its reason
and fails the run. A failed drill, close or cleanup is recorded, and
windows.json is written from the moment the run begins. scripts/verify.py is not run here: its coverage lookup uses
"/" in a path. A check that did not run is a failure.
Usage: uv run --locked python scripts/verify_windows.py --output evidence/windows
"""

from __future__ import annotations

import argparse
from contextlib import closing
import ctypes
import json
import os
from pathlib import Path
import platform
import queue
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from xml.etree import ElementTree

from verify_g01 import SEED_42_HASH, clean_tree, without_git_variables

ROOT = Path(__file__).resolve().parents[1]
CLEANUP_SECONDS = 10.0  # an antivirus or a dying process may hold a file for a while
KILL_CODE = 137  # os.kill on Windows is TerminateProcess with this exit code
KILL_SIGNAL = getattr(signal, "SIGKILL", KILL_CODE)
KILLED = -KILL_SIGNAL if os.name == "posix" else KILL_SIGNAL
DIFFERENCES = [
    "Ctrl-C cannot be delivered to a single child process on Windows: the tests raise "
    "SIGINT inside the child (signal.raise_signal). The console event itself is not exercised.",
    "Abrupt death is TerminateProcess (exit 137 from os.kill, 1 from Popen.kill), not SIGKILL.",
    "scripts/verify.py (release profile) is not run on Windows.",
]


def refusal() -> str | None:
    """Why this is not an acceptable place to run, or None."""
    if sys.platform != "win32":
        return f"not native Windows (sys.platform={sys.platform!r}; WSL counts as Linux)"
    if hasattr(ctypes.WinDLL("ntdll"), "wine_get_version"):
        return "Wine is not native Windows"
    if platform.python_implementation() != "CPython" or sys.version_info[:2] != (3, 12):
        return f"Python 3.12 is required, found {platform.python_version()}"
    return None


def environment() -> dict:
    return {**os.environ, "PYTHONPATH": str(ROOT / "src")}


def output_of(*command: str) -> str:
    try:
        env = without_git_variables()
        result = subprocess.run(
            command, cwd=ROOT, env=env, text=True, capture_output=True, timeout=60
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"unavailable: {exc}"
    return result.stdout.strip() if result.returncode == 0 else f"exit {result.returncode}"


def require(condition: object, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def rows(database: Path) -> list:
    with closing(sqlite3.connect(database)) as db:
        return [
            db.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
            for table in ("runs", "events", "controls")
        ]


def stored_events(database: Path) -> list:
    return [json.loads(row[2]) for row in rows(database)[1]]


class Runner:
    """A live `control start|resume` child whose lines are read with a deadline."""

    def __init__(self, drill: "Drill", *args: object) -> None:
        command = drill.command("control", *args)
        self.record = {"args": command[3:], "exit_code": None}
        drill.commands.append(self.record)
        self.process = subprocess.Popen(
            command,
            cwd=drill.folder,
            env=environment(),
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.lines: queue.Queue = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        drill.runners.append(self)

    def _read(self) -> None:
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def line(self) -> dict:
        value = self.lines.get(timeout=60)
        if value is None:  # only now is stderr complete and safe to read
            raise AssertionError(f"runner ended early: {self.process.stderr.read()}")
        return json.loads(value)

    def proceed(self) -> None:
        self.process.stdin.write("\n")
        self.process.stdin.flush()

    def step(self, count: int) -> None:
        """Confirm `count` opportunities and stop at the gate of the next one."""
        for seq in range(1, count + 1):
            require(self.line() == {"awaiting": seq}, f"expected gate {seq}")
            self.proceed()
            require(self.line()["confirmed"] == seq, f"expected confirmation {seq}")
        require(self.line() == {"awaiting": count + 1}, "runner is not waiting at the gate")

    def finish(self) -> int:
        self.process.wait(timeout=60)
        self.record["exit_code"] = self.process.returncode
        return self.process.returncode

    def close(self) -> None:
        try:
            if self.process.poll() is None:
                self.process.kill()
            self.finish()
        finally:
            self.reader.join(timeout=10)
            for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
                stream.close()


class Drill:
    """Real processes of the CLI, inside a folder whose path has spaces."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.commands: list[dict] = []
        self.runners: list[Runner] = []
        self.plans = folder / "empty plans.json"
        self.plans.write_text("{}", encoding="utf-8")

    @staticmethod
    def command(*args: object) -> list[str]:
        return [sys.executable, "-m", "evo", *map(str, args)]

    def evo(self, *args: object, expect: int = 0) -> subprocess.CompletedProcess:
        command = self.command(*args)
        result = subprocess.run(
            command,
            cwd=self.folder,
            env=environment(),
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.commands.append({"args": command[3:], "exit_code": result.returncode})
        require(result.returncode == expect, f"{command[3:]}: {result.returncode} {result.stderr}")
        require("Traceback" not in result.stderr, result.stderr)
        return result

    def answer(self, *args: object) -> dict:
        return json.loads(self.evo("control", *args).stdout.splitlines()[-1])

    def fixtures(self) -> list:
        return [
            "--scenario",
            ROOT / "fixtures/p0.json",
            "--plans",
            ROOT / "fixtures/p0_plans.json",
        ]

    def continuous(self, name: str, *args: object) -> dict:
        output = self.folder / name
        self.evo("demo", *args, "--output", output)
        return json.loads(output.read_text(encoding="utf-8"))

    def exported(self, database: Path, name: str) -> dict:
        output = self.folder / name
        self.evo("control", "export", database, "r", output)
        return json.loads(output.read_text(encoding="utf-8"))

    def same_events(self, left: list, right: list) -> None:
        require(len(left) == len(right), f"{len(left)} events against {len(right)}")
        for one, other in zip(left, right):
            require(canonical(one) == canonical(other), f"event {other['seq']} differs")


def pause_and_new_process(drill: Drill) -> dict:
    """Pause a started run, end its runner, resume in a new process."""
    database = drill.folder / "pause run.db"
    reference = drill.continuous("continuous.json", "--seed", 42, *drill.fixtures())
    runner = Runner(drill, "start", database, "r", "--seed", 42, "--step", *drill.fixtures())
    runner.step(6)
    paused = drill.answer("pause", database, "r")
    require((paused["status"], paused["position"]) == ("paused", 6), str(paused))
    runner.close()  # TerminateProcess while it waits at the gate
    final = drill.answer("resume", database, "r")
    require(final["state_hash"] == SEED_42_HASH == reference["final_hash"], "final hash differs")
    export = drill.exported(database, "paused.json")
    drill.same_events(export["events"], reference["events"])
    require(canonical(export) == canonical(reference), "exported document differs")
    return {"paused_at": 6, "events": len(export["events"]), "final_hash": export["final_hash"]}


def forced_kill(drill: Drill) -> dict:
    """Kill the runner mid-run; the stored prefix is the continuous prefix."""
    settings = ["--seed", 7, "--rounds", 60, "--plans", drill.plans]
    reference = drill.continuous("long.json", *settings, "--scenario", ROOT / "fixtures/p0.json")
    cases = []
    for name, step in (("running free", False), ("waiting at the gate", True)):
        database = drill.folder / f"kill {name}.db"
        arguments = ["start", database, "r", *settings, "--scenario", ROOT / "fixtures/p0.json"]
        if step:
            runner = Runner(drill, *arguments, "--step")
            runner.step(7)
        else:
            runner = Runner(drill, *arguments)
            for seq in range(1, 41):
                require(runner.line()["confirmed"] == seq, f"expected confirmation {seq}")
        os.kill(runner.process.pid, KILL_SIGNAL)
        code = runner.finish()
        require(code == KILLED, f"exit {code}, expected {KILLED}")
        state = drill.answer("status", database, "r")
        prefix = stored_events(database)
        require(state["status"] == "running", state["status"])
        require(0 < len(prefix) == state["position"] < state["total"], "not mid-run")
        drill.same_events(prefix, reference["events"][: len(prefix)])
        drill.answer("pause", database, "r")
        drill.answer("resume", database, "r")
        export = drill.exported(database, f"kill {name}.json")
        drill.same_events(export["events"], reference["events"])
        require(canonical(export) == canonical(reference), "exported document differs")
        cases.append({"case": name, "killed_after": len(prefix), "exit_code": code})
    return {"cases": cases, "events": len(reference["events"])}


def verifiers(drill: Drill) -> dict:
    """replay, ledger-check, bound export and check-export."""
    database, export = drill.folder / "verify run.db", drill.folder / "v1 export.json"
    bound = drill.folder / "bound export.json"
    drill.answer("start", database, "r", *drill.fixtures())
    drill.evo("control", "export", database, "r", export)
    drill.evo("replay", export)
    drill.evo("ledger-check", database, "r", export)
    drill.evo("control", "export", database, "r", bound, "--with-manifest")
    kept = drill.answer("status", database, "r")["manifest_hash"]
    checked = drill.answer("check-export", bound, "--expect-manifest", kept)
    require(checked["external_hash_compared"] and checked["manifest_hash"] == kept, str(checked))
    envelope = json.loads(bound.read_text(encoding="utf-8"))
    envelope["run"]["max_rounds"] = 11
    bound.write_text(json.dumps(envelope), encoding="utf-8")
    drill.evo("control", "check-export", bound, expect=2)
    return {"manifest_hash": kept, "tampered_limit_rejected": True}


def repeated_pause(drill: Drill) -> dict:
    """A repeated pause changes nothing and nothing is written after confirmation."""
    database = drill.folder / "repeated pause.db"
    runner = Runner(drill, "start", database, "r", "--step", *drill.fixtures())
    runner.step(4)
    first = drill.answer("pause", database, "r")
    require(first["changed"] and first["position"] == 4, str(first))
    frozen, content = rows(database), database.read_bytes()
    second = drill.answer("pause", database, "r")
    require(not second["changed"] and second["position"] == 4, str(second))
    runner.proceed()  # release the gate: the runner must see the pause
    last = runner.line()
    require((last["runner"], last["status"]) == ("stopped", "paused"), str(last))
    require(runner.finish() == 0, "runner exit")
    require(not drill.answer("pause", database, "r")["changed"], "third pause changed")
    require(rows(database) == frozen and database.read_bytes() == content, "database written")
    return {"position": 4}


DRILLS = (pause_and_new_process, forced_kill, verifiers, repeated_pause)


def remove_folder(folder: Path) -> str | None:
    """Delete a drill folder, retrying; the last error if it could not be."""
    deadline = time.monotonic() + CLEANUP_SECONDS
    while True:
        try:
            shutil.rmtree(folder)
            return None
        except OSError as exc:
            if not folder.exists():
                return None
            if time.monotonic() >= deadline:
                return repr(exc)
            time.sleep(0.2)


def run_drill(function) -> dict:
    temp = Path(tempfile.mkdtemp(prefix="evo g01 drill "))
    start = time.monotonic()
    drill, close_errors, cleanup_error = None, [], None
    try:
        folder = temp / "folder with spaces"
        folder.mkdir()
        drill = Drill(folder)
        record = {"passed": True, **function(drill)}
    except Exception as exc:  # an unfinished drill is never a pass
        record = {"passed": False, "error": repr(exc)}
    finally:
        for runner in drill.runners if drill else []:
            try:
                runner.close()
            except Exception as exc:  # recorded beside, never over, the drill's error
                close_errors.append(repr(exc))
        cleanup_error = remove_folder(temp)
    if close_errors:
        record.update(passed=False, close_errors=close_errors)
    if cleanup_error:
        record.update(passed=False, cleanup_error=cleanup_error)
    record["seconds"] = round(time.monotonic() - start, 1)
    record["commands"] = drill.commands if drill else []
    return record


def read_junit(path: Path) -> dict:
    cases = list(ElementTree.parse(path).getroot().iter("testcase"))

    def named(tag: str) -> list:
        return [
            {
                "test": f"{case.get('classname')}::{case.get('name')}",
                "reason": case.find(tag).get("message", ""),
            }
            for case in cases
            if case.find(tag) is not None
        ]

    return {
        "tests": len(cases),
        "skipped": named("skipped"),
        "failures": named("failure") + named("error"),
    }


def suite(out: Path) -> dict:
    command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    command.append(f"--junitxml={out / 'tests.xml'}")
    result = subprocess.run(
        command, cwd=ROOT, env=environment(), capture_output=True, timeout=900, check=False
    )
    (out / "tests.log").write_bytes(result.stdout + result.stderr)
    record = {"command": command[1:], "exit_code": result.returncode}
    record.update(read_junit(out / "tests.xml"))
    record["passed"] = (
        result.returncode == 0
        and record["tests"] > 0
        and not record["skipped"]
        and not record["failures"]
    )
    return record


def identification() -> dict:
    return {
        "commit": output_of("git", "rev-parse", "HEAD"),
        "system": platform.platform(),
        "windows": platform.win32_ver(),
        "machine": platform.machine(),
        "python": sys.version,
        "sqlite": sqlite3.sqlite_version,
        "git": output_of("git", "--version"),
        "uv": output_of("uv", "--version"),
        "repository_path_has_spaces": " " in str(ROOT),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "evidence/windows")
    out = parser.parse_args().output.resolve()
    reason = refusal()
    if reason:
        print(f"verify_windows refused: {reason}")
        return 2
    out.mkdir(parents=True, exist_ok=True)
    report = {
        "gate": "G01 operator control on native Windows",
        "differences_from_posix": DIFFERENCES,
        "checks": {},
        "passed": False,
    }

    def save() -> None:
        text = json.dumps(report, indent=2, default=repr) + "\n"
        (out / "windows.json").write_text(text, encoding="utf-8")

    def attempt(name: str, function) -> None:
        try:
            record = function()
        except Exception as exc:  # a check that did not finish did not pass
            record = {"passed": False, "error": repr(exc)}
        report["checks"][name] = record
        print(f"{name}: {'PASS' if record['passed'] else 'FAIL'}", flush=True)
        save()

    save()  # replaces any older report before anything can go wrong
    try:
        report.update(identification())
        attempt("clean_tree", lambda: clean_tree(out))
        attempt("suite", lambda: suite(out))
        for drill_function in DRILLS:
            attempt(drill_function.__name__, lambda f=drill_function: run_drill(f))
        report["passed"] = all(record["passed"] for record in report["checks"].values())
    except Exception as exc:
        report["error"] = repr(exc)
    finally:
        save()
    print(f"G01 Windows: {'PASS' if report['passed'] else 'FAIL'} at {report.get('commit')}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
