"""State-machine exploration; failures are shrunk by Hypothesis."""

from copy import deepcopy
from pathlib import Path
import json
from hypothesis import settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, rule, invariant
from evo.domain import initial_state, step, validate_state
from reference_oracle import Oracle

SCENARIO = json.loads((Path(__file__).resolve().parents[1] / "fixtures/p0.json").read_text())
ACTORS = st.sampled_from([*SCENARIO["actors"], "INVALID"])
ITEMS = st.sampled_from([*SCENARIO["items"], "INVALID"])


class WorldMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.state = initial_state(SCENARIO)
        self.oracle = Oracle(SCENARIO)

    def perform(self, actor, action):
        snapshot = deepcopy(self.state)
        expected = self.oracle.act(actor, action)
        updated, event = step(self.state, actor, action)
        assert self.state == snapshot
        assert event["accepted"] is expected
        if not expected:
            assert updated == snapshot
        self.state = updated

    @rule(actor=ACTORS, x=st.integers(-1, 3), y=st.integers(-1, 2))
    def move(self, actor, x, y):
        self.perform(actor, {"type": "MOVE", "x": x, "y": y})

    @rule(actor=ACTORS, kind=st.sampled_from(["PICK", "DROP", "INSPECT"]), item=ITEMS)
    def inventory(self, actor, kind, item):
        self.perform(actor, {"type": kind, "item_id": item})

    @rule(actor=ACTORS, recipient=ACTORS, item=ITEMS)
    def handoff(self, actor, recipient, item):
        self.perform(actor, {"type": "HANDOFF", "item_id": item, "recipient_id": recipient})

    @rule(actor=ACTORS, ids=st.lists(ITEMS, min_size=0, max_size=4))
    def deliver(self, actor, ids):
        self.perform(actor, {"type": "DELIVER", "task_id": "T01", "item_ids": ids})

    @rule(actor=ACTORS, action=st.sampled_from([None, [], {}, {"type": "WAIT"}, {"type": []}]))
    def arbitrary(self, actor, action):
        self.perform(actor, action)

    @invariant()
    def equivalent(self):
        validate_state(self.state)
        assert self.state == self.oracle.snapshot()


TestWorldMachine = WorldMachine.TestCase
TestWorldMachine.settings = settings(
    max_examples=100, stateful_step_count=30, deadline=None, derandomize=True
)
