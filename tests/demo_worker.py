"""The real `demo` or `control start`, stopped at an exact point between two events.

Usage: demo_worker.py DB ACTION AFTER -- ARGS...
ARGS are the arguments of `python -m evo`. After AFTER events were confirmed,
and outside any transaction, ACTION happens:

  die            the process dies abruptly, as in control_worker.py
  pause, cancel  the operator command runs in a process of its own
  pause-resume   pause, then resume; the new runner takes the run to its end
  supersede      pause, then a resume that stays waiting for its first turn

With AFTER 0 it happens right after the run was created.
"""

from __future__ import annotations

import atexit
import subprocess
import sys

import control_worker
from evo.__main__ import main as cli
from evo.control import Controller

waiting: list = []


def operator(database: str, run_id: str, command: str) -> None:
    subprocess.run(
        [sys.executable, "-m", "evo", "control", command, database, run_id],
        check=True,
        capture_output=True,
        timeout=60,
    )


def stop_waiting() -> None:
    for process in waiting:
        process.kill()
        process.communicate(timeout=60)


def act(database: str, run_id: str, action: str) -> None:
    if action == "die":
        control_worker.die()
    elif action in ("pause", "cancel"):
        operator(database, run_id, action)
    elif action == "pause-resume":
        operator(database, run_id, "pause")
        operator(database, run_id, "resume")
    else:
        operator(database, run_id, "pause")
        runner = subprocess.Popen(
            [sys.executable, "-m", "evo", "control", "resume", database, run_id, "--step"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        waiting.append(runner)
        atexit.register(stop_waiting)
        assert runner.stdout is not None
        runner.stdout.readline()  # the resume is committed once it awaits a turn


def main() -> int:
    database, action, after = sys.argv[1], sys.argv[2], int(sys.argv[3])
    arguments = sys.argv[sys.argv.index("--") + 1 :]
    real_start, real_advance = Controller.start, Controller.advance
    confirmed = 0

    def start(controller, run_id, *args, **kwargs):
        claim = real_start(controller, run_id, *args, **kwargs)
        if after == 0:
            act(database, run_id, action)
        return claim

    def advance(controller, run_id, epoch):
        nonlocal confirmed
        event, status = real_advance(controller, run_id, epoch)
        if event is not None:
            confirmed += 1
            if confirmed == after:
                act(database, run_id, action)
        return event, status

    Controller.start, Controller.advance = start, advance
    sys.argv = ["evo", *arguments]
    return cli()


if __name__ == "__main__":
    raise SystemExit(main())
