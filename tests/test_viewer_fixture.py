"""Committed viewer fixtures and preview against the engine. Needs no Node."""

import importlib.util
import json
from pathlib import Path
import re
import unittest

from evo.domain import initial_state, step
from evo.scheduler import run_scripted, state_hash

ROOT = Path(__file__).resolve().parents[1]


def _script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


exporter = _script("export_viewer_fixture")
builder = _script("build_preview")


def read(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


class ViewerFixtureTests(unittest.TestCase):
    def test_committed_files_are_current_exports(self):
        for name in exporter.SPECS:
            with self.subTest(name):
                expected = exporter.encode(exporter.build_fixture(name))
                self.assertEqual(exporter.fixture_path(name).read_bytes(), expected)

    def test_every_state_matches_the_engine(self):
        # Recomputed here from the engine, without using the exporter's loop.
        for name, spec in exporter.SPECS.items():
            with self.subTest(name):
                fixture = read(f"ui/fixtures/{name}.json")
                scenario = read(spec["scenario"])
                run = run_scripted(
                    scenario, read(spec["plans"]), seed=spec["seed"], max_rounds=spec["max_rounds"]
                )
                self.assertEqual(fixture["format"], "evo-viewer-fixture/1")
                self.assertEqual(fixture["final_hash"], run["final_hash"])
                self.assertEqual(fixture["stop_reason"], run["stop_reason"])
                self.assertEqual(len(fixture["events"]), len(run["events"]))
                state = initial_state(scenario)
                self.assertEqual(fixture["initial"]["state"], state)
                rejected = 0
                for seq, (shown, recorded) in enumerate(zip(fixture["events"], run["events"]), 1):
                    state, result = step(state, recorded["actor_id"], recorded["action"])
                    rejected += not result["accepted"]
                    self.assertEqual({k: shown[k] for k in recorded}, recorded)
                    self.assertEqual(shown["state"], state)
                    self.assertEqual(shown["result"], result)
                    self.assertEqual(
                        shown["metrics"],
                        {"score": state["score"], "events": seq, "rejected": rejected},
                    )
                self.assertEqual(state_hash(state), fixture["final_hash"])

    def test_seed_42_is_the_accepted_p0_run(self):
        fixture = read("ui/fixtures/seed42.json")
        self.assertEqual(fixture["seed"], 42)
        self.assertEqual(len(fixture["events"]), 19)
        self.assertEqual(fixture["stop_reason"], "complete")
        self.assertTrue(fixture["final_hash"].startswith("f154d45b1f2227060f91651b0d8596d6"))

    def test_second_fixture_has_refusals(self):
        events = read("ui/fixtures/recusas.json")["events"]
        self.assertGreater(sum(not e["result"]["accepted"] for e in events), 0)


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.html = builder.OUTPUT.read_bytes().decode("utf-8")

    def test_embeds_the_committed_fixtures(self):
        blocks = re.findall(
            r'<script type="application/json" id="evo-data">(.*?)</script>', self.html
        )
        self.assertEqual(len(blocks), 1)
        self.assertEqual(
            json.loads(blocks[0]), [read(f"ui/fixtures/{n}.json") for n in builder.FIXTURES]
        )
        self.assertEqual(set(builder.FIXTURES), set(exporter.SPECS))

    def test_is_self_contained_and_forbids_network(self):
        self.assertIn("default-src 'none'", self.html)
        self.assertIn(builder.BANNER, self.html)
        self.assertNotRegex(self.html, r"<(script|img|iframe|link)[^>]*\s(src|href)=")

    def test_rendering_is_deterministic_and_escapes_the_script(self):
        first = builder.render('var a = "</script><!--";', "body{}")
        self.assertEqual(first, builder.render('var a = "</script><!--";', "body{}"))
        self.assertIn(rb'var a = "<\/script><\!--";', first)


if __name__ == "__main__":
    unittest.main()
