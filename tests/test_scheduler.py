import json
from copy import deepcopy
from pathlib import Path
import unittest
from evo.scheduler import replay, run_scripted

ROOT = Path(__file__).resolve().parents[1]
S = json.loads((ROOT / "fixtures/p0.json").read_text())
P = json.loads((ROOT / "fixtures/p0_plans.json").read_text())


class SchedulerTests(unittest.TestCase):
    def test_seeded_runs(self):
        for seed in range(20):
            first = run_scripted(S, P, seed)
            self.assertEqual(first, run_scripted(S, P, seed))
            self.assertEqual(first["stop_reason"], "complete")
            self.assertEqual(first["final_state"]["score"], 1)
            self.assertEqual(replay(first), first["final_state"])
            keys = [(e["round"], e["actor_id"]) for e in first["events"]]
            self.assertEqual(len(keys), len(set(keys)))

    def test_cancel_and_limit(self):
        for count in (0, 1, 4, 10):
            run = run_scripted(S, P, 7, stop_after=count)
            self.assertEqual(len(run["events"]), count)
            self.assertEqual(run["stop_reason"], "cancelled")
            self.assertEqual(replay(run), run["final_state"])
        run = run_scripted(S, {}, 7, max_rounds=2)
        self.assertEqual(len(run["events"]), 8)
        self.assertEqual(run["stop_reason"], "limit")
        replay(run)

    def test_tampering(self):
        baseline = run_scripted(S, P)
        for path, value in (
            ("state_hash", "bad"),
            ("actor_id", "A999"),
            ("seq", 99),
            ("action", {"type": "WAIT"}),
        ):
            altered = deepcopy(baseline)
            # First event is a non-WAIT proposal at round one.
            altered["events"][0][path] = value
            with self.assertRaises(ValueError):
                replay(altered)
        altered = deepcopy(baseline)
        altered["events"].pop()
        with self.assertRaises(ValueError):
            replay(altered)

    def test_replay_preserves_json_types(self):
        baseline = run_scripted(S, P)
        for kind in ("score", "coordinate", "event_bool"):
            changed = deepcopy(baseline)
            if kind == "score":
                changed["final_state"]["score"] = True
            elif kind == "coordinate":
                changed["final_state"]["actors"]["A01"][0] = 1.0
            else:
                changed["events"][0]["result"]["accepted"] = int(
                    changed["events"][0]["result"]["accepted"]
                )
            with self.assertRaises(ValueError):
                replay(changed)

    def test_non_json_input_rejected(self):
        with self.assertRaises(ValueError):
            run_scripted(S, {"A01": [{"type": "MOVE", "x": float("nan"), "y": 0}]})
        with self.assertRaises(ValueError):
            run_scripted(S, {"A01": [{"type": "MOVE", "x": (1,), "y": 0}]})
        run = run_scripted(S, {"A01": [{"type": "MOVE", "x": False, "y": 0}]}, stop_after=4)
        ev = next(e for e in run["events"] if e["actor_id"] == "A01")
        ev["action"]["x"] = float("nan")
        with self.assertRaises(ValueError):
            replay(run)

    def test_invalid_configuration(self):
        for kwargs in ({"seed": True}, {"max_rounds": 0}, {"stop_after": -1}):
            with self.assertRaises(ValueError):
                run_scripted(S, P, **kwargs)
        with self.assertRaises(ValueError):
            run_scripted(S, {"bad": []})


if __name__ == "__main__":
    unittest.main()
