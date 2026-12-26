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
SHA-256 de: gate, comando (sem a pasta de saída), versão de Python e de SQLite do interpretador que roda o gate, sistema, e `git ls-tree -r` de `src`, `tests`, `scripts`, `fixtures`, `contracts`, `pyproject.toml`, `uv.lock` e `.gitignore`. Para o G01 entram também os caminhos de `PROTECTED` do `verify_g01.py` do commit medido.

A igualdade usa o SHA-256 completo, só em memória; o que se grava são os 7 primeiros hex.

**Caminho acrescentado:** `evidence/gates/D00-D01/findings/repro.txt`, lido por `tests/test_secret_rules.py` na `main` atual. É a única entrada que pode faltar (entra como `ausente`); as demais, inclusive cada item de `PROTECTED`, precisam existir no commit.

Ambiente que não seja três textos não vazios, commit inexistente, `PROTECTED` não literal ou entrada obrigatória ausente: a impressão é `None`, nunca casa e o gate roda completo.

**Fora da impressão:** a versão do `uv` e as versões dos pacotes de fato instalados (entra o `uv.lock`, não o conteúdo da `.venv`). Quem mede precisa rodar `uv sync --locked` e não trocar o `uv` no meio.

## Recibo
Objeto `Receipt` imutável, em memória, criado por `run_unit` só depois de uma execução concluída de release ou G01 pelo braço B em M1, com `exit_code` inteiro 0 e `PASS`. Dicionário ou JSONL nunca autoriza reuso. Só vale na mesma repetição e para um estado posterior na sequência. Reuso não cria recibo. O retorno do gate informa apenas saída, resultado e tempos.

Antes de reaproveitar (e antes de executar o que gerará recibo), o repositório precisa ter: `HEAD` igual ao SHA completo do estado, clone não raso, `BASE` do `verify_g01.py` presente e ancestral, árvore limpa (só `evidence/` pode ter arquivo novo) e nenhum arquivo `assume-unchanged` ou `skip-worktree`. Falhou algo, o gate roda. Varredura e `FAIL` nunca são reaproveitados.

## Limites
- A impressão lista o que se sabe que os gates leem. Um teste novo que leia outro caminho exige acrescentá-lo aqui.
- Estado fora do repositório (cache do `uv`, base externa do `uv audit`, carga da máquina) não entra na impressão. Por isso a varredura nunca é reaproveitada.
