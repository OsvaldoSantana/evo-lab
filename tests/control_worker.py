"""Disposable operator process that dies by SIGKILL at one exact persistence point.

Faults are injected from the outside with TEMP triggers on this process's own
connection, so production code carries no test hook.
Usage: control_worker.py DB RUN_ID ACTION POINT SKIP [spill]
"""

import json
import os
from pathlib import Path
import signal
import sys

from evo.control import Controller

TRAPS = {
    "control": "AFTER UPDATE ON main.controls",
    "event": "AFTER INSERT ON main.events",
    "state": "AFTER UPDATE ON main.runs",
    "start-run": "AFTER INSERT ON main.runs",
    "start-control": "AFTER INSERT ON main.controls",
}


def die(*_: object) -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def main() -> None:
    database, run_id, action, point, skip, *extra = sys.argv[1:]
    controller = Controller(database, create=action == "start")
    connection = controller._conn

    def arm() -> None:
        if point in TRAPS:
            connection.create_function("evo_die", 0, die)
            connection.execute(
                f"CREATE TEMP TRIGGER trap {TRAPS[point]} BEGIN SELECT evo_die(); END"
            )

    if action == "advance":
        claim = controller.resume(run_id)
        for _ in range(int(skip)):
            controller.advance(run_id, claim["epoch"])
        if extra == ["spill"]:
            connection.execute("PRAGMA cache_size=1")
        arm()
        if point == "before":
            die()
        controller.advance(run_id, claim["epoch"])
    elif action == "start":
        arm()
        fixtures = Path(__file__).resolve().parents[1] / "fixtures"
        controller.start(
            run_id,
            json.loads((fixtures / "p0.json").read_text()),
            json.loads((fixtures / "p0_plans.json").read_text()),
        )
    else:
        arm()
        getattr(controller, action)(run_id)
    die()  # point "after": committed, but the operator never got the answer


if __name__ == "__main__":
    main()
