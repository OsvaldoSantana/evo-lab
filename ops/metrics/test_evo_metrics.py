import contextlib
import io
import json
import os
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
    """Devolve o código e, no report, o texto gravado."""
    with tempfile.TemporaryDirectory() as folder:
        path, target = Path(folder) / "e.jsonl", Path(folder) / "r.md"
        path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
        argv = [command, str(path)] + (["--out", str(target)] if command == "report" else [])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = m.main(argv)
        return code, target.read_text(encoding="utf-8") if target.exists() else ""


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


def cli(files, argv, setup=None):
    """Roda o CLI numa pasta temporária; devolve o código e o que ficou nela."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name, text in files.items():
            (root / name).write_bytes(text.encode("utf-8"))
        if setup:
            setup(root)
        argv = [str(root / a[1:]) if a.startswith("@") else a for a in argv]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                code = m.main(argv)
            except SystemExit as stop:
                code = stop.code
        left = {p.name: p.read_bytes().decode("utf-8") for p in root.iterdir() if p.is_file()}
        return code, left


def lines(events):
    return "".join(json.dumps(e) + "\n" for e in events)


class IntegrityQA013B(unittest.TestCase):
    def test_correction_cannot_duplicate_an_effective_fact(self):
        one = ev(8, "02:40", "escaped_defect", item="PR-1", role="gestor", motivo="x")
        two = ev(9, "02:50", "escaped_defect", item="PR-1", role="gestor", motivo="y")
        copy = {**one, "id": "E10", "corrects": "E9"}
        self.assertEqual(errors(FLOW + [one, two]), [])
        self.assertTrue(errors(FLOW + [one, two, copy]))
        other = {**two, "id": "E10", "corrects": "E9", "motivo": "z"}
        chain = {**copy, "id": "E11", "corrects": "E10"}
        self.assertEqual(errors(FLOW + [one, two, other]), [])
        self.assertTrue(errors(FLOW + [one, two, other, chain]))
        same = {**one, "id": "E10", "corrects": "E8", "source": "outra"}
        self.assertEqual(errors(FLOW + [one, same]), [])

    def test_out_never_destroys_a_file_that_is_not_a_report(self):
        data = lines(FLOW)
        files = {"e.jsonl": data, "base.jsonl": lines(FLOW[:2]), "nota.md": "texto\n"}
        links = {
            "soft": lambda root: (root / "soft").symlink_to(root / "e.jsonl"),
            "hard": lambda root: os.link(root / "e.jsonl", root / "hard"),
        }
        for target in ("e.jsonl", "base.jsonl", "nota.md", "soft", "hard"):
            with self.subTest(target=target):
                argv = ["report", "@e.jsonl", "--base", "@base.jsonl", "--out", "@" + target]
                code, left = cli(files, argv, links.get(target))
                self.assertEqual(code, 2)
                self.assertEqual({k: left[k] for k in files}, files)

    def test_out_creates_and_replaces_a_report_without_leftovers(self):
        files = {"e.jsonl": lines(FLOW), "r.md": m.HEADER + "\nantigo\n"}
        for target in ("r.md", "novo.md"):
            code, left = cli(files, ["report", "@e.jsonl", "--out", "@" + target])
            self.assertEqual(code, 0)
            self.assertTrue(left[target].startswith(m.HEADER))
            self.assertNotIn("antigo", left[target])
            self.assertEqual(set(left), {"e.jsonl", "r.md", target})
        self.assertEqual(cli(files, ["check", "@e.jsonl", "--out", "@novo.md"])[0], 2)

    def test_base_must_be_another_non_empty_file(self):
        files = {"e.jsonl": lines(FLOW), "base.jsonl": lines(FLOW[:2]), "vazia": ""}
        check = ["check", "@e.jsonl", "--base"]
        self.assertEqual(cli(files, check + ["@base.jsonl"])[0], 0)
        for base in ("@vazia", "@e.jsonl", "@inexistente"):
            with self.subTest(base=base):
                self.assertEqual(cli(files, check + [base])[0], 2)

    def test_one_json_object_per_line_without_repeated_keys(self):
        first, second = json.dumps(FLOW[0]), json.dumps(FLOW[1])
        for text in (
            first[:-1] + ', "source": "outra"}\n',
            json.dumps({**FLOW[0], "findings": {}})[:-3] + '{"alto": 1, "alto": 0}}\n',
            first + "\r" + second + "\n",
            first + "\x0c" + second + "\n",
        ):
            with self.subTest(text=text[-40:]):
                self.assertEqual(cli({"e.jsonl": text}, ["check", "@e.jsonl"])[0], 2)

    def test_clock_time_is_not_an_address(self):
        for source in ("registro de 04:35:41", "parecer, 23:59:59."):
            self.assertEqual(m.check_schema([{**FLOW[0], "source": source}]), [])
        for source in ("fe80::12:30:00", "12:30:00:aa:bb:cc:dd:ee", "99:99:99"):
            with self.subTest(source=source):
                self.assertTrue(m.check_schema([{**FLOW[0], "source": source}]))

    def test_canonical_item_and_merge_only_on_pr(self):
        for change in ({"item": "PR-01"}, {"item": "PR-\u0661"}, {"id": "E\u0661"}):
            self.assertTrue(m.check_schema([{**FLOW[0], **change}]))
        self.assertTrue(m.check_schema([{**FLOW[6], "item": "PKG-D00"}]))


class MetricsQA013B(unittest.TestCase):
    def test_lead_time_starts_at_the_first_release(self):
        rows = [
            ev(8, "01:00", "released", item="PKG-D00", role="gestor"),
            ev(9, "02:00", "released", item="PKG-D00", role="gestor"),
            ev(10, "03:00", "acceptance", item="PKG-D00", role="juiz", result="PASS"),
        ]
        self.assertEqual(m.metrics(FLOW + rows)["ready_to_accept"], {"PKG-D00": 120})

    def test_last_ready_before_merge_from_any_role(self):
        ready = ev(8, "02:25", "verdict", role="gestor", sha="bbbbbbb", result="READY")
        self.assertEqual(m.metrics(FLOW + [ready])["prs"]["PR-1"]["ready_to_merge"], 5)

    def test_corrections_are_listed_in_the_report(self):
        fix = {**FLOW[3], "id": "E8", "result": "PASS", "corrects": "E4"}
        self.assertIn("- E8 substitui E4: result", report(FLOW + [fix]))
        self.assertNotIn("## Correções", report(FLOW))

    def test_every_nd_in_the_table_has_a_reason(self):
        text = report([FLOW[1]])
        row = next(line for line in text.splitlines() if line.startswith("| PR-1 |"))
        self.assertEqual(row.count("N/D"), row.count("N/D ("))
        self.assertIn("`sem_merge` = não integrado", text)


class OutputQA013B(unittest.TestCase):
    def test_report_requires_out_and_never_writes_to_stdout(self):
        self.assertEqual(cli({"e.jsonl": lines(FLOW)}, ["report", "@e.jsonl"])[0], 2)

    def test_delivery_without_review_is_not_silently_dropped(self):
        rows = FLOW[:4] + [FLOW[4]]
        text = report(rows)
        self.assertIn("30 min, N/D (sem_revisao)", text)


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
