import json
import tempfile
import unittest
from pathlib import Path

import evo_metrics as m

HERE = Path(__file__).parent


def ev(n, ts, kind, item="PR-1", role="executor", **kw):
    return {
        "id": f"E{n}",
        "ts": f"2026-01-01T{ts}:00Z",
        "ts_precision": "api",
        "type": kind,
        "item": item,
        "role": role,
        "source": "fixture",
        **kw,
    }


FLOW = [
    ev(1, "00:00", "released", role="gestor"),
    ev(2, "00:10", "started"),
    ev(3, "01:00", "delivered", sha="aaaaaaa"),
    ev(4, "01:30", "verdict", role="juiz", sha="aaaaaaa", result="HOLD"),
    ev(5, "02:00", "delivered", sha="bbbbbbb"),
    ev(6, "02:20", "verdict", role="juiz", sha="bbbbbbb", result="READY"),
    ev(7, "02:30", "merged", role="gestor", sha="ccccccc", head="bbbbbbb"),
]


def errors(events):
    return m.check_schema(events) + m.check_duplicates(events) + m.check_transitions(events)


class Schema(unittest.TestCase):
    def test_valid_flow(self):
        self.assertEqual(errors(FLOW), [])

    def test_rejections(self):
        for change in (
            {"extra": 1},
            {"ts": "2026-01-01T00:00:00-03:00"},
            {"type": "x"},
            {"sha": "a" * 40},
            {"source": "a@b.co"},
            {"source": "session_abc"},
            {"findings": {"medio": -1}},
            {"findings": {"medio": True}},
        ):
            with self.subTest(change=change):
                self.assertTrue(m.check_schema([{**FLOW[2], **change}]))
        self.assertTrue(m.check_schema([{k: v for k, v in FLOW[0].items() if k != "source"}]))


class GateRun(unittest.TestCase):
    def test_fields(self):
        run = ev(
            9,
            "03:00",
            "gate_run",
            role="executor",
            sha="bbbbbbb",
            result="PASS",
            gate="release",
            exit_code=0,
            contexto="autor",
            inputs="1234abc",
            start="2026-01-01T02:58:00Z",
        )
        self.assertEqual(m.check_schema([run]), [])
        self.assertEqual(m.check_schema([{**run, "start": None, "inputs": None}]), [])
        for change in (
            {"gate": None},
            {"exit_code": 1},
            {"exit_code": True},
            {"contexto": "x"},
            {"inputs": "a" * 64},
            {"start": "2026-01-01T04:00:00Z"},
        ):
            with self.subTest(change=change):
                self.assertTrue(m.check_schema([{**run, **change}]))


class Duplicates(unittest.TestCase):
    def test_same_id_and_same_fact(self):
        self.assertTrue(m.check_duplicates(FLOW + [FLOW[0]]))
        self.assertTrue(m.check_duplicates(FLOW + [{**FLOW[0], "id": "E99"}]))

    def test_correction_supersedes(self):
        fix = {**FLOW[6], "id": "E8", "ts": "2026-01-01T02:40:00Z", "corrects": "E7"}
        self.assertEqual(errors(FLOW + [fix]), [])
        self.assertEqual(m.metrics(FLOW + [fix])["prs"]["PR-1"]["lead_start_merge"], 150)
        self.assertTrue(m.check_duplicates([{**fix, "corrects": "nada"}]))


class Transitions(unittest.TestCase):
    def test_invalid(self):
        cases = {
            "merge sem READY": FLOW[:5] + [FLOW[6]],
            "merge de outro head": FLOW[:6] + [{**FLOW[6], "head": "aaaaaaa"}],
            "HOLD depois de READY": FLOW[:6]
            + [ev(8, "02:25", "verdict", role="qa_externo", sha="bbbbbbb", result="HOLD"), FLOW[6]],
            "veredito sem entrega": FLOW[:2] + [FLOW[3]],
            "entrega sem início": [FLOW[2]],
            "entrega após merge": FLOW + [ev(8, "03:00", "delivered", sha="ddddddd")],
            "aceite de PR": FLOW + [ev(8, "03:00", "acceptance", result="PASS")],
            "reabertura sem aceite": [ev(8, "03:00", "reopened", item="PKG-D00")],
            "desbloqueio solto": [ev(8, "03:00", "unblocked")],
        }
        for name, events in cases.items():
            with self.subTest(name):
                self.assertTrue(m.check_transitions(events))

    def test_ops_item_without_commit(self):
        rows = [ev(1, "00:10", "started", item="OPS-X"), ev(2, "00:20", "delivered", item="OPS-X")]
        for result in ("PASS", "HOLD"):
            verdict = ev(3, "00:30", "verdict", item="OPS-X", role="gestor", result=result)
            self.assertEqual(errors(rows + [verdict]), [])
        self.assertEqual(errors(rows), [])
        self.assertTrue(errors([{**rows[0], "item": "PR-1"}, {**rows[1], "item": "PR-1"}]))
        self.assertEqual(m.metrics(rows)["merged"], 0)

    def test_append_only(self):
        self.assertEqual(m.check_append_only("a\n", "a\nb\n"), [])
        self.assertTrue(m.check_append_only("a\n", "A\nb\n"))


class Metrics(unittest.TestCase):
    def test_hand_computed(self):
        got = m.metrics(FLOW)
        pr = got["prs"]["PR-1"]
        self.assertEqual((pr["lead_start_merge"], pr["lead_release_merge"]), (140, 150))
        self.assertEqual((pr["deliveries"], pr["holds"], pr["first_pass"]), (2, 1, False))
        self.assertEqual((pr["review_waits"], pr["ready_to_merge"]), ([30, 20], 10))
        self.assertEqual((got["accepted"], got["reopen"], got["first_pass"]), ([], (0, 0), (0, 1)))

    def test_merge_is_not_acceptance(self):
        self.assertEqual(m.metrics(FLOW)["accepted"], [])
        acc = ev(8, "03:00", "acceptance", item="PKG-D00", role="juiz", result="PASS")
        back = ev(9, "04:00", "reopened", item="PKG-D00", role="gestor")
        self.assertEqual(m.metrics(FLOW + [acc])["accepted"], ["PKG-D00"])
        self.assertEqual(m.metrics(FLOW + [acc, back])["reopen"], (1, 1))

    def test_percentile_is_observed_value(self):
        self.assertEqual(m.percentile([10, 20, 30], 0.5), 20)
        self.assertEqual(m.percentile([10, 20, 30], 0.9), 30)
        self.assertIsNone(m.percentile([], 0.5))

    def test_usage_latest_snapshot_and_monotonic(self):
        row = {k: None for k in m.USAGE_KEYS}
        row.update(
            alias="X",
            observed_at="2026-01-01T00:00:00Z",
            category="execucao",
            input=1,
            output=2,
            cache_read=0,
            cache_write=0,
            cost_usd_platform=1.0,
            source="f",
        )
        later = {
            **row,
            "observed_at": "2026-01-01T01:00:00Z",
            "output": 5,
            "cost_usd_platform": 2.0,
        }
        self.assertEqual(m.check_usage([row, later]), [])
        self.assertEqual(m.usage_totals([row, later], "category")["execucao"]["usd"], 2.0)
        self.assertTrue(m.check_usage([later, row]))
        self.assertTrue(m.check_usage([row, {**later, "output": 1}]))


class RealBaseline(unittest.TestCase):
    def test_files_validate_and_report_is_reproducible(self):
        private = HERE / "uso.jsonl"  # só existe fora do repositório
        events = m.load(HERE / "eventos.jsonl")
        usage = m.load(private) if private.exists() else []
        self.assertEqual(errors(events) + m.check_usage(usage), [])
        self.assertEqual(
            m.render(events, usage), (HERE / "LINHA_DE_BASE.md").read_text(encoding="utf-8")
        )

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "bad.jsonl"
            bad.write_text(json.dumps(FLOW[6]) + "\n", encoding="utf-8")
            self.assertEqual(m.main(["check", str(bad)]), 2)
            self.assertEqual(m.main(["check", str(HERE / "eventos.jsonl")]), 0)


if __name__ == "__main__":
    unittest.main()
