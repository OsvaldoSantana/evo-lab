"""Check contracts/schemas against contracts/examples and against the real engine.

Run: uv run --locked --with jsonschema==4.26.0 python scripts/check_schemas.py
Exit 0 only when every check ran and passed. jsonschema is deliberately not a
project dependency and must not be imported from tests/.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
from random import Random
import re
import subprocess
import sys
import tempfile
from typing import Any, Callable

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evo.domain import initial_state, step, validate_state  # noqa: E402
from evo.manifest import bind, check_export  # noqa: E402
from evo.scheduler import replay, run_scripted  # noqa: E402

PREFIX = "urn:evo:schema:v1:"
KINDS = ("action", "scenario", "state", "result", "event", "run", "control-export")
CATEGORIES = ("valid", "invalid_schema", "invalid_engine")
SWEEP_RUNS = 60

failures: list[str] = []
counts: Counter[str] = Counter()


def fail(message: str) -> None:
    failures.append(message)


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def validators() -> dict[str, Draft202012Validator]:
    documents = [load(p) for p in sorted((ROOT / "contracts/schemas/v1").glob("*.schema.json"))]
    for document in documents:
        Draft202012Validator.check_schema(document)
    registry = Registry().with_resources((d["$id"], Resource.from_contents(d)) for d in documents)
    built = {
        d["$id"].removeprefix(PREFIX): Draft202012Validator(d, registry=registry) for d in documents
    }
    if set(built) != {*KINDS, "common"}:
        raise ValueError(f"unexpected set of schemas: {sorted(built)}")
    return built


def engine_accepts(kind: str, value: Any) -> bool | None:
    """True or False when the engine can judge this kind alone; None when it cannot."""
    fixture = load(ROOT / "fixtures/p0.json")
    checks: dict[str, Callable[[], Any]] = {
        "scenario": lambda: initial_state(value),
        "state": lambda: validate_state(value),
        "run": lambda: replay(value),
        "control-export": lambda: check_export(value),
    }
    if kind == "action":
        _, outcome = step(initial_state(fixture), "A01", value)
        return outcome["reason"] != "INVALID_SCHEMA"
    if kind not in checks:
        return None  # events and results are engine output, with no standalone judge
    try:
        checks[kind]()
    except ValueError:
        return False
    return True


def check_files(examples: Path, schemas: dict[str, Draft202012Validator]) -> None:
    present: set[tuple[str, str]] = set()
    for path in sorted(examples.rglob("*.json")):
        relative = path.relative_to(examples).as_posix()
        if relative == "engine/actions.json":
            continue
        parts = relative.split("/")
        if len(parts) != 3 or parts[0] not in CATEGORIES or parts[1] not in KINDS:
            fail(f"{relative}: not in <category>/<kind>/<name>.json")
            continue
        category, kind = parts[0], parts[1]
        present.add((category, kind))
        value = load(path)
        by_schema = schemas[kind].is_valid(value)
        by_engine = engine_accepts(kind, value)
        if by_schema != (category != "invalid_schema"):
            fail(f"{relative}: schema {'accepted' if by_schema else 'rejected'} it")
        if category == "invalid_engine" and by_engine is not False:
            fail(f"{relative}: the engine did not reject it")
        if category != "invalid_engine" and by_engine not in (None, category == "valid"):
            fail(f"{relative}: engine {'accepted' if by_engine else 'rejected'} it")
        counts[category] += 1
    for kind in KINDS:
        for category in ("valid", "invalid_schema"):
            if (category, kind) not in present:
                fail(f"missing example: {category}/{kind}")


def domain_reasons() -> set[str]:
    source = (ROOT / "src/evo/domain.py").read_text(encoding="utf-8")
    found = re.findall(r'return "([A-Z_]+)"', source)
    found += re.findall(r'_event\(kind, "([A-Z_]+)"\)', source)
    return set(found) - {"UNKNOWN"}


def check_engine_cases(examples: Path, schemas: dict[str, Draft202012Validator]) -> None:
    document = load(examples / "engine/actions.json")
    states = document["states"]
    for name, state in states.items():
        if not schemas["state"].is_valid(state) or engine_accepts("state", state) is not True:
            fail(f"engine state {name} is not a valid state")
    covered: set[str] = set()
    accepted: set[str] = set()
    for case in document["cases"]:
        label = f"engine case {case['id']}"
        action, expected = case["action"], case["expected"]
        after, outcome = step(states[case["state"]], case["actor_id"], action)
        if outcome != expected:
            fail(f"{label}: engine answered {outcome}")
        by_schema = "accepts" if schemas["action"].is_valid(action) else "rejects"
        if by_schema != case["action_schema"]:
            fail(f"{label}: the action schema {by_schema} it")
        if not schemas["result"].is_valid(outcome) or not schemas["state"].is_valid(after):
            fail(f"{label}: engine output does not validate")
        covered.add(outcome["reason"])
        if outcome["accepted"]:
            accepted.add(outcome["type"])
        counts["engine cases"] += 1

    result_schema = schemas["result"].schema["properties"]
    declared = set(result_schema["reason"]["enum"])
    types = set(result_schema["type"]["enum"]) - {"UNKNOWN"}
    emitted = domain_reasons() | {"OK"}
    if declared != emitted:
        fail(f"reason codes differ between schema and domain.py: {sorted(declared ^ emitted)}")
    if declared - covered:
        fail(f"reason codes without an example: {sorted(declared - covered)}")
    if types - accepted:
        fail(f"action types without an accepted example: {sorted(types - accepted)}")


def check_run(label: str, run: Any, schemas: dict[str, Draft202012Validator]) -> None:
    for kind, values in (("run", [run]), ("event", run["events"]), ("state", [run["final_state"]])):
        for value in values:
            for error in schemas[kind].iter_errors(value):
                fail(f"{label}: {kind} schema: {error.message[:200]}")


def check_demo(schemas: dict[str, Draft202012Validator]) -> None:
    """Documents written by the real CLI, not built in this process."""
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}

    def cli(*args: object) -> bool:
        command = [sys.executable, "-m", "evo", *map(str, args)]
        done = subprocess.run(
            command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=120
        )
        if done.returncode != 0:
            fail(f"evo {args[0]}: exit {done.returncode}: {done.stderr[-300:]}")
        return done.returncode == 0

    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        database = folder / "lab.db"
        demo, plain, bound = (folder / n for n in ("demo.json", "v1.json", "bound.json"))
        if cli("demo", "--seed", 42, "--output", demo):
            check_run("demo export", load(demo), schemas)
            counts["cli documents"] += 1
        if not cli("control", "start", database, "r", "--seed", 42):
            return
        if cli("control", "export", database, "r", plain):
            check_run("control export", load(plain), schemas)
            counts["cli documents"] += 1
        if cli("control", "export", database, "r", bound, "--with-manifest"):
            document = load(bound)
            for error in schemas["control-export"].iter_errors(document):
                fail(f"bound export: {error.message[:200]}")
            check_run("bound export run", document["run"], schemas)
            counts["cli documents"] += 1


def check_sweep(schemas: dict[str, Draft202012Validator]) -> None:
    """Seeded random plans: whatever the engine produces must validate."""
    scenario = load(ROOT / "fixtures/p0.json")
    items = [*scenario["items"], "missing"]
    actors = [*scenario["actors"], "missing"]
    for seed in range(SWEEP_RUNS):
        rng = Random(seed)

        def proposal() -> Any:
            pick = rng.choice
            options = (
                {"type": "WAIT"},
                {"type": "MOVE", "x": rng.randint(-1, 3), "y": rng.randint(-1, 2)},
                {"type": pick(["INSPECT", "PICK", "DROP"]), "item_id": pick(items)},
                {"type": "HANDOFF", "item_id": pick(items), "recipient_id": pick(actors)},
                {"type": "DELIVER", "task_id": "T01", "item_ids": rng.sample(items, 2)},
                pick([None, 7, "text", [], {"type": "DANCE"}, {"type": "MOVE", "x": 1.0, "y": 0}]),
            )
            return pick(options)

        plans = {actor: [proposal() for _ in range(6)] for actor in scenario["actors"]}
        stop_after = rng.choice([None, None, rng.randint(0, 10)])
        run = run_scripted(scenario, plans, seed, 6, stop_after)
        check_run(f"sweep seed {seed}", run, schemas)
        if run["stop_reason"] == "cancelled" or stop_after is None:
            manifest = {"seed": seed, "max_rounds": 6, "plans": plans}
            for error in schemas["control-export"].iter_errors(bind("sweep", manifest, run)):
                fail(f"sweep seed {seed}: bound export: {error.message[:200]}")
        counts["sweep events"] += len(run["events"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=Path, default=ROOT / "contracts/examples")
    examples = parser.parse_args().examples.resolve()
    try:
        schemas = validators()
        check_files(examples, schemas)
        check_engine_cases(examples, schemas)
        check_demo(schemas)
        check_sweep(schemas)
    except Exception as exc:  # an unfinished check is never a pass
        fail(f"check did not finish: {exc!r}")
    for message in failures:
        print(f"FAIL {message}")
    summary = ", ".join(f"{name}: {counts[name]}" for name in sorted(counts))
    print(f"schemas: {'FAIL' if failures else 'PASS'} ({len(failures)} failures; {summary})")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
