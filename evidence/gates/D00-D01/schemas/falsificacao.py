"""Sabota copias temporarias e exige que check_schemas.py saia com erro."""
import json, os, pathlib, shutil, subprocess, sys, tempfile
ROOT = pathlib.Path(sys.argv[1]).resolve()
def edit(path, change):
    data = json.loads(path.read_text()); change(data); path.write_text(json.dumps(data))
def corrupt_valid(r): edit(r / "contracts/examples/valid/run/complete.json", lambda d: d.update(final_hash="0" * 64))
def corrupt_syntax(r): (r / "contracts/examples/valid/state/initial.json").write_text("{")
def invalid_passes(r): edit(r / "contracts/examples/invalid_schema/state/width-101.json", lambda d: d.update(width=3))
def drop_case(r): edit(r / "contracts/examples/engine/actions.json", lambda d: d.update(cases=[c for c in d["cases"] if c["id"] != "not-held"]))
def loosen(r): edit(r / "contracts/schemas/v1/action.schema.json", lambda d: [v.update(additionalProperties=True) for v in d["oneOf"]])
def demo_fails(r):
    p = r / "src/evo/__main__.py"
    old = "file.write(json.dumps(run, ensure_ascii=False, indent=2)"
    assert p.read_text().count(old) == 1
    p.write_text(p.read_text().replace(old, "file.write(json.dumps({**run, 'extra': 1}, ensure_ascii=False, indent=2)"))
def empty_dir(r): shutil.rmtree(r / "contracts/examples/invalid_schema/event")
cases = {"nenhuma sabotagem (controle)": lambda r: None, "exemplo valido corrompido": corrupt_valid,
         "JSON ilegivel": corrupt_syntax, "invalido passa no schema": invalid_passes,
         "codigo de rejeicao sem exemplo": drop_case, "schema de acao afrouxado": loosen,
         "export da demo nao valida": demo_fails, "categoria sem exemplo": empty_dir}
bad = 0
for name, sabotage in cases.items():
    with tempfile.TemporaryDirectory() as temp:
        copy = pathlib.Path(temp) / "repo"
        for d in ("src", "scripts", "contracts", "fixtures"):
            shutil.copytree(ROOT / d, copy / d, ignore=shutil.ignore_patterns("__pycache__"))
        sabotage(copy)
        done = subprocess.run([sys.executable, str(copy / "scripts/check_schemas.py")], cwd=copy,
                              capture_output=True, text=True, timeout=300)
    lines = done.stdout.strip().splitlines()
    want = 0 if name.startswith("nenhuma") else 1
    bad += done.returncode != want
    print(f"{name}: exit={done.returncode} esperado={want} | {lines[0][:150] if lines else done.stderr[-200:]}")
print("falsificacao:", "OK" if not bad else f"{bad} inesperados")
raise SystemExit(bool(bad))
