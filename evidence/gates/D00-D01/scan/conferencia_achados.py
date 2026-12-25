"""Confere cada achado nao explicado: tipo, pasta, campo e origem do valor (sem imprimir valores)."""
import collections, json, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(sys.argv[2]) / "src"))
from evo.scheduler import state_hash
out, repo = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
scans = json.loads((out / "scans.json").read_text())["secrets"]["scans"]
line_re = re.compile(r'^\s*"(previous_hash|state_hash|final_hash|manifest_hash)": "([0-9a-fA-F]{64})",?\s*$')
# valores que o motor produz para os exemplos validos
valid = set()
for p in (repo / "contracts/examples/valid").rglob("*.json"):
    valid |= set(re.findall(r'"(?:previous_hash|state_hash|final_hash|manifest_hash)": "([0-9a-f]{64})"', p.read_text()))
valid_lower = valid
report = collections.Counter(); files = set(); odd = []
for scope, data in scans.items():
    for f in data["unexplained"]:
        paths = f.get("paths") or [f["file"]]
        for path in paths:
            files.add(path)
            text = (repo / path).read_text().splitlines()[f["line"] - 1]
            m = line_re.match(text)
            if not (path.startswith("contracts/examples/") and m and f["type"] == "Hex High Entropy String"):
                odd.append((scope, path, f["line"], f["type"])); continue
            name, value = m.groups()
            origin = ("igual a um hash de exemplo valido" if value in valid
                      else "zeros de proposito" if set(value) == {"0"}
                      else "maiusculas de um hash valido" if value.lower() in valid_lower
                      else "hash proprio de exemplo invalido")
            report[(scope, name, origin)] += 1
for k, v in sorted(report.items()): print(v, *k, sep="  ")
print("arquivos:", len(files), "| fora do padrao:", odd[:10], len(odd))
