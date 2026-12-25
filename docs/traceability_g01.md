# G01 — matriz requisito → teste → evidência
Testes propostos antes do código. Resultados só entram no relatório de aceite, por SHA.

| ID | Requisito | Contrato | Ensaio proposto (`tests/test_control.py`, salvo indicação) | Evidência |
| --- | --- | --- | --- | --- |
| G01-C01 | AT-05, INV-09 | §3 | CLI real `start --step` em um processo e `pause` em outro, após k eventos confirmados; liberar o runner e comparar o conteúdo do banco. Pausa com transação aberta não confirma; após o commit, contabiliza o evento. Prazo de lock esgotado = não confirmado, nada gravado. Pausa contra runner livre em schedule de 4.000 oportunidades, após o 1º evento, com posição < total. `status` em laço não derruba o runner | JUnit |
| G01-C02 | AT-05/10, INV-08 | §4 | Pausa em cada uma das 19 posições da seed 42 e em outras seeds; várias pausas na mesma corrida; reabrir; retomar; export igual a `run_scripted` | JUnit, `replay-checks.json` |
| G01-C03 | AT-05/06, INV-05 | §2, §3 | Posições 0, 4 e 18; tabela de transições completa; máquina de estados Hypothesis contra modelo simples; runner antigo barrado por `epoch` | JUnit |
| G01-C04 | AT-06, INV-07 | §3, §4 | Processo morto com SIGKILL antes da transação, depois de cada uma das 3 escritas e após o commit; variante com spill de cache e hot journal comprovado; entre as duas escritas de `start`; antes e depois do commit de `pause`, `resume` e `cancel`; EOF em `--step`. Reabrir, comparar, recuperar e terminar igual à contínua | JUnit |
| G01-C05 | AT-05/06, INV-09 | §2, §6 | Cancelar, limite e conclusão persistem após reabrir; comandos e `Ledger.append` bloqueados; timeout simulado consome a oportunidade | JUnit |
| G01-C06 | AT-04/10 | §5, §6 | Corrupção isolada de cada campo (inclusive `cancelled→running` e `epoch` menor), versão desconhecida, tipos trocados que sobrevivam à afinidade do SQLite, `1`/`true` em proposta, plano/seed/evento alterados, último evento apagado, run_id errado, execução v1; caminho inexistente não cria arquivo e banco v1 não muda; prefixo não exportável; `replay` rejeita `status`; `export` não sobrescreve; `ledger-check` do export | JUnit |
| G01-C07 | AT-01…04 | — | Suíte existente sem alteração; demo seed 42; diff vazio em domínio, oráculo, fixtures e contratos v1; imports externos ausentes | `verification.json` |
| G01-C08 | PIT-001 §06 | — | `scripts/verify.py --profile release`; `scripts/verify_g01.py` com mutações selecionadas do controlador | `verification.json`, `g01.json` |

## Pendências do reteste (PR #2)
| ID | Requisito | Contrato | Ensaio | Evidência |
| --- | --- | --- | --- | --- |
| IR-01 | Ator e rodada de cada evento conferidos contra a seed | §6 | `test_control.py::Integrity::test_actor_order_is_checked_against_the_seed`; mutação K19 | JUnit, `g01.json` |
| IR-02 | Árvore examinada por inteiro; só evidência nova não rastreada é tolerada | — | `test_gate_scripts.py` | JUnit, `g01.json` |
| IR-03 | Export comprova plano e limite com hash guardado fora do banco | §6.1, §6.2 | `test_export.py`; mutações K20–K30; regressão do v1 contra `04c781d` | JUnit, `g01.json` |
| IR-04 | Alteração coerente do banco só é vista com hash externo anterior | §6.2 | `test_export.py` (limites declarados) | JUnit |
| PIT-001 §06 | Mutation score ≥ 85% no escopo crítico, sobreviventes auditados | — | `scripts/measure_mutation.py` | `mutation-score.json`, `undetected-mutants.json` |
| PIT-001 §06 | Dependências e segredos | — | `scripts/scan_g01.py` | `scans.json`, `uv-audit.json` |
| PIT-001 §06 | Desempenho contra a base | — | `scripts/bench_g01.py` | `benchmark.json` |
| PD-001 | Windows nativo | §8 | `scripts/verify_windows.py` | `windows.json` |

AT-10 continua parcial: não há importação para banco (G06).

Resultados por SHA: `evidence/gates/G01/024a4b1/README.md`; correções W-01, W-02 e SEC-01: `evidence/gates/G01/a4957c7/README.md`.
