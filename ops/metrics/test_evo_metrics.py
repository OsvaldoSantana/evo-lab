import contextlib
import io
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


def run(events, command="check"):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "e.jsonl"
        path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = m.main([command, str(path)])
        return code, out.getvalue()


def errors(events):
    """Mesma sequência do `check`, pelas funções que o coletor anterior também tinha."""
    found = m.check_schema(events)
    if not found:
        found = m.check_duplicates(events)
    return found or m.check_transitions(events)


def report(events):
    return run(events, "report")[1]


class Flow(unittest.TestCase):
    def test_valid_flow_and_hand_computed(self):
        self.assertEqual(errors(FLOW), [])
        got = m.metrics(FLOW)
        pr = got["prs"]["PR-1"]
        self.assertEqual((pr["lead_start_merge"], pr["lead_release_merge"]), (140, 150))
        self.assertEqual((pr["deliveries"], pr["holds"], pr["first_pass"]), (2, 1, False))
        self.assertEqual((pr["review_waits"], pr["ready_to_merge"]), ([30, 20], 10))
        self.assertEqual((got["accepted"], got["reopen"], got["first_pass"]), ([], (0, 0), (0, 1)))


class MetricsQA01(unittest.TestCase):
    def test_ready_of_the_merged_head_and_waits_per_sha(self):
        rows = [
            FLOW[0],
            FLOW[1],
            ev(3, "01:00", "delivered", sha="aaaaaaa"),
            ev(4, "01:01", "delivered", sha="bbbbbbb"),
            ev(5, "01:02", "verdict", role="juiz", sha="aaaaaaa", result="READY"),
            ev(6, "01:04", "verdict", role="juiz", sha="bbbbbbb", result="READY"),
            ev(7, "01:05", "merged", role="gestor", sha="ccccccc", head="aaaaaaa"),
        ]
        self.assertEqual(errors(rows), [])
        pr = m.metrics(rows)["prs"]["PR-1"]
        self.assertEqual((pr["ready_to_merge"], pr["review_waits"]), (3, [2, 3]))

    def test_accepted_package_never_reports_none(self):
        accept = ev(8, "03:00", "acceptance", item="PKG-D00", role="juiz", result="PASS")
        text = report(FLOW + [accept])
        self.assertNotIn("nenhum pacote aceito)\n- Pacotes", text)
        self.assertIn("falta o instante Ready", text)
        self.assertIn("taxa N/D (janela menor que 1 dia)", text)
        ready = ev(9, "01:00", "released", item="PKG-D00", role="gestor")
        self.assertEqual(m.metrics(FLOW + [ready, accept])["ready_to_accept"], {"PKG-D00": 120})

    def test_open_and_closed_blocks(self):
        rows = [
            ev(8, "02:40", "blocked", item="OPS-X", role="gestor", motivo="a"),
            ev(9, "02:50", "blocked", item="OPS-X", role="gestor", motivo="b"),
            ev(10, "03:00", "unblocked", item="OPS-X", role="gestor", motivo="a"),
        ]
        self.assertEqual(
            m.metrics(FLOW + rows)["blocks"]["OPS-X"], [("a", 20, False), ("b", 10, True)]
        )
        self.assertIn("aberto há 10 min", report(FLOW + rows))
        wrong = [{**rows[2], "motivo": "c"}]
        self.assertTrue(errors(FLOW + rows[:2] + wrong))

    def test_manager_verdict_is_not_review(self):
        rows = FLOW[:3] + [ev(8, "01:05", "verdict", role="gestor", sha="aaaaaaa", result="HOLD")]
        self.assertEqual(m.metrics(rows)["prs"]["PR-1"]["review_waits"], [])


class ContractQA02(unittest.TestCase):
    def test_wrong_types_exit_2_without_traceback(self):
        changes = (
            {"findings": []},
            {"type": []},
            {"role": {}},
            {"result": []},
            {"id": []},
            {"id": None},
            {"ts": 1},
            {"gate": {}},
            {"source": None},
            {"source": []},
            {"motivo": {}},
            {"sha": 1},
            {"item": ["PR-1"]},
            {"exit_code": True},
            {"corrects": []},
            {"family": "x"},
            {"effort": "max"},
            {"extra": 1},
        )
        for change in changes:
            with self.subTest(change=change):
                self.assertEqual(run([{**FLOW[3], **change}])[0], 2)

    def test_timestamps(self):
        for ts in (
            "2026-01-01T04:00:00+04:00Z",
            "2026-01-01Z",
            "2026-01-01T04:00:00.000Z",
            "2026-01-01T04:00:00-03:00",
            "2026-13-01T00:00:00Z",
        ):
            with self.subTest(ts=ts):
                self.assertTrue(m.check_schema([{**FLOW[0], "ts": ts}]))

    def test_duplicates_and_correction_chain(self):
        self.assertTrue(errors(FLOW + [FLOW[0]]))
        self.assertTrue(errors(FLOW + [{**FLOW[0], "id": "E99"}]))
        fix = {**FLOW[6], "id": "E8", "ts": "2026-01-01T02:40:00Z", "corrects": "E7"}
        self.assertEqual(errors(FLOW + [fix]), [])
        self.assertEqual(m.metrics(FLOW + [fix])["prs"]["PR-1"]["lead_start_merge"], 150)
        second = {**fix, "id": "E9", "ts": "2026-01-01T02:50:00Z"}
        self.assertTrue(errors(FLOW + [fix, second]))
        self.assertEqual(errors(FLOW + [fix, {**second, "corrects": "E8"}]), [])
        self.assertTrue(errors(FLOW + [{**fix, "corrects": "E999"}]))

    def test_invalid_transitions(self):
        hold = ev(8, "02:25", "verdict", role="qa_externo", sha="bbbbbbb", result="HOLD")
        cases = (
            FLOW[:5] + [FLOW[6]],
            FLOW[:6] + [{**FLOW[6], "head": "aaaaaaa"}],
            FLOW[:6] + [hold, FLOW[6]],
            FLOW[:2] + [FLOW[3]],
            [FLOW[2]],
            FLOW + [ev(8, "03:00", "delivered", sha="ddddddd")],
            FLOW + [ev(8, "03:00", "acceptance", result="PASS")],
            [ev(8, "03:00", "reopened", item="PKG-D00")],
        )
        for events in cases:
            self.assertTrue(errors(events))

    def test_append_only(self):
        self.assertEqual(m.check_append_only("a\n", "a\nb\n"), [])
        self.assertTrue(m.check_append_only("a\n", "A\nb\n"))
        self.assertTrue(m.check_append_only("a", "ab\n"))


class NoUsageQA03(unittest.TestCase):
    def test_collector_has_no_usage_or_cost(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            m.main(["check", "x", "--uso", "y"])
        for key in ("cost_usd_platform", "input", "output", "cache_read", "tokens"):
            self.assertTrue(m.check_schema([{**FLOW[0], key: 1}]))


class PublicationQA04(unittest.TestCase):
    def test_forbidden_text(self):
        values = (
            "a@b.co",
            "session_abc",
            "ghp_0123456789abcdef",
            "sk-abcdefgh12345",
            "2001:db8::1",
            "fe80::1",
            "10.0.0.1",
            "/home/fulano/x",
            "C:\\Users\\x",
            "[x](https://exemplo.test)",
            "a" * 40,
            "x\ny",
        )
        for value in values:
            for key in ("source", "motivo", "model"):
                with self.subTest(value=value, key=key):
                    self.assertTrue(m.check_schema([{**FLOW[0], key: value}]))


class RealBaseline(unittest.TestCase):
    def test_events_validate_and_report_is_reproducible(self):
        events = m.load(HERE / "eventos.jsonl")
        self.assertEqual(errors(events), [])
        self.assertEqual(report(events), (HERE / "LINHA_DE_BASE.md").read_text(encoding="utf-8"))

    def test_repository_folder_has_no_private_file(self):
        if (HERE / "README.md").exists():  # só a pasta do repositório tem README
            self.assertEqual([p.name for p in HERE.iterdir() if p.name.startswith("uso")], [])


if __name__ == "__main__":
    unittest.main()
