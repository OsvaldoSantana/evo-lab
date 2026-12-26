# Recibos de gate (EVO-PROMPT-014-A, issue #25)

Experimento de operação. **Não faz parte do produto** e **não vale como evidência de PR nenhum**: todos os gates obrigatórios continuam completos, e um HEAD novo continua invalidando os testes.

| Arquivo | Conteúdo |
| --- | --- |
| `fingerprint.py` | Impressão das entradas de um gate (7 hex). |
| `receipts.py` | Quando um recibo vale e o que cada braço (A, B) executa. |
| `test_receipts.py` | Testes com `unittest`, sem rodar os gates reais. |

```sh
uv run --locked python -m unittest discover -s ops/receipts
```

## Impressão
SHA-256 (7 hex) de: gate, comando (sem a pasta de saída), versão de Python e de SQLite do interpretador que roda o gate, sistema, e `git ls-tree -r` de `src`, `tests`, `scripts`, `fixtures`, `contracts`, `pyproject.toml`, `uv.lock` e `.gitignore`. Para o G01 entram também os caminhos de `PROTECTED` do `verify_g01.py` do commit medido.

**Caminho acrescentado:** `evidence/gates/D00-D01/findings/repro.txt`, lido por `tests/test_secret_rules.py` na `main` atual.

Sem ambiente conhecido, sem commit ou sem `PROTECTED` legível, a impressão é `None` e nunca casa.

## Recibo
Só vale um `PASS` de release ou G01 executado pelo próprio braço B na mesma repetição, com impressão igual e árvore limpa (conferida de novo nos dois gates; a missão exigia no G01). Varredura e `FAIL` nunca são reaproveitados. Preflight aprovado não dispensa gate sem recibo.

## Limites
- A impressão lista o que se sabe que os gates leem. Um teste novo que leia outro caminho exige acrescentá-lo aqui.
- Estado fora do repositório (cache do `uv`, base externa do `uv audit`, carga da máquina) não entra na impressão. Por isso a varredura nunca é reaproveitada.
