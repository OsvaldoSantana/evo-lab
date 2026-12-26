# Handoff — EVO-PROMPT-003, fechamento de D00 e D01 (#3, #4), 25/12/2026
Autor: um único executor de IA. **Nada aqui está aprovado**: os status são declarações do autor, a revisar por outra sessão.

## SHAs
| O quê | SHA |
| --- | --- |
| Base (`claude/practical-pasteur-qw797z`, PR #2) | `b6c6b1f4e94a6488c3576bb38112eb989062c6c5` |
| main | `17a2fa43292562ecb925967e9691609735f27844` |
| Conteúdo verificado | `6942fdd3112886b75637b42919345be5cb9d028e` |
| HEAD final | o HEAD do PR #28 (acrescenta só este handoff e evidências); o resultado dos gates nele está no corpo do PR |

O PR #2 não avançou durante a execução. Nada foi integrado nem publicado na branch dele.

## Itens
| Item | Entrega | Status | Ressalva |
| --- | --- | --- | --- |
| 1 | `docs/development/inventario.md` | PASS | PC do operador inteiro N/D; o requisito de capacidade do equipamento do PD-001 §14 segue sem atendimento |
| 2 | `docs/development/ambientes.md` | PASS | `main` sem proteção (HTTP 403 pelo plano); nome do plano e permissões de Actions N/D |
| 3 | `docs/development/dependencias.md` | PASS | licenças dos metadados, sem revisão jurídica; transitivas de `--with` não fixadas; CPython, uv, Git, SQLite e gh N/D |
| 4 | `docs/development/modelos.md` | PARCIAL | identificadores de modelo omitidos: a plataforma desta sessão não permite gravá-los em arquivo publicado |
| 5 | `.github/ISSUE_TEMPLATE/cartao-de-trabalho.md` | PASS | renderização na interface do GitHub não conferida |
| 6 | `docs/development/decisao-d00-d01.md` | PASS | registro retroativo, dito no texto |
| 7 | `docs/adr/ADR-003-baseline-contratos.md` | PASS | estado "proposto" |
| 8 | `contracts/schemas/v1/` (8 arquivos) | PASS | `1.0` passa no schema e o motor recusa; diferença registrada |
| 9 | `contracts/examples/` | PASS | 7 tipos aceitos e 13 códigos de rejeição; 24 casos de motor |
| 10 | `scripts/check_schemas.py` com `jsonschema==4.26.0` | PASS | não faz parte de `verify.py` nem de `verify_g01.py` |
| 11 | `docs/traceability.csv` | PASS | 74 linhas: 32 PASS, 25 PARCIAL, 17 NAO_EXECUTADO |

## Critérios de aceite
| Critério | Resultado |
| --- | --- |
| Requisitos de P0/G01 com critério, teste e evidência, ou status não PASS declarado | atendido na matriz; o limite estrito do PIT-001 §06 (LIM-01) está PARCIAL |
| Invariante aplicável com caso positivo e negativo | INV-01 a 05 e 07 a 10 têm os dois; INV-06, 11 e 12 são de fases futuras |
| Caminhos da matriz existem | conferido por script, incluindo os nomes de classe e método dos testes |
| `check_schemas.py` exit 0 e exit diferente de 0 com exemplo corrompido | atendido (0 e 1); outras seis sabotagens também saíram com erro |
| Diff só em arquivos permitidos | atendido |
| `verify.py --profile release` e `verify_g01.py` em clone limpo | exit 0 no conteúdo; SHA final no corpo do PR |
| `scan_g01.py` | executado; **exit 1** por hashes sem regra, listados abaixo |
| Inventário sem segredo, nome de máquina, usuário, série ou IP | atendido por inspeção |

## Comandos e exit codes
Conteúdo `6942fdd`, clone limpo (`conteudo-6942fdd/`):

```
release | 2026-12-25T23:09:17Z | exit 0 | uv run -q --locked python scripts/verify.py --profile release --output <tmp>/out-c/release
g01 | 2026-12-25T23:12:10Z | exit 0 | uv run -q --locked python scripts/verify_g01.py --output <tmp>/out-c/control
schemas | 2026-12-25T23:12:16Z | exit 0 | uv run -q --locked --with jsonschema==4.26.0 python scripts/check_schemas.py
schemas-corrompido | 2026-12-25T23:12:21Z | exit 1 | uv run -q --locked --with jsonschema==4.26.0 python scripts/check_schemas.py --examples <tmp>/corrupt
diffstat | 2026-12-25T23:12:21Z | exit 0 | git diff --stat b6c6b1f4e94a6488c3576bb38112eb989062c6c5 HEAD
```
Release: 164 testes e 30.815 subtestes, 100% de ramos do kernel, 12/12 mutações críticas. G01: 59 testes e 484 subtestes, 30/30 mutações.

Base `b6c6b1f`, clone limpo (`base-b6c6b1f/`):

| Comando | Exit |
| --- | --- |
| `uv sync --locked`; `verify.py --profile release`; `verify_g01.py` | 0 |
| `bench_g01.py` (7 repetições) | 0, com alerta |
| `bench_g01.py --repetitions 15`, máquina ociosa | 0, sem alerta |
| `measure_mutation.py` com `mutmut==3.10.0` | 0 |

Varredura em `922225a` (`scan/`): `scan_g01.py` exit 1; dependências PASS, segredos FAIL.

## Achados
Detalhe e reprodução em `findings/`. Nenhum crítico ou alto na avaliação do autor.

1. **A, média:** `ledger-check` declara verificado um arquivo que troca `1` por `true` ou `1.0` dentro de ação recusada. Está em `src/evo/__main__.py`, que fica fora do escopo crítico da mutação e marca 12,36%.
2. **B, baixa:** `replay` com JSON muito aninhado termina em traceback e exit 1.
3. **Varredura de segredos vermelha:** consequência desta entrega; ver abaixo. Se o PR for integrado assim, `scan_g01.py` passa a falhar também na linha principal.
4. **Sem checkpoint por rodada** (MD-001 §05.2); o ADR-001, ainda proposto, usa replay.
5. Outras diferenças entre documentos e código estão em `findings/README.md`.

## Benchmark
A primeira execução deu alerta em `run_scripted/long`: 87,3 para 134,3 ms (+53,8%). A repetição, com a máquina ociosa, deu +14,3% e nenhum alerta. Nela os casos variaram de -26,7% a +14,3%, o que mostra ruído grande nesta máquina. Comandos leves do autor rodaram durante a primeira. O `src/` é idêntico ao de `024a4b1`, cuja medição não teve alerta, e a refatoração do `scheduler.py` contra a main não muda o trabalho por evento. **Inconclusivo**: LIM-15 fica PARCIAL.

## Hashes não explicados pela varredura
85 na árvore e 85 no histórico. Todos são valores de 64 caracteres hexadecimais em campos `previous_hash`, `state_hash`, `final_hash` ou `manifest_hash`: saída do motor, zeros ou maiúsculas colocados de propósito em exemplos inválidos. Conferência em `scan/conferencia_achados.py` e `.txt`. O script não foi alterado e nenhum valor foi disfarçado.

`…/` = `contracts/examples/`

| Arquivo | Linhas |
| --- | --- |
| `…/invalid_engine/control-export/manifest-hash-mismatch.json` | 74, 75, 94 |
| `…/invalid_engine/control-export/plan-for-unknown-actor.json` | 25, 75, 76, 95 |
| `…/invalid_engine/control-export/plans-differ-from-events.json` | 10, 60, 61, 80 |
| `…/invalid_engine/run/event-removed.json` | 50, 51, 89 |
| `…/invalid_engine/run/final-hash.json` | 50, 51, 70 |
| `…/invalid_engine/run/seq-float.json` | 50, 51, 70 |
| `…/invalid_schema/control-export/complete-with-stop-after.json` | 24, 74, 75, 94 |
| `…/invalid_schema/control-export/missing-manifest-hash.json` | 73, 74, 93 |
| `…/invalid_schema/control-export/wrong-format.json` | 24, 74, 75, 94 |
| `…/invalid_schema/event/accepted-invalid-action.json` | 13 |
| `…/invalid_schema/event/missing-previous-hash.json` | 14 |
| `…/invalid_schema/event/result-type-differs-from-action.json` | 14, 15 |
| `…/invalid_schema/event/seq-zero.json` | 14, 15 |
| `…/invalid_schema/event/uppercase-hash.json` | 14, 15 |
| `…/invalid_schema/run/bad-stop-reason.json` | 50, 51, 70 |
| `…/invalid_schema/run/cancelled-without-stop-after.json` | 50, 51 |
| `…/invalid_schema/run/extra-key.json` | 50, 51, 70 |
| `…/invalid_schema/run/max-rounds-1001.json` | 49 |
| `…/valid/control-export/cancelled.json` | 24, 74, 75 |
| `…/valid/control-export/complete.json` | 24, 74, 75, 94 |
| `…/valid/control-export/limit.json` | 10, 59 |
| `…/valid/event/accepted.json` | 14, 15 |
| `…/valid/event/rejected-unknown-action.json` | 13 |
| `…/valid/run/cancelled.json` | 50, 51 |
| `…/valid/run/complete-with-unused-stop-after.json` | 50, 51, 70 |
| `…/valid/run/complete.json` | 50, 51, 70 |
| `…/valid/run/limit.json` | 49 |
| `…/valid/run/p0-seed42.json` | 77, 78, 94, 111, 127, 158, 174, 190, 207, 239, 256, 272, 288, 304, 370 |
| `evidence/gates/D00-D01/findings/repro.txt` | 8 |

Só no histórico: {'evidence/gates/p0_run.json': 15}

Os 15 de `evidence/gates/p0_run.json` aparecem porque `…/valid/run/p0-seed42.json` é byte a byte igual a ele, e o script exige explicação em todos os caminhos do mesmo conteúdo.

## Limites do que foi verificado
- Windows nativo: não executado. PC do operador: N/D.
- Tudo rodou em um contêiner Linux, por quem escreveu os documentos.
- As licenças vêm de metadados; a auditoria de vulnerabilidades vale para a base consultada em 25/12/2026.
- A classificação de mutantes equivalentes é a de `024a4b1`, julgada pelo autor daquele candidato.
- Os schemas descrevem o comportamento atual; a varredura do verificador é amostral (60 execuções, 1.066 eventos).
- MD-001, PD-001 e PIT-001 foram lidos no Notion em 25/12/2026.
- O PD-001 §06 previa autor e revisor diferentes para D00 e D01; um só executor escreveu os dois. Sugestão: revisão por outra ferramenta ou família de modelo.

## Decisões que cabem ao gestor
1. Como tratar os hashes dos exemplos na varredura: exige missão que altere `scripts/`.
2. Corrigir os achados A e B em missão própria.
3. Checkpoint por rodada: implementar ou aceitar o replay.
4. Incluir `check_schemas.py` em um gate.
5. Protocolo ODD e changelog pedidos pelo MD-001.
