# EVO-PROMPT-019-A — checkpoint: parado no teto de 400 linhas
26/12/2026. Branch `claude/g01-relatorio`, base `d889f2f`. **Sem PR. Missão incompleta.** Nada aqui é aprovação.

## Por que parou
O guard (`ops/pr-size/pr_size.py origin/main`) mede **539 linhas revisáveis** em `30e1eaa` (`BLOQUEADO`, exit 1): `src` 169, `testes` 370. Faltam os mutantes e a lista de módulos em `scripts/` (cerca de 37 linhas, estimativa): **projeção de cerca de 575**. A missão manda parar e avisar acima de 400, sem cortar teste. A estimativa da missão era 320; o erro maior está nos testes (370 contra 180) e em `src` (169 contra 130).

A projeção só foi medida depois do RED (387 linhas com o stub), e `report.py` e a CLI foram escritos logo em seguida, antes do aviso. Deviam ter esperado.

## Commits
| SHA | Conteúdo | Guard acumulado |
| --- | --- | --- |
| d645cf2 | contrato revisão 8 (§11, ajuste do §8 e do §10) e ADR-007 | 0 |
| f08ad94 | testes e stub (RED) | 387 |
| 30e1eaa | `report.py`, `report`, `check-report` (checkpoint) | 539 |

## Itens da missão
| Item | Estado |
| --- | --- |
| 1 contrato e ADR-007 | feito |
| 2 `report.py` e comandos | código feito; testes do autor passam |
| 3 chaves e métricas | código feito; testes do autor passam |
| 4 `check-report` | código feito; testes do autor passam |
| 5 testes | `tests/test_report.py`, 13 testes; Windows não executado |
| 6 `verify_g01.py` e `measure_mutation.py` | **não feito** |
| 7 matriz | **não feita** (nem `CHANGELOG.md`) |

## Executado
| Comando | Exit | Resultado |
| --- | --- | --- |
| `uv sync --locked` | 0 | Python 3.12.3 |
| `pytest -q tests/test_report.py` em `f08ad94` | 1 | 13 falhas (`vermelho-antes-do-codigo.txt`) |
| `pytest -q` (suíte inteira) em `30e1eaa` | 0 | 248 testes, 7.928 subtestes, nenhum pulado |
| `ruff check`, `ruff format --check`, `mypy src` | 0 | antes do commit `30e1eaa` |

Os 71 mutantes existentes de `verify_g01.py` continuam com âncora única; eles **não foram executados**.

**Não executados:** `verify.py --profile release`, `verify_g01.py`, `check_schemas.py`, mutação, benchmark, clone limpo, Windows.

## Decisão do gestor
1. **Dividir (recomendado).** As duas partes abaixo são estimativas:
   - 019-A1: contrato, projeção, métricas, contadores, comando `report`, testes de conteúdo e seus mutantes, cerca de 350 linhas;
   - 019-A2: `check-report`, testes negativos, AT-10, limite de aninhamento, seus mutantes e a matriz, cerca de 230 linhas. O AT-10 só fecha aqui.
2. **Exceção de tamanho** (cerca de 600). O guard lê a exceção no merge-base: exige um JSON na `main` com `branch`, `max_lines`, `approved_by` e `reason`.

Com qualquer das duas, o trabalho retoma de `30e1eaa`.

## Limites
A mesma do contrato §11: hashes não autenticam; `verified_with` não prova o ambiente que executou; `TIMEOUT` é escrito pelo plano do operador no G01.
