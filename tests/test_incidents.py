"""Record of an I/O failure (contracts/CONTROL_G01.md section 12).

Commands run in this process whenever a failure has to be injected. H1 to H21 are
the hostile cases of the mission; those not here come with the code they prove.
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
from test_control import ControlCase

EXISTING = ("status", "pause", "resume", "cancel", "export", "report")  # never create a database
CREATING = ("start", "demo")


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
            try:
                code = main()
            except SystemExit as stopped:
                code = stopped.code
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
        self.assertEqual((result[0], result[2].count("\n")), (2, 2), result)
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


class Classification(IncidentCase):
    def test_primary_code_decides(self) -> None:
        self.begin()
        failures = (
            "SQLITE_IOERR_WRITE SQLITE_FULL SQLITE_READONLY SQLITE_READONLY_DBMOVED SQLITE_BUSY"
            " SQLITE_LOCKED SQLITE_PERM SQLITE_CANTOPEN SQLITE_CORRUPT SQLITE_PROTOCOL"
        )
        for name in failures.split():
            with self.subTest(code=name):
                with mock.patch.object(Controller, "status", side_effect=coded(name)):
                    result = self.evo("control", "status", self.db, "r")
                self.assertRecorded(result, self.db, "status", "OperationalError", name)
        self.log(self.db).unlink()
        for name in "SQLITE_NOTADB SQLITE_CONSTRAINT_CHECK SQLITE_ERROR".split():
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

    def test_h2_not_a_database(self) -> None:
        other = self.dir / "other.db"
        other.write_bytes(b"not a database " * 1000)
        for command in (*EXISTING, *CREATING):
            with self.subTest(command=command):
                self.assertRefused(self.evo(*self.arguments(command, other)))

    def test_h2_damaged_page(self) -> None:
        self.begin()
        with closing(sqlite3.connect(self.db)) as db:
            (size,) = db.execute("PRAGMA page_size").fetchone()
            # Every command reads the table of runs; page 1 and the header stay whole.
            (page,) = db.execute("SELECT rootpage FROM sqlite_master WHERE name='runs'").fetchone()
        content = bytearray(self.db.read_bytes())
        content[size * (page - 1) : size * page] = b"\xa5" * size
        for command in (*EXISTING, *CREATING):
            with self.subTest(command=command):
                damaged = self.dir / f"{command}.db"
                damaged.write_bytes(content)
                result = self.evo(*self.arguments(command, damaged))
                self.assertRecorded(result, damaged, command, "DatabaseError", "SQLITE_CORRUPT")

    def test_h2_stored_text_that_is_not_utf8(self) -> None:
        self.begin()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE runs SET state_hash = CAST(x'ff' AS TEXT)")
            db.commit()
        with self.assertRaises(sqlite3.OperationalError) as raised, self.open() as controller:
            controller.status("r")
        self.assertFalse(hasattr(raised.exception, "sqlite_errorcode"))
        for command in EXISTING:  # an error without a code is never recorded
            with self.subTest(command=command):
                self.assertRefused(self.evo(*self.arguments(command, self.db)))

    def test_h22_unreadable_content_after_opening(self) -> None:
        self.begin()
        with mock.patch.object(Controller, "_load_control", side_effect=coded("SQLITE_CORRUPT")):
            for command in (*EXISTING, *CREATING):
                with self.subTest(command=command):
                    path = self.db if command in EXISTING else self.dir / f"{command}.db"
                    result = self.evo(*self.arguments(command, path))
                    self.assertRecorded(result, path, command, "OperationalError", "SQLITE_CORRUPT")

    def test_h3_folder_of_the_database_is_absent(self) -> None:
        for command in CREATING:
            with self.subTest(command=command):
                result = self.evo(*self.arguments(command, self.dir / "no" / "lab.db"))
                self.assertOnlyInStderr(result, "SQLITE_CANTOPEN")
        self.assertEqual(list(self.dir.iterdir()), [])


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


if __name__ == "__main__":
    unittest.main()
