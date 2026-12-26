"""Record of an I/O failure that outlives the process (contracts/CONTROL_G01.md section 12).

Diagnosis only: no operation reads it. This module also guards the two output
channels, so that a broken one ends in the documented exit code.
"""

from __future__ import annotations

from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Iterator

SUFFIX = ".incidents.jsonl"
# Primary codes that are refusals; CANTOPEN depends on the path and any other is a failure.
_REFUSED = {
    sqlite3.SQLITE_CORRUPT,
    sqlite3.SQLITE_NOTADB,
    sqlite3.SQLITE_CONSTRAINT,
    sqlite3.SQLITE_ERROR,
}
_KIND, _FOLDER, _REGULAR = 0o170000, 0o040000, 0o100000  # of st_mode
_WINDOWS_LOOP = 1921  # ERROR_CANT_RESOLVE_FILENAME


@contextmanager
def io_step() -> Iterator[None]:
    """An OSError in here is an I/O failure; elsewhere it is unreadable input."""
    try:
        yield
    except OSError as exc:
        # Only opening an output that already exists raises this one: a refusal.
        exc.io_failure = not isinstance(exc, FileExistsError)  # type: ignore[attr-defined]
        raise


def emit(text: str) -> None:
    with io_step():
        print(text, flush=True)


def check_names(*paths: Path | None) -> None:
    """Refuse a database or output that could be taken for a record of incidents."""
    for path in (path for path in paths if path is not None):
        for name in (os.fspath(path), os.path.realpath(path)):
            if name.lower().endswith(SUFFIX):
                raise ValueError(f"names ending in {SUFFIX} are reserved")


def _is_loop(exc: OSError) -> bool:
    return exc.errno == errno.ELOOP or getattr(exc, "winerror", None) == _WINDOWS_LOOP


def _kind(path: Path) -> int | None:
    """File type, or None if nothing is there; any other error is raised."""
    try:
        return os.stat(path).st_mode & _KIND
    except OSError as exc:
        if exc.errno in (errno.ENOENT, errno.ENOTDIR):
            return None
        raise


def require_present(database: Path) -> None:
    """Before a reopening that would create another database in its place."""
    with io_step():
        try:
            missing = _kind(database) is None
        except OSError as exc:
            if not _is_loop(exc):
                raise
            missing = False  # opening it is refused
        if missing:
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), os.fspath(database))


def _is_failure(exc: BaseException, database: Path, creates: bool) -> bool:
    source = exc if hasattr(exc, "sqlite_errorcode") else exc.__cause__
    code = getattr(source, "sqlite_errorcode", None)
    if code is None:
        return getattr(exc, "io_failure", False)
    if code & 0xFF != sqlite3.SQLITE_CANTOPEN:
        return code & 0xFF not in _REFUSED
    try:
        kind = _kind(database)
    except OSError as error:
        return not _is_loop(error)
    return kind != _FOLDER if creates else kind == _REGULAR


def record(exc: BaseException, database: Path, run_id: str, command: str) -> str | None:
    """Append the failure beside the database; returns its line, or None for a refusal."""
    if not _is_failure(exc, database, command in ("start", "demo")):
        return None
    names = [getattr(source, "sqlite_errorname", None) for source in (exc, exc.__cause__)]
    entry = {
        "event": "io_failure",
        "run_id": run_id,
        "command": command,
        "error": type(exc).__name__,
        "code": names[0] or names[1] or errno.errorcode.get(getattr(exc, "errno", None) or 0),
        "recorded": True,
    }
    try:
        with open(os.fspath(database) + SUFFIX, "a+b", buffering=0) as file:
            end = file.seek(0, os.SEEK_END)
            file.seek(max(end - 1, 0))
            cut = b"\n" if file.read(1) not in (b"", b"\n") else b""
            line = cut + json.dumps(entry).encode("ascii") + b"\n"
            # One unbuffered write, so that simultaneous failures do not mix.
            entry["recorded"] = file.write(line) == len(line)
    except (OSError, ValueError):
        entry["recorded"] = False
    return json.dumps(entry)


def finish(code: int, *lines: str) -> int:
    """Write the last lines to stderr and flush both channels: the only way out.

    A channel that fails is dropped; otherwise the interpreter would try it again
    at exit and replace the code by 120. An absent stderr never falls back to stdout.
    """
    for name, text in (("stdout", ""), ("stderr", "".join(f"{line}\n" for line in lines))):
        channel = getattr(sys, name)
        try:
            if channel is not None:
                if text:  # even an empty write fails on an unbuffered full device
                    channel.write(text)
                channel.flush()
        except (OSError, ValueError):
            setattr(sys, name, None)
            code = 2
    return code
