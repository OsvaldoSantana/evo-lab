"""G01-C03: random operator commands against a deliberately simple model."""

import json
from pathlib import Path

from hypothesis import settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule

from evo.control import Controller
from evo.scheduler import run_scripted
from open_files import GuardedFolder

ROOT = Path(__file__).resolve().parents[1]
SCENARIO = json.loads((ROOT / "fixtures/p0.json").read_text())
PLANS = json.loads((ROOT / "fixtures/p0_plans.json").read_text())


class ControlMachine(RuleBasedStateMachine):
    """The model is the contract's transition table plus three integers."""

    def __init__(self):
        super().__init__()
        self.folder = GuardedFolder()
        self.path = self.folder.path / "lab.db"
        self.controller = Controller(self.path, create=True)
        self.status, self.epoch, self.position = "running", 1, 0

    @initialize(seed=st.integers(-5, 50), rounds=st.sampled_from([1, 2, 12]))
    def start(self, seed, rounds):
        self.reference = run_scripted(SCENARIO, PLANS, seed, rounds)
        self.controller.start("r", SCENARIO, PLANS, seed, rounds)

    def command(self, name, allowed, target):
        if self.status in allowed:
            answer = getattr(self.controller, name)("r")
            assert answer.get("changed", True) is (self.status != target)
            self.status = target
            return True
        try:
            getattr(self.controller, name)("r")
        except ValueError:
            return False
        raise AssertionError(f"{name} accepted while {self.status}")

    @rule()
    def pause(self):
        self.command("pause", {"running", "paused"}, "paused")

    @rule()
    def resume(self):
        if self.command("resume", {"paused"}, "running"):
            self.epoch += 1

    @precondition(lambda self: self.position % 7 == 6)  # rare enough to explore long runs
    @rule()
    def cancel(self):
        self.command("cancel", {"running", "paused", "cancelled"}, "cancelled")

    @rule(count=st.integers(1, 6), stale=st.integers(0, 2))
    def opportunities(self, count, stale):
        for _ in range(count):
            event, status = self.controller.advance("r", self.epoch - stale)
            if self.status != "running" or stale:
                assert event is None
            else:
                assert event == self.reference["events"][self.position]
                self.position += 1
                if self.position == len(self.reference["events"]):
                    self.status = self.reference["stop_reason"]
            assert status == self.status

    @rule()
    def reopen(self):
        self.controller.close()
        self.controller = Controller(self.path)

    @invariant()
    def persisted_prefix_matches(self):
        if not hasattr(self, "reference"):
            return
        state = self.controller.status("r")
        assert (state["status"], state["epoch"], state["position"]) == (
            self.status,
            self.epoch,
            self.position,
        )
        assert self.controller.load("r")["events"] == self.reference["events"][: self.position]

    def teardown(self):
        self.controller.close()
        self.folder.close()


TestControlMachine = ControlMachine.TestCase
TestControlMachine.settings = settings(
    max_examples=40, stateful_step_count=20, deadline=None, derandomize=True
)
