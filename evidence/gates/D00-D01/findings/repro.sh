#!/bin/sh
# Reproduz os achados A e B. Rodar na raiz de um clone: sh evidence/gates/D00-D01/findings/repro.sh
# Grava somente em uma pasta temporaria. Nao altera o repositorio.
export PYTHONPATH="$PWD/src"
evo() { uv run -q --locked python -m evo "$@"; }
T=$(mktemp -d)
printf '{"A01":[{"type":"DANCE","v":1}]}' > "$T/plans.json"
evo demo --plans "$T/plans.json" --seed 42 --rounds 1 --output "$T/orig.json" --database "$T/l.db" --run-id r >/dev/null
echo "A: demo exit=$?"
for value in true 1.0 2; do
  sed "s/\"v\": 1\$/\"v\": $value/" "$T/orig.json" > "$T/alt.json"
  cmp -s "$T/orig.json" "$T/alt.json" && echo "A: sed nao alterou o arquivo"
  echo "A: arquivo com v=$value"
  evo ledger-check "$T/l.db" r "$T/alt.json" 2>&1; echo "A: ledger-check exit=$?"
done
python3 -c 'import sys;open(sys.argv[1],"w").write("["*100000+"]"*100000)' "$T/deep.json"
evo replay "$T/deep.json" > "$T/b.log" 2>&1; echo "B: replay exit=$?"; tail -n 1 "$T/b.log"
evo control check-export "$T/deep.json" 2>&1; echo "B: check-export exit=$?"
rm -rf "$T"
