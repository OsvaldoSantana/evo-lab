"""Record of an I/O failure and the exit code of a broken channel (CONTROL_G01.md section 12).

Commands run in this process whenever a failure has to be injected. H1 to H21 are
the hostile cases of the mission; H18 belongs to the report.
"""

from __future__ import annotations

from contextlib import closing, redirect_stderr, redirect_stdout
import errno
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

from evo import incidents
from evo.__main__ import main
from evo.control import Controller
from evo.ledger import Ledger
from test_control import ROOT, ControlCase, rows

EXISTING = ("status", "pause", "resume", "cancel", "export", "report")  # never create a database
CREATING = ("start", "demo")
REAL_ADVANCE, REAL_STAT, REAL_OPEN = Controller.advance, os.stat, Path.open


def coded(name: str) -> sqlite3.OperationalError:
    """The error SQLite would raise with this extended code."""
    error = sqlite3.OperationalError("injected")
    error.sqlite_errorcode, error.sqlite_errorname = getattr(sqlite3, name), name
    return error


class IncidentCase(ControlCase):
    def evo(self, *args: object) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        argv = mock.patch.object(sys, "argv", ["evo", *map(str, args)])
        with argv, redirect_stdout(out), redirect_stderr(err):
            code = main()
        return code, out.getvalue(), err.getvalue()

    def arguments(self, command: str, database: Path, output: Path | None = None) -> list:
        if command == "demo":
            chosen = ["demo", "--database", database, "--run-id", "r"]
            return chosen + (["--output", output] if output else [])
        needed = [output or self.dir / "unused.json"] if command in ("export", "report") else []
        return ["control", command, database, "r", *needed]

    def completed(self) -> None:
        claim = self.begin()
        self.open().run(claim)

    def log(self, database: Path) -> Path:
        return database.with_name(database.name + ".incidents.jsonl")

    def assertRecorded(
        self, result: tuple, database: Path, command: str, error: str, code: str | None
    ) -> None:
        self.assertEqual(result[0], 2, result)
        line, message = result[2].splitlines()
        expected = {
            "event": "io_failure",
            "run_id": "r",
            "command": command,
            "error": error,
            "code": code,
            "recorded": True,
        }
        self.assertEqual(json.loads(line), expected)
        self.assertTrue(message.startswith("EVO: "), message)
        self.assertEqual(self.log(database).read_text("ascii").splitlines()[-1], line)

    def assertOnlyInStderr(self, result: tuple, code: str) -> None:
        self.assertEqual(result[0], 2, result)
        entry = json.loads(result[2].splitlines()[0])
        self.assertEqual((entry["code"], entry["recorded"]), (code, False))
        self.assertTrue(result[2].splitlines()[1].startswith("EVO: "))

    def assertRefused(self, result: tuple, message: str = "") -> None:
        self.assertEqual((result[0], result[2].count("\n")), (2, 1), result)
        self.assertTrue(result[2].startswith(f"EVO: {message}"), result[2])
        self.assertEqual(list(self.dir.rglob("*.incidents.jsonl")), [])

    def stat_fails(self, path: Path, error: OSError):
        def stat(target, *args, **kwargs):
            if not isinstance(target, int) and os.fspath(target) == str(path):
                raise error
            return REAL_STAT(target, *args, **kwargs)

        return mock.patch.object(os, "stat", stat)

    def link(self, name: str, target: Path) -> tuple[Path, bool]:
        """A symbolic link, or False where the system does not let us create one."""
        path = self.dir / name
        try:
            path.symlink_to(target)
        except OSError:
            return path, False
        return path, True


class Classification(IncidentCase):
    def test_primary_code_decides(self) -> None:
        self.begin()
        failures = (
            "SQLITE_IOERR_WRITE SQLITE_FULL SQLITE_READONLY SQLITE_READONLY_DBMOVED SQLITE_BUSY"
            " SQLITE_LOCKED SQLITE_PERM SQLITE_CANTOPEN SQLITE_PROTOCOL"
        )
        for name in failures.split():
            with self.subTest(code=name):
                with mock.patch.object(Controller, "status", side_effect=coded(name)):
                    result = self.evo("control", "status", self.db, "r")
                self.assertRecorded(result, self.db, "status", "OperationalError", name)
        self.log(self.db).unlink()
        for name in "SQLITE_CORRUPT SQLITE_NOTADB SQLITE_CONSTRAINT_CHECK SQLITE_ERROR".split():
            with self.subTest(code=name):
                with mock.patch.object(Controller, "status", side_effect=coded(name)):
                    self.assertRefused(self.evo("control", "status", self.db, "r"), "injected")

    def test_extended_cantopen_still_looks_at_the_path(self) -> None:
        error = coded("SQLITE_CANTOPEN_ISDIR")
        self.assertIsNone(incidents.record(error, self.dir / "absent.db", "r", "status"))
        self.assertIsNotNone(incidents.record(error, self.dir / "absent.db", "r", "start"))

    def test_defect_or_interruption_is_neither_recorded_nor_a_traceback(self) -> None:
        self.begin()
        defects = (sqlite3.ProgrammingError("defect"), RuntimeError("defect"), KeyError("defect"))
        for error in (*defects, KeyboardInterrupt()):
            with self.subTest(error=type(error).__name__):
                with mock.patch.object(Controller, "status", side_effect=error):
                    self.assertRefused(self.evo("control", "status", self.db, "r"))

    def test_os_error_without_any_code_is_null(self) -> None:
        self.begin()
        with mock.patch("builtins.print", side_effect=OSError("no number")):
            result = self.evo("control", "status", self.db, "r")
        self.assertRecorded(result, self.db, "status", "OSError", None)


class DatabasePath(IncidentCase):
    def test_h1_h14_absent_path_or_folder(self) -> None:
        folder = self.dir / "folder"
        folder.mkdir()
        before = sorted(self.dir.rglob("*"))
        for command in EXISTING:
            for path in (self.dir / "absent.db", self.dir / "no" / "absent.db", folder):
                with self.subTest(command=command, path=path.name):
                    self.assertRefused(self.evo(*self.arguments(command, path)))
        for command in CREATING:
            with self.subTest(command=command):
                self.assertRefused(self.evo(*self.arguments(command, folder)))
        self.assertEqual(sorted(self.dir.rglob("*")), before)

    def test_h2_not_a_database_or_a_damaged_page(self) -> None:
        self.begin()
        damaged = self.dir / "damaged.db"
        content = self.db.read_bytes()
        damaged.write_bytes(content[:4096] + b"\xa5" * (len(content) - 4096))
        other = self.dir / "other.db"
        other.write_bytes(b"not a database " * 1000)
        for command in (*EXISTING, *CREATING):
            for path in (damaged, other):
                with self.subTest(command=command, path=path.name):
                    self.assertRefused(self.evo(*self.arguments(command, path)))

    def test_h3_folder_of_the_database_is_absent(self) -> None:
        for command in CREATING:
            with self.subTest(command=command):
                result = self.evo(*self.arguments(command, self.dir / "no" / "lab.db"))
                self.assertOnlyInStderr(result, "SQLITE_CANTOPEN")
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_h15_error_while_looking_at_the_path(self) -> None:
        absent = self.dir / "absent.db"
        for number, name in ((errno.EACCES, "EACCES"), (errno.EIO, "EIO")):
            with self.subTest(error=name), self.stat_fails(absent, OSError(number, name)):
                result = self.evo("control", "status", absent, "r")
                self.assertRecorded(result, absent, "status", "OperationalError", "SQLITE_CANTOPEN")
            demo = self.dir / f"{name}.db"
            with self.subTest(demo=name), self.stat_fails(demo, OSError(number, name)):
                result = self.evo(*self.arguments("demo", demo))
                self.assertRecorded(result, demo, "demo", type(OSError(number, "")).__name__, name)
        for log in self.dir.glob("*.incidents.jsonl"):
            log.unlink()
        loop = OSError(errno.EINVAL, "cannot be resolved")
        loop.winerror = 1921
        with self.stat_fails(absent, loop):
            self.assertRefused(self.evo("control", "status", absent, "r"))

    def test_h16_loop_of_links(self) -> None:
        for name in ("loop.db", "loop"):
            looped, real = self.link(name, self.dir / name)
            path = looped if name.endswith(".db") else looped / "lab.db"
            for command in (*EXISTING, *CREATING):
                with self.subTest(command=command, loop=name):
                    if real:
                        result = self.evo(*self.arguments(command, path))
                    else:  # a folder that cannot be opened either, reported as a loop
                        path = self.dir / "no" / "lab.db"
                        with self.stat_fails(path, OSError(errno.ELOOP, "loop")):
                            result = self.evo(*self.arguments(command, path))
                    self.assertRefused(result)

    def test_h20_reserved_name(self) -> None:
        self.completed()
        plain, reserved = self.dir / "plain.db", self.dir / "x.incidents.jsonl"
        (self.dir / "sub").mkdir()
        names = [reserved, self.dir / "X.INCIDENTS.JSONL", self.dir / "sub" / ".." / reserved.name]
        targets = {}
        for name, target in (("innocent.db", reserved), ("y.incidents.jsonl", plain)):
            path, real = self.link(name, target)
            names.append(path)
            if not real:
                targets[str(path)] = str(target)
        resolve = os.path.realpath

        def realpath(path, **kwargs):
            return targets.get(os.fspath(path)) or resolve(path, **kwargs)

        before = sorted(self.dir.iterdir())
        message = "EVO: names ending in .incidents.jsonl are reserved\n"
        with mock.patch.object(os.path, "realpath", realpath):
            for name in names:
                cases = [self.arguments(command, name) for command in (*EXISTING, *CREATING)]
                cases += [self.arguments(c, self.db, name) for c in ("export", "report")]
                cases += [self.arguments("demo", plain, name), ["demo", "--output", name]]
                for case in cases:
                    with self.subTest(case=[str(part) for part in case]):
                        self.assertEqual(self.evo(*case), (2, "", message))
        self.assertEqual(sorted(self.dir.iterdir()), before)


class Record(IncidentCase):
    def failing(self, command: str = "status") -> tuple:
        with mock.patch.object(Controller, "status", side_effect=coded("SQLITE_IOERR")):
            return self.evo("control", command, self.db, "r")

    def test_h5_record_cannot_be_written(self) -> None:
        self.begin()

        class Full(io.FileIO):
            def write(self, data):
                raise OSError(errno.ENOSPC, "full")

        class Short(io.FileIO):
            def write(self, data):
                return super().write(data[:10])

        for kind in (Full, Short):
            with self.subTest(kind=kind.__name__):
                opened = mock.patch.object(
                    incidents, "open", lambda path, mode, buffering: kind(path, "a+"), create=True
                )
                with opened:
                    self.assertOnlyInStderr(self.failing(), "SQLITE_IOERR")
        self.log(self.db).unlink()
        self.log(self.db).mkdir()
        self.assertOnlyInStderr(self.failing(), "SQLITE_IOERR")

    def test_h6_previous_lines_are_kept_and_a_cut_one_is_closed(self) -> None:
        self.begin()
        log = self.log(self.db)
        for before, between in ((b"", b""), (b'{"a": 1}\n', b""), (b'{"a": 1}\n{"event', b"\n")):
            with self.subTest(before=before):
                log.write_bytes(before)
                line = self.failing()[2].splitlines()[0]
                self.assertEqual(log.read_bytes(), before + between + line.encode() + b"\n")

    def test_h7_simultaneous_failures(self) -> None:
        self.completed()
        command = self.command("export", self.db, "r", self.dir / "no" / "out.json")
        pipes = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": None}
        running = [subprocess.Popen(command, **self.process(pipes)) for _ in range(4)]
        errors = [process.communicate(timeout=60)[1] for process in running]
        self.assertEqual([process.returncode for process in running], [2] * 4)
        lines = [error.splitlines()[0] for error in errors]
        self.assertEqual({json.loads(line)["code"] for line in lines}, {"ENOENT"})
        stored = [line for line in self.log(self.db).read_text("ascii").splitlines() if line]
        if os.name == "posix":  # section 12.4 promises nothing about this elsewhere
            self.assertEqual(stored, lines)
        else:
            print(f"H7: {len(stored)} of {len(lines)} lines", file=sys.stderr)

    def test_h8_any_run_id_is_one_ascii_line(self) -> None:
        run_id = 'a\nb "é" \udcff'
        line = incidents.record(coded("SQLITE_FULL"), self.db, run_id, "status")
        assert line is not None
        self.assertTrue(line.isascii())
        self.assertIn("\\udcff", line)
        self.assertEqual(json.loads(line)["run_id"], run_id)
        self.assertEqual(self.log(self.db).read_bytes(), line.encode() + b"\n")

    def test_h17_absent_stderr_leaves_stdout_clean(self) -> None:
        self.begin()
        out = io.StringIO()
        argv = ["evo", "control", "status", str(self.db), "r"]
        failure = mock.patch.object(Controller, "status", side_effect=coded("SQLITE_IOERR"))
        with failure, mock.patch.object(sys, "argv", argv), mock.patch.object(sys, "stderr", None):
            with redirect_stdout(out):
                self.assertEqual(main(), 2)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(json.loads(self.log(self.db).read_text())["code"], "SQLITE_IOERR")


class Running(IncidentCase):
    def interfere(self, at: int, action):
        """`action(controller)` right before opportunity `at`, with the database open."""
        turns = iter(range(1, 100))

        def advance(controller, *args):
            if next(turns) == at:
                action(controller)
            return REAL_ADVANCE(controller, *args)

        return mock.patch.object(Controller, "advance", advance)

    def test_h4_full_database_in_the_middle_of_an_opportunity(self) -> None:
        def fill(controller) -> None:
            controller._conn.execute("PRAGMA max_page_count = 1")  # no page beyond the present

        for command in CREATING:
            with self.subTest(command=command):
                database = self.dir / f"{command}.db"
                with self.interfere(6, fill):
                    result = self.evo(*self.arguments(command, database))
                self.assertRecorded(result, database, command, "OperationalError", "SQLITE_FULL")
                with closing(sqlite3.connect(database)) as db:
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                status = json.loads(self.evo("control", "status", database, "r")[1])
                self.assertEqual(status["status"], "running")
                self.assertEqual(status["position"], len(rows(database)[1]))
                if command == "start":
                    last = json.loads(result[1].splitlines()[-1])
                    self.assertEqual(status["position"], last["confirmed"])

    def test_h10_lock_deadline(self) -> None:
        self.begin()
        short = mock.patch.dict(Controller.__init__.__kwdefaults__, lock_timeout=0.1)
        for command, mode, error in (
            ("pause", "IMMEDIATE", "TimeoutError"),
            ("cancel", "IMMEDIATE", "TimeoutError"),
            ("status", "EXCLUSIVE", "OperationalError"),
        ):
            with self.subTest(command=command):
                with closing(sqlite3.connect(self.db, isolation_level=None)) as other:
                    other.execute(f"BEGIN {mode}")
                    with short:
                        result = self.evo("control", command, self.db, "r")
                self.assertRecorded(result, self.db, command, error, "SQLITE_BUSY")
                self.assertEqual(self.open().status("r")["status"], "running")

    def test_h10_deadline_of_the_final_check_of_demo(self) -> None:
        other = sqlite3.connect(self.db, isolation_level=None)
        self.addCleanup(other.close)
        short = mock.patch.dict(Ledger.__init__.__kwdefaults__, timeout=0.1)
        hold = mock.patch.object(
            incidents, "require_present", lambda _: other.execute("BEGIN EXCLUSIVE")
        )
        with short, hold:
            result = self.evo(*self.arguments("demo", self.db, self.dir / "out.json"))
        other.rollback()
        self.assertRecorded(result, self.db, "demo", "OperationalError", "SQLITE_BUSY")
        self.assertFalse((self.dir / "out.json").exists())
        self.assertEqual(self.open().status("r")["status"], "complete")

    def test_h12_database_moved_during_the_run(self) -> None:
        for command in ("start", "resume"):
            with self.subTest(command=command):
                self.db = self.dir / f"{command}.db"
                if command == "resume":
                    self.paused_at(2)

                def move(_) -> None:
                    try:
                        self.db.rename(self.dir / f"{command}-moved.db")
                    except PermissionError:  # Windows keeps an open file in place
                        raise coded("SQLITE_READONLY_DBMOVED") from None

                with self.interfere(3, move):
                    result = self.evo(*self.arguments(command, self.db))
                self.assertRecorded(
                    result, self.db, command, "OperationalError", "SQLITE_READONLY_DBMOVED"
                )

    def test_h19_database_gone_before_the_final_check_of_demo(self) -> None:
        real = incidents.require_present

        def moved(database: Path) -> None:
            database.rename(self.dir / "moved.db")
            real(database)

        with mock.patch.object(incidents, "require_present", moved):
            result = self.evo(*self.arguments("demo", self.db))
        self.assertRecorded(result, self.db, "demo", "FileNotFoundError", "ENOENT")
        self.assertFalse(self.db.exists())


class Output(IncidentCase):
    def verifier(self, command: str, output: Path) -> list:
        return ["replay", output] if command == "demo" else ["control", "check-report", output]

    def test_h9_output_that_cannot_be_written(self) -> None:
        self.completed()

        def cut(path, mode="r", *args, **kwargs):
            file = REAL_OPEN(path, mode, *args, **kwargs)
            if mode == "x":
                write = file.write

                def half(text):
                    write(text[: len(text) // 2])
                    raise OSError(errno.ENOSPC, "full")

                file.write = half
            return file

        for command, check in (
            (["export"], ["replay"]),
            (["export", "--with-manifest"], ["control", "check-export"]),
            (["report"], ["control", "check-report"]),
            (["demo"], ["replay"]),
        ):
            with self.subTest(command=command):
                database = self.dir / "demo.db" if command == ["demo"] else self.db
                before = rows(database) if database == self.db else None
                missing = self.dir / "no" / "out.json"
                args = self.arguments(command[0], database, missing) + command[1:]
                self.assertRecorded(
                    self.evo(*args), database, command[0], "FileNotFoundError", "ENOENT"
                )
                if command == ["demo"]:
                    database = self.dir / "demo2.db"
                output = self.dir / f"{'-'.join(command)}.json"
                args = self.arguments(command[0], database, output) + command[1:]
                with mock.patch.object(Path, "open", cut):
                    result = self.evo(*args)
                self.assertRecorded(result, database, command[0], "OSError", "ENOSPC")
                self.assertGreater(output.stat().st_size, 0)
                self.assertEqual(self.evo(*check, output)[0], 2)
                if before is not None:
                    self.assertEqual(rows(database), before)

    def test_stdout_whose_reader_is_gone(self) -> None:
        class Closed(io.StringIO):
            def write(self, text):
                raise BrokenPipeError(errno.EPIPE, "Broken pipe")

        for command in CREATING:
            with self.subTest(command=command):
                database = self.dir / f"{command}.db"
                argv = ["evo", *map(str, self.arguments(command, database))]
                err = io.StringIO()
                with mock.patch.object(sys, "argv", argv), redirect_stderr(err):
                    with redirect_stdout(Closed()):
                        code = main()
                result = (code, "", err.getvalue())
                self.assertRecorded(result, database, command, "BrokenPipeError", "EPIPE")
                # What was confirmed stays: one event of `start`, the whole run of `demo`.
                status = json.loads(self.evo("control", "status", database, "r")[1])
                expected = ("running", 1) if command == "start" else ("complete", 19)
                self.assertEqual((status["status"], status["position"]), expected)

    def test_h20_loop_in_the_folder_of_the_output(self) -> None:
        looped, real = self.link("loop", self.dir / "loop")
        output = looped / "out.json"  # without links, a folder that is not there
        result = self.evo(*self.arguments("demo", self.db, output))
        entry = json.loads(result[2].splitlines()[0])
        self.assertEqual((result[0], entry["recorded"]), (2, True))
        if real:
            self.assertEqual(entry["code"], "ELOOP")
        self.assertEqual(self.evo("demo", "--output", output)[0], 2)

    def test_h11_ordinary_refusals_keep_their_message(self) -> None:
        self.completed()
        taken = self.dir / "taken.json"
        taken.write_text("mine", encoding="utf-8")
        absent = self.dir / "absent.json"
        exists = f"[Errno {errno.EEXIST}] File exists: {str(taken)!r}"
        for args, message in (
            (["control", "pause", self.db, "r"], "Run is complete; cannot become paused"),
            (["control", "status", self.db, "x"], "Unknown run ID"),
            (["control", "start", self.db, "r"], "Duplicate run ID or invalid run record"),
            (["control", "export", self.db, "r", taken], exists),
            (["control", "report", self.db, "r", taken], exists),
            (
                self.arguments("demo", self.dir / "new.db", taken),
                "refusing to overwrite an existing run export",
            ),
            (
                ["control", "start", self.db, "y", "--plans", absent],
                f"[Errno {errno.ENOENT}] No such file or directory: {str(absent)!r}",
            ),
        ):
            with self.subTest(args=[str(arg) for arg in args]):
                self.assertRefused(self.evo(*args), message + "\n")
        self.assertEqual(taken.read_text(encoding="utf-8"), "mine")


# A channel that is always full, for systems without /dev/full.
SIMULATED = """
import io, sys
class Full(io.RawIOBase):
    def writable(self): return True
    def write(self, data): raise OSError(28, "full")
raw = Full()
raw = raw if {unbuffered} else io.BufferedWriter(raw)
sys.{channel} = io.TextIOWrapper(raw, write_through={unbuffered}, line_buffering={line})
sys.argv = ["evo", *sys.argv[1:]]
from evo.__main__ import main
raise SystemExit(main())
"""


class Channels(IncidentCase):
    """H13: 2 and never 120, with and without buffer."""

    def broken(self, channel: str, kind: str, unbuffered: bool, *args: object) -> tuple[int, str]:
        """Exit code and what the healthy channel received."""
        program = ["-m", "evo"]
        options: dict = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        opened: list[int] = []
        if kind == "simulated":
            line = channel == "stderr"
            program = [
                "-c",
                SIMULATED.format(channel=channel, unbuffered=unbuffered, line=line),
            ]
        elif kind == "full":
            opened = [os.open("/dev/full", os.O_WRONLY)]
        else:
            reader, writer = os.pipe()
            os.close(reader)
            opened = [writer]
        if opened:
            options[channel] = opened[0]
        environment = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUNBUFFERED": "1"}
        if not unbuffered:
            del environment["PYTHONUNBUFFERED"]
        try:
            result = subprocess.run(
                [sys.executable, *program, *map(str, args)],
                **self.process({"env": environment, **options}),
            )
        finally:
            for descriptor in opened:
                os.close(descriptor)
        return result.returncode, (result.stderr if channel == "stdout" else result.stdout) or ""

    def test_h13_exit_code(self) -> None:
        self.completed()
        exported = self.dir / "run.json"
        self.assertEqual(self.evo("control", "export", self.db, "r", exported)[0], 0)
        missing = self.dir / "no" / "out.json"
        log = self.log(self.db)
        kinds = ["closed", "simulated", *(["full"] if os.path.exists("/dev/full") else [])]
        number = 0
        for kind in kinds:
            for unbuffered in (False, True):
                with self.subTest(kind=kind, unbuffered=unbuffered):
                    number += 1
                    # stdout: the run is confirmed up to the line that could not be printed.
                    started = self.dir / f"started-{number}.db"
                    args = ("control", "start", started, "r")
                    code, err = self.broken("stdout", kind, unbuffered, *args)
                    self.assertEqual((code, len(err.splitlines())), (2, 2), err)
                    self.assertEqual(json.loads(err.splitlines()[0])["recorded"], True)
                    self.assertEqual(len(self.log(started).read_text().splitlines()), 1)
                    status = json.loads(self.evo("control", "status", started, "r")[1])
                    self.assertEqual((status["status"], status["position"]), ("running", 1))
                    for args in (
                        ("replay", exported),
                        ("ledger-check", self.db, "r", exported),
                        ("demo",),
                    ):
                        code, err = self.broken("stdout", kind, unbuffered, *args)
                        self.assertEqual((code, len(err.splitlines())), (2, 1), (args, err))
                    # stderr: a refusal leaves no record, a failure of I/O does.
                    refusals = (("control", "pause", self.db, "r"), ("replay", missing))
                    for args in refusals:
                        code, out = self.broken("stderr", kind, unbuffered, *args)
                        self.assertEqual((code, out), (2, ""), args)
                    self.assertFalse(log.exists())
                    args = ("control", "export", self.db, "r", missing)
                    self.assertEqual(self.broken("stderr", kind, unbuffered, *args), (2, ""))
                    self.assertEqual(json.loads(log.read_text())["code"], "ENOENT")
                    log.unlink()
                    # Nothing to say on a broken stderr is not a failure.
                    args = ("control", "status", self.db, "r")
                    self.assertEqual(self.broken("stderr", kind, unbuffered, *args)[0], 0)


if __name__ == "__main__":
    unittest.main()
