"""G01 operator control: observable behaviour from contracts/CONTROL_G01.md."""

from __future__ import annotations

import ast
from contextlib import closing
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import unittest

from control_worker import KILLED
from evo.control import Controller
from evo.domain import step
from evo.ledger import Ledger
from evo.scheduler import replay, run_scripted
from open_files import guarded_folder

ROOT = Path(__file__).resolve().parents[1]
S = json.loads((ROOT / "fixtures/p0.json").read_text())
P = json.loads((ROOT / "fixtures/p0_plans.json").read_text())
SEED_42_HASH = "f154d45b1f2227060f91651b0d8596d6e54bb0e0d4a76ac7e2f6084a1f3dd25d"
STATUS_KEYS = {
    "contract",
    "run_id",
    "status",
    "final",
    "epoch",
    "position",
    "total",
    "next",
    "score",
    "state_hash",
    "manifest_hash",
}


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def rows(path: Path) -> list:
    """Every persisted record, read without going through the code under test."""
    with closing(sqlite3.connect(path)) as db:
        return [
            db.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
            for table in ("runs", "events", "controls")
        ]


def tamper(path: Path, sql: str, *values: object) -> None:
    with closing(sqlite3.connect(path)) as db:
        assert db.execute(sql, values).rowcount == 1
        db.commit()


def reseal(path: Path) -> None:
    """Recompute control_hash as the contract defines it, independently."""
    with closing(sqlite3.connect(path)) as db:
        run_id, contract, manifest, status, epoch, position, scenario = db.execute(
            "SELECT c.run_id,contract,manifest,status,epoch,position,scenario"
            " FROM controls c JOIN runs r ON r.run_id=c.run_id"
        ).fetchone()
        record = {
            "contract": contract,
            "run_id": run_id,
            "scenario": json.loads(scenario),
            "manifest": json.loads(manifest),
            "status": status,
            "epoch": epoch,
            "position": position,
        }
        digest = hashlib.sha256(canonical(record).encode()).hexdigest()
        db.execute("UPDATE controls SET control_hash=?", (digest,))
        db.commit()


class ControlCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = guarded_folder(self)
        self.db = self.dir / "lab.db"

    def open(self, **kwargs) -> Controller:
        controller = Controller(self.db, **kwargs)
        self.addCleanup(controller.close)
        return controller

    def begin(self, plans=P, seed=42, max_rounds=12, scenario=S) -> dict:
        return self.open(create=True).start("r", scenario, plans, seed, max_rounds)

    def paused_at(self, count: int, **kwargs) -> dict:
        """A run paused by the operator after `count` confirmed opportunities."""
        claim = self.begin(**kwargs)
        controller = self.open()
        for _ in range(count):
            controller.advance("r", claim["epoch"])
        return controller.pause("r")

    def finish(self) -> dict:
        controller = self.open()
        return controller.run(controller.resume("r"))

    def assertSame(self, left: object, right: object) -> None:
        self.assertEqual(canonical(left), canonical(right))  # 1, 1.0 and true all differ

    def cli(self, *args, **kwargs) -> subprocess.CompletedProcess:
        return subprocess.run(self.command(*args), **self.process(kwargs, capture_output=True))

    def spawn(self, *args) -> subprocess.Popen:
        pipes = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        process = subprocess.Popen(self.command(*args), **self.process({"timeout": None}, **pipes))
        self.addCleanup(process.communicate)
        self.addCleanup(process.kill)
        return process

    @staticmethod
    def command(*args) -> list[str]:
        return [sys.executable, "-m", "evo", "control", *map(str, args)]

    @staticmethod
    def process(overrides: dict, **base) -> dict:
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        options = {"cwd": ROOT, "env": env, "text": True, "timeout": 60, **base, **overrides}
        return {key: value for key, value in options.items() if value is not None}

    def worker(self, *args) -> None:
        result = subprocess.run(
            [sys.executable, str(ROOT / "tests/control_worker.py"), str(self.db), "r", *args],
            **self.process({}, capture_output=True),
        )
        self.assertEqual(result.returncode, KILLED, result.stderr)


class PauseWhileRunning(ControlCase):
    """G01-C01."""

    def test_pause_from_another_process_freezes_a_started_runner(self) -> None:
        for confirmed in (0, 1, 4, 6, 18):  # start, mid-round, round boundary, before the end
            with self.subTest(confirmed=confirmed):
                self.db = self.dir / f"live-{confirmed}.db"
                runner = self.spawn("start", self.db, "r", "--step")
                for seq in range(1, confirmed + 1):
                    self.assertEqual(json.loads(runner.stdout.readline()), {"awaiting": seq})
                    runner.stdin.write("\n")
                    runner.stdin.flush()
                    self.assertEqual(json.loads(runner.stdout.readline())["confirmed"], seq)
                # The runner is alive and blocked just before opportunity N+1.
                self.assertEqual(json.loads(runner.stdout.readline()), {"awaiting": confirmed + 1})
                pause = self.cli("pause", self.db, "r")
                self.assertEqual(pause.returncode, 0, pause.stderr)
                answer = json.loads(pause.stdout)
                self.assertEqual(
                    (answer["status"], answer["position"], answer["changed"], answer["final"]),
                    ("paused", confirmed, True, False),
                )
                frozen = rows(self.db)
                self.assertEqual(len(frozen[1]), confirmed)
                # Release the runner: it must notice the pause and write nothing.
                output, error = runner.communicate("\n" * 50, timeout=60)
                self.assertEqual(runner.returncode, 0, error)
                last = json.loads(output)
                self.assertEqual((last["runner"], last["status"]), ("stopped", "paused"))
                self.assertEqual(last["state_hash"], answer["state_hash"])
                self.assertEqual(rows(self.db), frozen)

    def test_pause_is_not_confirmed_inside_an_open_opportunity(self) -> None:
        claim = self.begin()
        runner, operator = self.open(), self.open(lock_timeout=0.05)
        outcome: list = []

        def ask_for_pause() -> None:
            try:
                outcome.append(operator.pause("r"))
            except TimeoutError as exc:
                outcome.append(exc)

        # Runs inside the runner's transaction, after control and event were written.
        runner._conn.create_function("ask_for_pause", 0, ask_for_pause)
        runner._conn.execute(
            "CREATE TEMP TRIGGER ask AFTER INSERT ON main.events BEGIN SELECT ask_for_pause(); END"
        )
        runner.advance("r", claim["epoch"])
        self.assertEqual(len(outcome), 1)
        self.assertIsInstance(outcome[0], TimeoutError)
        self.assertEqual(operator.status("r")["status"], "running")
        # At the stable boundary the same command succeeds and counts the event in flight.
        confirmed = operator.pause("r")
        self.assertEqual((confirmed["status"], confirmed["position"]), ("paused", 1))
        frozen = rows(self.db)
        self.assertEqual(runner.advance("r", claim["epoch"]), (None, "paused"))
        self.assertEqual(rows(self.db), frozen)

    def test_pause_reaches_a_free_running_process(self) -> None:
        plans = self.dir / "idle.json"
        plans.write_text("{}")
        runner = self.spawn("start", self.db, "r", "--plans", plans, "--rounds", 1000)
        self.assertEqual(json.loads(runner.stdout.readline())["confirmed"], 1)
        pause = self.cli("pause", self.db, "r")
        self.assertEqual(pause.returncode, 0, pause.stderr)
        answer = json.loads(pause.stdout)
        frozen = rows(self.db)
        output, error = runner.communicate(timeout=30)
        self.assertEqual(runner.returncode, 0, error)
        lines = [json.loads(line) for line in output.splitlines()]
        self.assertEqual(lines[-1]["runner"], "stopped")
        self.assertGreaterEqual(answer["position"], 1)
        self.assertLess(answer["position"], answer["total"])
        self.assertTrue(all(line["confirmed"] <= answer["position"] for line in lines[:-1]))
        self.assertEqual(len(frozen[1]), answer["position"])
        self.assertEqual(rows(self.db), frozen)

    def test_commit_waits_for_a_reader_instead_of_failing(self) -> None:
        claim = self.begin()
        runner = self.open()
        writing, reading = threading.Event(), threading.Event()

        def reader() -> None:
            with closing(sqlite3.connect(self.db, isolation_level=None)) as db:
                writing.wait(30)
                db.execute("BEGIN")
                db.execute("SELECT * FROM events").fetchall()  # holds a shared lock
                reading.set()
                time.sleep(0.2)  # only needs to outlast an immediate COMMIT attempt

        def handshake() -> None:
            writing.set()
            reading.wait(30)

        runner._conn.create_function("handshake", 0, handshake)
        runner._conn.execute(
            "CREATE TEMP TRIGGER sync AFTER UPDATE ON main.runs BEGIN SELECT handshake(); END"
        )
        thread = threading.Thread(target=reader)
        thread.start()
        self.addCleanup(thread.join)
        event, status = runner.advance("r", claim["epoch"])
        self.assertTrue(reading.is_set())
        self.assertEqual((event["seq"], status), (1, "running"))
        self.assertEqual(self.open().status("r")["position"], 1)

    def test_concurrent_status_readers_do_not_break_the_runner(self) -> None:
        runner = self.spawn("start", self.db, "r")
        self.assertEqual(json.loads(runner.stdout.readline())["confirmed"], 1)
        observer = self.open()
        seen = [observer.status("r")["position"]]
        while runner.poll() is None:
            seen.append(observer.status("r")["position"])
        self.assertEqual(runner.returncode, 0, runner.stderr.read())
        self.assertEqual(seen, sorted(seen))
        self.assertSame(observer.export("r"), run_scripted(S, P))


class ResumeMatchesContinuousRun(ControlCase):
    """G01-C02."""

    def test_every_pause_position_of_seed_42(self) -> None:
        reference = run_scripted(S, P, 42)
        self.assertEqual(reference["final_hash"], SEED_42_HASH)
        self.assertEqual(len(reference["events"]), 19)
        for position in range(19):
            with self.subTest(position=position):
                self.db = self.dir / f"p{position}.db"
                paused = self.paused_at(position)
                upcoming = reference["events"][position]
                self.assertEqual(
                    paused["next"], {key: upcoming[key] for key in ("seq", "round", "actor_id")}
                )
                final = self.finish()
                self.assertEqual((final["status"], final["epoch"]), ("complete", 2))
                self.assertEqual(final["state_hash"], SEED_42_HASH)
                self.assertSame(self.open().export("r"), reference)

    def test_repeated_pauses_other_seeds_and_limits(self) -> None:
        for seed, max_rounds, plans in ((-7, 12, P), (0, 3, P), (99, 2, {}), (7, 12, P)):
            with self.subTest(seed=seed, max_rounds=max_rounds):
                self.db = self.dir / f"s{seed}.db"
                epoch = self.paused_at(1, seed=seed, max_rounds=max_rounds, plans=plans)["epoch"]
                for pauses in range(3):  # each pause lands inside a round
                    controller = self.open()
                    claim = controller.resume("r")
                    epoch += 1
                    self.assertEqual(claim["epoch"], epoch)
                    controller.advance("r", epoch)
                    controller.advance("r", epoch)
                    if pauses < 2:
                        controller.pause("r")
                self.open().pause("r")
                self.finish()
                self.assertSame(self.open().export("r"), run_scripted(S, plans, seed, max_rounds))

    def test_cli_pause_resume_export_and_v1_ledger_check(self) -> None:
        runner = self.spawn("start", self.db, "r", "--step")
        self.assertEqual(json.loads(runner.stdout.readline()), {"awaiting": 1})
        self.assertEqual(self.cli("pause", self.db, "r").returncode, 0)
        runner.communicate("\n", timeout=60)
        export = self.dir / "run.json"
        self.assertEqual(self.cli("export", self.db, "r", export).returncode, 2)
        self.assertFalse(export.exists())  # a paused prefix is not a final run
        resumed = self.cli("resume", self.db, "r")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        lines = [json.loads(line) for line in resumed.stdout.splitlines()]
        self.assertEqual([line["confirmed"] for line in lines[:-1]], list(range(1, 20)))
        self.assertEqual(set(lines[-1]), STATUS_KEYS | {"runner"})
        self.assertEqual(lines[-1]["state_hash"], SEED_42_HASH)
        done = self.cli("export", self.db, "r", export)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertSame(json.loads(export.read_text()), run_scripted(S, P))
        original = export.read_bytes()
        self.assertEqual(self.cli("export", self.db, "r", export).returncode, 2)
        self.assertEqual(export.read_bytes(), original)
        check = subprocess.run(
            [sys.executable, "-m", "evo", "ledger-check", str(self.db), "r", str(export)],
            **self.process({}, capture_output=True),
        )
        self.assertEqual(check.returncode, 0, check.stderr)


class Transitions(ControlCase):
    """G01-C03 and G01-C05."""

    def test_repeated_and_invalid_commands_change_nothing(self) -> None:
        self.paused_at(6)
        controller = self.open()
        frozen = rows(self.db)
        again = controller.pause("r")
        self.assertEqual((again["changed"], again["position"]), (False, 6))
        with self.assertRaises(ValueError):
            self.begin()  # duplicate run_id
        self.assertEqual(controller.advance("r", 1), (None, "paused"))
        self.assertEqual(rows(self.db), frozen)
        claim = controller.resume("r")
        frozen = rows(self.db)
        with self.assertRaises(ValueError):
            controller.resume("r")
        self.assertEqual(rows(self.db), frozen)
        self.assertEqual(claim["epoch"], 2)

    def test_old_runner_is_fenced_after_resume(self) -> None:
        old = self.begin()
        controller = self.open()
        controller.pause("r")
        new = controller.resume("r")
        frozen = rows(self.db)
        final = self.open().run(old)
        self.assertEqual((final["runner"], final["status"]), ("superseded", "running"))
        self.assertEqual(rows(self.db), frozen)
        self.assertEqual(self.open().run(new)["status"], "complete")
        self.assertSame(self.open().export("r"), run_scripted(S, P))

    def test_terminal_states_persist_and_block_everything(self) -> None:
        cases = {
            "complete": (P, 12, None, run_scripted(S, P)),
            "limit": ({}, 2, None, run_scripted(S, {}, max_rounds=2)),
            "cancelled": (P, 12, 5, run_scripted(S, P, stop_after=5)),
        }
        for status, (plans, max_rounds, cancel_at, reference) in cases.items():
            with self.subTest(status=status):
                self.db = self.dir / f"{status}.db"
                claim = self.begin(plans=plans, max_rounds=max_rounds)
                controller = self.open()
                if cancel_at is None:
                    controller.run(claim)
                else:
                    for _ in range(cancel_at):
                        controller.advance("r", 1)
                    self.assertTrue(controller.cancel("r")["changed"])
                    self.assertFalse(controller.cancel("r")["changed"])
                frozen = rows(self.db)
                reopened = self.open()
                state = reopened.status("r")
                self.assertEqual(
                    (state["status"], state["final"], state["next"]), (status, True, None)
                )
                commands = [reopened.pause, reopened.resume]
                if status != "cancelled":
                    commands.append(reopened.cancel)
                for command in commands:
                    with self.assertRaises(ValueError):
                        command("r")
                self.assertEqual(reopened.advance("r", state["epoch"]), (None, status))
                export = reopened.export("r")
                self.assertSame(export, reference)
                self.assertSame(replay(export), reference["final_state"])
                self.assertEqual(rows(self.db), frozen)

    def test_cancel_from_running_and_paused_stops_the_runner(self) -> None:
        for paused in (False, True):
            with self.subTest(paused=paused):
                self.db = self.dir / f"cancel-{paused}.db"
                claim = self.begin()
                operator = self.open()
                if paused:
                    operator.pause("r")
                operator.cancel("r")
                final = self.open().run(claim)
                self.assertEqual((final["runner"], final["status"]), ("stopped", "cancelled"))
                self.assertEqual(final["position"], 0)
                self.assertSame(operator.export("r"), run_scripted(S, P, stop_after=0))

    def test_direct_ledger_append_cannot_bypass_control(self) -> None:
        for command in ("none", "pause", "cancel"):
            with self.subTest(command=command):
                self.db = self.dir / f"bypass-{command}.db"
                self.begin()
                if command != "none":
                    getattr(self.open(), command)("r")
                event = run_scripted(S, P)["events"][0]
                frozen = rows(self.db)
                with Ledger(self.db) as ledger:
                    state, _ = step(ledger.load("r")["state"], event["actor_id"], event["action"])
                    with self.assertRaises(sqlite3.IntegrityError):
                        ledger.append("r", event, state)
                    ledger.create("plain", S)  # uncontrolled v1 runs keep working
                    ledger.append("plain", event, state)
                self.assertEqual([r for r in rows(self.db)[1] if r[0] == "r"], frozen[1])
                self.assertEqual(rows(self.db)[2], frozen[2])

    def test_simulated_timeout_consumes_exactly_one_opportunity(self) -> None:
        plans = {**P, "A01": [{"type": "TIMEOUT"}, *P["A01"]]}
        reference = run_scripted(S, plans)
        index = next(
            i for i, event in enumerate(reference["events"]) if event["action"]["type"] == "TIMEOUT"
        )
        self.assertFalse(self.paused_at(index + 1, plans=plans)["final"])
        event = self.open().load("r")["events"][index]
        self.assertFalse(event["result"]["accepted"])
        self.assertEqual(event["previous_hash"], event["state_hash"])
        self.finish()
        export = self.open().export("r")
        self.assertSame(export, reference)
        self.assertEqual(sum(e["action"]["type"] == "TIMEOUT" for e in export["events"]), 1)


class ProcessFailure(ControlCase):
    """G01-C04: a real process is killed; a new one inspects and recovers."""

    def recover_and_compare(self, plans=P) -> None:
        operator = self.open()
        self.assertEqual(operator.status("r")["status"], "running")  # nobody resumed it
        with self.assertRaises(ValueError):
            operator.resume("r")
        operator.pause("r")
        self.finish()
        self.assertSame(self.open().export("r"), run_scripted(S, plans))

    def test_kill_around_one_opportunity(self) -> None:
        points = {"before": 0, "control": 0, "event": 0, "state": 0, "after": 1}
        for point, survived in points.items():
            with self.subTest(point=point):
                self.db = self.dir / f"kill-{point}.db"
                self.paused_at(0)
                self.worker("advance", point, "6")
                expected = 6 + survived
                runs, events, controls = rows(self.db)
                self.assertEqual(len(events), expected)
                self.assertEqual(controls[0][5], expected)
                reference = run_scripted(S, P)["events"]
                self.assertEqual(runs[0][3], reference[expected - 1]["state_hash"])
                self.recover_and_compare()

    def test_kill_after_pages_reached_the_disk_uses_the_hot_journal(self) -> None:
        big = {actor: [{"type": "TIMEOUT", "pad": "x" * 300_000}] for actor in S["actors"]}
        self.paused_at(0, plans=big, max_rounds=2)
        before = self.db.read_bytes()
        self.worker("advance", "state", "0", "spill")
        journal = Path(f"{self.db}-journal")
        self.assertEqual(journal.read_bytes()[:8].hex(), "d9d505f920a163d7")  # hot
        self.assertNotEqual(self.db.read_bytes()[: len(before)], before)  # partial write on disk
        operator = self.open()
        state = operator.status("r")
        self.assertEqual((state["position"], state["epoch"]), (0, 2))
        self.assertEqual(rows(self.db)[1], [])
        operator.pause("r")
        self.finish()
        self.assertSame(self.open().export("r"), run_scripted(S, big, max_rounds=2))

    def test_kill_during_start_leaves_all_or_nothing(self) -> None:
        for point in ("start-run", "start-control", "after"):
            with self.subTest(point=point):
                self.db = self.dir / f"{point}.db"
                self.worker("start", point, "0")
                runs, events, controls = rows(self.db)
                self.assertEqual(events, [])
                self.assertEqual((len(runs), len(controls)), (1, 1) if point == "after" else (0, 0))
                if point != "after":
                    self.begin()  # the identifier is still available
                self.recover_and_compare()

    def test_kill_around_operator_commands(self) -> None:
        for command, start, end in (
            ("pause", "running", "paused"),
            ("resume", "paused", "running"),
            ("cancel", "running", "cancelled"),
        ):
            for point in ("control", "after"):
                with self.subTest(command=command, point=point):
                    self.db = self.dir / f"{command}-{point}.db"
                    self.begin()
                    if start == "paused":
                        self.open().pause("r")
                    self.worker(command, point, "0")
                    state = self.open().status("r")
                    self.assertEqual(state["status"], end if point == "after" else start)
                    self.assertEqual(state["position"], 0)

    def test_closed_operator_input_behaves_as_process_loss(self) -> None:
        runner = self.spawn("start", self.db, "r", "--step")
        _, error = runner.communicate("\n\n", timeout=60)
        self.assertEqual(runner.returncode, 2, error)
        self.assertEqual(self.open().status("r")["position"], 2)
        self.recover_and_compare()

    def test_operator_interrupt_is_a_clean_process_loss(self) -> None:
        """POSIX also sends SIGINT from outside. Windows cannot deliver Ctrl-C to
        one child, so there only the child that raises it itself is exercised."""
        deliveries = ("outside", "inside") if os.name == "posix" else ("inside",)
        for delivery in deliveries:
            with self.subTest(delivery=delivery):
                self.db = self.dir / f"interrupt-{delivery}.db"
                if delivery == "outside":
                    runner = self.spawn("start", self.db, "r", "--step")
                    self.assertEqual(json.loads(runner.stdout.readline()), {"awaiting": 1})
                    runner.send_signal(signal.SIGINT)
                    _, error = runner.communicate(timeout=60)
                    code = runner.returncode
                else:
                    worker = str(ROOT / "tests/control_worker.py")
                    result = subprocess.run(
                        [sys.executable, worker, str(self.db), "r", "interrupt"],
                        **self.process({}, capture_output=True),
                    )
                    error, code = result.stderr, result.returncode
                self.assertEqual(code, 2, error)
                self.assertIn("interrupted", error)
                self.assertNotIn("Traceback", error)
                self.recover_and_compare()


class Validation(ControlCase):
    """G01-C06."""

    def assertRejected(self) -> None:
        frozen = rows(self.db)
        controller = self.open()
        for name in ("status", "pause", "resume", "cancel", "export", "export_bound"):
            with self.subTest(command=name), self.assertRaises(ValueError):
                getattr(controller, name)("r")
        for epoch in (1, 2):
            with self.assertRaises(ValueError):
                controller.advance("r", epoch)
        self.assertEqual(rows(self.db), frozen)

    def test_isolated_corruption_of_each_field(self) -> None:
        manifest = {"max_rounds": 12, "plans": P, "seed": 42}
        cases = {
            "contract": "evo-control/2",
            "manifest": canonical({**manifest, "seed": 43}),
            "status": "running",
            "epoch": 1,
            "position": 5,
            "control_hash": "0" * 64,
        }
        for column, value in cases.items():
            with self.subTest(column=column):
                self.db = self.dir / f"{column}.db"
                self.paused_at(6)
                self.open().resume("r")
                self.open().cancel("r")  # status and epoch edits would reopen a terminal run
                tamper(self.db, f"UPDATE controls SET {column}=?", value)
                self.assertRejected()

    def test_resealed_but_invalid_records(self) -> None:
        """A matching hash is not enough: every rule is checked on its own."""
        manifest = {"max_rounds": 12, "plans": P, "seed": 42}
        other_plan = deepcopy(P)
        for actions in other_plan.values():
            actions[0] = {"type": "WAIT"}
        cases = [
            ("contract", "evo-control/2"),
            ("status", "unknown"),
            ("status", "complete"),
            ("status", "limit"),
            ("epoch", 0),
            ("epoch", "abc"),
            ("epoch", 1.5),
            ("position", 5),
            ("position", 7),
            ("position", -1),
            ("position", "abc"),
            ("manifest", json.dumps(manifest)),  # not canonical
            ("manifest", canonical({**manifest, "extra": 1})),
            ("manifest", canonical({"plans": P, "seed": 42})),
            ("manifest", canonical({**manifest, "seed": True})),
            ("manifest", canonical({**manifest, "seed": 42.0})),
            ("manifest", canonical({**manifest, "seed": 43})),
            ("manifest", canonical({**manifest, "max_rounds": 0})),
            ("manifest", canonical({**manifest, "max_rounds": 1})),
            ("manifest", canonical({**manifest, "plans": {"ghost": []}})),
            ("manifest", canonical({**manifest, "plans": other_plan})),
            ("manifest", canonical([])),
        ]
        for number, (column, value) in enumerate(cases):
            with self.subTest(column=column, value=str(value)[:60]):
                self.db = self.dir / f"sealed-{number}.db"
                self.paused_at(6)
                tamper(self.db, f"UPDATE controls SET {column}=?", value)
                reseal(self.db)
                self.assertRejected()

    def test_reseal_helper_matches_the_implementation(self) -> None:
        self.paused_at(6)
        original = rows(self.db)
        reseal(self.db)
        self.assertEqual(rows(self.db), original)

    def test_terminal_run_cannot_be_reopened_even_when_resealed(self) -> None:
        self.open(create=True)
        self.open().run(self.begin())
        for status in ("running", "paused", "cancelled", "limit"):
            tamper(self.db, "UPDATE controls SET status=?", status)
            reseal(self.db)
            self.assertRejected()

    def test_actor_order_is_checked_against_the_seed(self) -> None:
        """IR-01: identical actions, so only the seed tells whose turn it was."""
        for status in ("paused", "running"):
            with self.subTest(status=status):
                self.db = self.dir / f"swap-{status}.db"
                self.paused_at(2, plans={})
                if status == "running":
                    self.open().resume("r")
                with closing(sqlite3.connect(self.db)) as db:
                    stored = db.execute("SELECT event FROM events ORDER BY seq").fetchall()
                first, second = (json.loads(row[0]) for row in stored)
                self.assertEqual((first["round"], first["action"]), (1, second["action"]))
                first["actor_id"], second["actor_id"] = second["actor_id"], first["actor_id"]
                for event in (first, second):
                    sql = "UPDATE events SET event=? WHERE seq=?"
                    tamper(self.db, sql, canonical(event), event["seq"])
                with Ledger(self.db) as ledger:  # a valid P0 history on its own
                    self.assertEqual(len(ledger.load("r")["events"]), 2)
                self.assertRejected()

    def test_proposal_types_are_compared_strictly(self) -> None:
        plans = {actor: [{"type": "TIMEOUT", "ms": 1}] for actor in S["actors"]}
        self.paused_at(1, plans=plans)
        with closing(sqlite3.connect(self.db)) as db:
            event = json.loads(db.execute("SELECT event FROM events").fetchone()[0])
        event["action"]["ms"] = True
        tamper(self.db, "UPDATE events SET event=?", canonical(event))
        with Ledger(self.db) as ledger:
            ledger.load("r")  # the P0 ledger alone cannot see it
        self.assertRejected()

    def test_deleted_final_event_without_material_effect(self) -> None:
        self.paused_at(3, plans={})
        tamper(self.db, "DELETE FROM events WHERE seq=?", 3)
        with Ledger(self.db) as ledger:
            self.assertEqual(len(ledger.load("r")["events"]), 2)
        self.assertRejected()

    def test_corrupted_event_and_snapshot(self) -> None:
        for number, sql in enumerate(
            (
                "UPDATE events SET event='{}' WHERE seq=2",
                "UPDATE runs SET state_hash='bad'",
                "UPDATE runs SET scenario='{}'",
            )
        ):
            with self.subTest(sql=sql):
                self.db = self.dir / f"p0-{number}.db"
                self.paused_at(3)
                tamper(self.db, sql)
                self.assertRejected()

    def test_wrong_run_id_and_input_types(self) -> None:
        self.paused_at(2)
        controller = self.open()
        frozen = rows(self.db)
        for bad in ("other", "", "\ud800", None, 1, b"r"):
            for name in ("status", "pause", "resume", "cancel", "export"):
                with self.subTest(run_id=bad, command=name), self.assertRaises(ValueError):
                    getattr(controller, name)(bad)
        for settings in ({"seed": True}, {"seed": 1.0}, {"max_rounds": 0}, {"max_rounds": 1001}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                controller.start("new", S, P, **settings)
        for plans in ([], {"ghost": []}, {"A01": {}}, {"A01": [float("nan")]}, {"A01": [(1,)]}):
            with self.subTest(plans=plans), self.assertRaises(ValueError):
                controller.start("new", S, plans)
        with self.assertRaises(ValueError):
            controller.start("new", {"width": 3}, P)
        self.assertEqual(rows(self.db), frozen)

    def test_only_start_may_create_or_alter_a_database(self) -> None:
        missing = self.dir / "missing.db"
        for name in ("status", "pause", "resume", "cancel"):
            self.assertEqual(self.cli(name, missing, "r").returncode, 2)
        self.assertEqual(self.cli("export", missing, "r", self.dir / "x.json").returncode, 2)
        self.assertFalse(missing.exists())
        with Ledger(self.db) as ledger:
            ledger.create("r", S)
        original = self.db.read_bytes()
        for name in ("status", "pause", "resume", "cancel"):
            self.assertEqual(self.cli(name, self.db, "r").returncode, 2)
        self.assertEqual(self.db.read_bytes(), original)
        # A v1 run beside controlled ones is never adopted.
        with Controller(self.db, create=True) as controller:
            controller.start("controlled", S, P)
            with self.assertRaises(ValueError):
                controller.pause("r")
        text = self.dir / "text.db"
        text.write_text("not a database, just an unrelated file of the operator" * 40)
        self.assertEqual(self.cli("status", text, "r").returncode, 2)

    def test_unreadable_plan_is_a_clean_error(self) -> None:
        deep = self.dir / "deep.json"
        deep.write_text("[" * 200_000 + "]" * 200_000)
        result = self.cli("start", self.db, "r", "--plans", deep)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)

    def test_paused_prefix_is_not_a_final_run(self) -> None:
        paused = self.paused_at(6)
        self.assertEqual(set(paused), STATUS_KEYS | {"changed"})
        self.assertEqual((paused["contract"], paused["total"]), ("evo-control/1", 48))
        for document in (paused, self.open().status("r"), self.open().load("r")):
            with self.assertRaises(ValueError):
                replay(document)
        with self.assertRaisesRegex(ValueError, "only a final run can be exported"):
            self.open().export("r")


class Boundaries(unittest.TestCase):
    """G01-C07: no external capability and no dependency from the kernel outwards."""

    def test_imports_stay_local(self) -> None:
        allowed = set(
            "__future__ argparse collections contextlib copy dataclasses errno evo hashlib itertools"
            " json os pathlib random sqlite3 sys time typing".split()
        )
        for file in sorted((ROOT / "src/evo").glob("*.py")):
            names = set()
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    names |= {alias.name for alias in node.names}
                elif isinstance(node, ast.ImportFrom):
                    names.add(node.module or "")
            with self.subTest(file=file.name):
                self.assertLessEqual({name.split(".")[0] for name in names}, allowed)
                if file.name == "domain.py":
                    self.assertFalse([name for name in names if name.startswith("evo")])


if __name__ == "__main__":
    unittest.main()
