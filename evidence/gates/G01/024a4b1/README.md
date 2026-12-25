# G01 — evidência do SHA `024a4b11be6ea50b0fded18ee6a52ebcbb994ac1`
Base: `17a2fa43292562ecb925967e9691609735f27844`. Execução do **autor**, em Linux, em clone limpo desse SHA, em 25/12/2026. **G01 não homologado**: falta o reteste independente e a decisão do gestor. Depois deste SHA só entram documentos e evidências.

Ambiente: Linux 6.18.44 x86_64, 4 CPUs Intel Xeon 2,60 GHz, 16 GB, Python 3.12.3, SQLite 3.45.1, uv 0.11.32. `uv.lock` inalterado.

## Comandos e códigos de saída
`commands.txt` (os caminhos temporários aparecem como `<tmp>`).

| Ordem | Comando | Exit |
| --- | --- | --- |
| 1 | `uv sync --locked` | 0 |
| 2 | `uv run --locked python scripts/verify.py --profile release --output evidence/retest-release` | 0 |
| 3 | `uv run --locked python scripts/verify_g01.py --output evidence/retest-g01` | 0 |
| 4 | `uv run --locked python scripts/scan_g01.py --output <pasta>` | 0 |
| 5 | `uv run --locked python scripts/bench_g01.py --output <pasta>` | 0 |
| 6 | `uv run --locked --with mutmut==3.10.0 python scripts/measure_mutation.py --output <pasta> --work <descartável>` | 0 |
| 7 | `... measure_mutation.py --output <pasta> --reclassify --classification classification.json` | 0 |

## Matriz
| ID | Situação | Prova |
| --- | --- | --- |
| IR-01 | PASS | `test_actor_order_is_checked_against_the_seed`; K19 detectada (`control/control-mutations.json`) |
| IR-02 | PASS, com limite | `tests/test_gate_scripts.py`; `clean_tree` em `control/g01.json`. Arquivos cobertos pelo `.gitignore` versionado (`.venv/`, `__pycache__/`, `work/`, `runs/`, `*.db` etc.) não são examinados |
| IR-03 | PASS, com limites declarados | `tests/test_export.py`; K20–K30; `check_export_exit: 0` em `control/replay-checks.json`; regressão do export v1 contra `04c781d`. ADR-002 e revisão 3 do contrato sem revisão independente |
| IR-04 | PARCIAL (limite declarado) | adulteração coerente só é vista com `manifest_hash` guardado fora do banco antes; testes de limite em `tests/test_export.py` |
| Mutation score ≥ 85% | PASS | crítico: 97,58% bruto, 99,83% ajustado (`mutation/mutation-score.json`) |
| Mutações selecionadas | PASS | 12/12 (`release/mutation_results.json`) e 30/30 (`control/control-mutations.json`) |
| Dependências | PASS | 15 pacotes auditados, 0 vulnerabilidades, 0 status adversos (`scan/uv-audit.json`) |
| Segredos | PASS | árvore 128 e histórico 113 ocorrências, 0 sem regra explícita (`scan/scans.json`); com `--no-verify` |
| Benchmark | PASS | nenhuma regressão mediana ≥ 20% (`bench/benchmark.json`) |
| Windows nativo (PD-001) | BLOQUEADO | não há Windows nesta sessão; `scripts/verify_windows.py` nunca rodou em Windows |
| AT-05 | PARCIAL | parte G01 (pausa, retomada, cancelamento) passa; timeout real de decisor é G02 |
| AT-06 | PASS em Linux | morte real de processo e recuperação (`control/control-tests.xml`, `control/stress.json`) |
| AT-10 | PARCIAL | export e verificação em processo novo; não há importação (G06) |
| G01-C01 a C04, C06 | PASS em Linux | `control/control-tests.xml` (59 testes, 484 subtestes), `release/tests.xml` |
| G01-C05 | PASS no escopo scripted | idem; timeout só simulado |
| G01-C07 | PASS | `protected` em `control/g01.json`: nenhum arquivo protegido mudou |
| G01-C08 | PASS | gates 2 e 3 acima |

## Números
- Gate release: 141 testes, 30.783 subtestes, 0 falhas, 0 pulados.
- Gate G01: 3 manifestos com 23 pausas iguais à corrida contínua; 14 casos de estresse com 13 processos mortos; 30/30 mutações.
- Cobertura de ramos: o gate release mede `domain.py` (100%). Em processo, `control.py` 45/46 e os demais módulos críticos 100%. No `src` inteiro, 265/298 (88,9%): a CLI roda em subprocesso, que essa medição não conta.

### Mutation score (mutmut 3.10.0, escopo congelado antes do primeiro resultado)
| Módulo | Mutantes | Detectados | Sobreviventes | Equivalentes | Bruto | Ajustado |
| --- | --- | --- | --- | --- | --- | --- |
| `domain.py` | 855 | 854 | 1 | 1 | 99,88% | 100% |
| `scheduler.py` | 413 | 403 | 10 | 10 | 97,58% | 100% |
| `ledger.py` | 343 | 315 | 28 | 27 | 91,84% | 99,68% |
| `control.py` | 574 | 556 | 18 | 15 | 96,86% | 99,46% |
| `manifest.py` | 250 | 248 | 2 | 2 | 99,20% | 100% |
| **Crítico** | **2435** | **2376** | **59** | **55** | **97,58%** | **99,83%** |
| `control_cli.py` (à parte) | 312 | 65 | 217 + 30 sem teste | 0 | 20,83% | 20,83% |
| `__main__.py` (à parte) | 348 | 43 | 305 | 0 | 12,36% | 12,36% |

Nenhum timeout, suspeito ou não executado. Desmarcado só `Boundaries::test_imports_stay_local`, só na medição.

- Cada sobrevivente, com ID, diff, veredito e análise: `mutation/undetected-mutants.json`. Os vereditos: `mutation/classification.json`, gerado por regras (`classify_survivors.py.txt`). Premissas dos equivalentes, executadas: `equivalence-checks.txt`.
- As 4 lacunas aceitas do escopo crítico: três trocas do argumento `uri` em `_require_controlled`, invisíveis neste SQLite (compilado com `USE_URI`), e o prazo padrão de 5 s do ledger P0, que nenhum contrato fixa.
- CLI: o mutmut só escolhe testes que executaram a função dentro do próprio processo; a CLI é testada por subprocesso. Os 552 foram classificados em bloco, **não** um a um. As regras novas da CLI têm as mutações K29 e K30.
- Uma equivalência exige julgamento do revisor: `>=` para `>` no prazo do lock (só difere se o relógio devolver exatamente o prazo).

### Como o score foi alcançado
Duas execuções anteriores, em SHAs antigos, são só histórico. A primeira parou no limite de tempo em 2.163 de 3.095 mutantes (todos os módulos) e, retomada, foi interrompida em 2.243 quando se viu que o cache de bytecode desligado tornava cada sobrevivente muito lento; não produziu score. A segunda, completa, em `78145c3`, deu 96,34% bruto no escopo crítico, com 89 sobreviventes. A análise das duas levou a testes de comportamento novos (`test_domain_rules.py`, `test_domain_validation.py`, `test_control_locks.py`, `test_rejection_reasons.py` e, depois da segunda, `test_canonical_contract.py`). Lacunas que eles fecharam: tipo errado em campo de ação, corrida truncada declarada cancelada, evento após conclusão, runner substituído que não para, escrita que deixa de esperar o outro escritor, texto não ASCII escapado no hash, `NaN` aceito e a rodada 1000 recusada. Nenhuma revelou defeito no código do produto, que não mudou por causa delas.

### Benchmark
7 repetições por caso mais uma rodada de aquecimento descartada, base e candidato alternados. Mediana em ms.

| Caso | Histórico | Base `17a2fa4` | Candidato | Variação |
| --- | --- | --- | --- | --- |
| `run_scripted` | 19 / 700 | 2,501 / 84,152 | 2,497 / 84,144 | -0,2% / -0,0% |
| `replay` | 19 / 700 | 2,825 / 94,019 | 2,837 / 95,264 | +0,4% / +1,3% |
| `Ledger.append` | 19 / 700 | 4,596 / 113,364 | 4,790 / 114,129 | +4,2% / +0,7% |
| `Ledger.load` | 19 / 700 | 3,270 / 110,493 | 3,323 / 110,311 | +1,6% / -0,2% |

Linha de base sem equivalente na `main`, nas posições 1 / 100 / 700: `advance` 2,0 / 21,0 / 120,1; `pause` 2,4 / 36,9 / 237,7; `resume` 2,3 / 35,7 / 234,1; `export` 1,4 / 31,9 / 214,1; `check-export` 0,9 / 15,4 / 103,1.

## Resultados de SHAs anteriores
São histórico, não prova. Em `61e7cc5` os gates passaram, mas a varredura de segredos acusou o próprio pino de versão do script; a correção gerou `024a4b1`, e tudo foi executado de novo.
