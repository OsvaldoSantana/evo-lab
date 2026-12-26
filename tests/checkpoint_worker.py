"""control_worker.py with one more persistence point: the checkpoint insert.

Usage: checkpoint_worker.py DB RUN_ID ACTION POINT SKIP
The points of control_worker.py still apply; "checkpoint" dies right after the
row of the closed round is written and before the commit.
"""

import control_worker

control_worker.TRAPS["checkpoint"] = "AFTER INSERT ON main.checkpoints"

if __name__ == "__main__":
    control_worker.main()
