# Changelog
Uma entrada por pacote entregue. O SHA é o do último commit de código ou conteúdo do pacote. Entradas marcadas **(retroativa)** foram escritas em 25/12/2026 a partir do Git e dos relatórios em `evidence/`, não na data da entrega. "Entregue" não quer dizer aceito.

## G01 — registro durável de falha de E/S (EVO-PROMPT-019-B, B1 e B2) — 01/01/2027
- Falha de E/S em `control start, resume, pause, cancel, status, export, report` e em `demo --database` deixa uma linha JSON em `<BANCO>.incidents.jsonl` e em stderr (`contracts/CONTROL_G01.md` revisão 10, §12). É diagnóstico: nenhuma operação o lê. Banco com `SQLITE_CORRUPT` também deixa registro.
- Nome de banco ou de saída terminado em `.incidents.jsonl` é recusado; laço de atalhos vira recusa sem traceback; a conferência final do `demo` não cria outro banco no lugar do que sumiu.
- `src/evo/incidents.py` entra em `CRITICAL` do medidor de mutação; a medição completa não rodou. Matriz: MD-22, sem mudança de status.
- O contrato está à frente do código em três pontos, listados no `STATUS.md`.
- Situação: execução só do autor; QA, julgamento e Windows pendentes. Evidência: `evidence/gates/correcao-019b/`.

## G01 — testes e varredura ignoram `GIT_DIR` (EVO-PROMPT-019-C) — 26/12/2026 — `fca5fb7` (código)
- Com `GIT_DIR` no ambiente, três arquivos de teste gravavam no repositório apontado e `scan_g01.py` varria esse repositório. Os testes retiram as variáveis `GIT_*` e `scan_g01.git` roda sem elas. O produto não muda.
- Adendos 1 e 2: os gates, o benchmark e o medidor de mutação também chamam o Git sem `GIT_*`; o medidor volta a coletar (copia `contracts/`); `clean_tree` e o medidor recusam arquivo marcado `assume-unchanged` ou `skip-worktree`. Código em `752be6f`; a pontuação de mutação completa não rodou.
- Situação: execução só do autor; revisão, julgamento e Windows pendentes. Evidência: `evidence/gates/G01/git-env-019c/`.

## G01 — verificação independente do relatório (EVO-PROMPT-019-A2) — 26/12/2026
- Novo comando `control check-report ARQUIVO [--expect-manifest HASH]`, sem banco: confere o export pelas regras do `check-export`, recalcula `events` e `metrics` e compara em JSON canônico; de `verified_with`, só a forma (ADR-007, `contracts/CONTROL_G01.md` revisão 9, §11.1).
- `src/evo/report.py` entra em `CRITICAL` do medidor de mutação; a medição completa não rodou.
- Matriz: teste e evidência em MD-10, MD-13, MD-14 e MD-17, teste e observação no AT-10; nenhum status muda.
- Situação: execução só do autor; QA, julgamento e Windows pendentes. Evidência: `evidence/gates/correcao-019a2/`.

## G01 — relatório derivado, primeira parte (EVO-PROMPT-019-A1) — 26/12/2026
- Novo comando `control report`: documento `evo-report/1` de uma execução terminal, com o envelope exportado, eventos com os nomes do MD-001 §06, métricas do §09 e `verified_with` (ADR-007, `contracts/CONTROL_G01.md` revisão 8, §11). Nada gravado muda.
- A verificação independente do relatório ainda não existe: até ela, o relatório não é evidência.
- Situação: execução só do autor; QA, julgamento e Windows pendentes; nenhum requisito fechado. Evidência: `evidence/gates/correcao-019a1/`.

## G01 — término programado do `demo` com fencing (EVO-PROMPT-017) — 26/12/2026 — `74600e8` (código), PR #32
- QA015-01: com `--stop-after`, um `demo` pausado, cancelado ou substituído depois do último evento encerrava a execução mesmo assim. O término agora é `Controller.finish`, que só grava com o `epoch` e a posição do próprio runner (`contracts/CONTROL_G01.md` revisão 7, §9.3).
- Sem mudança de esquema, registro, saída ou export.
- Situação: execução só do autor; reteste independente e Windows pendentes. Evidência: `evidence/gates/correcao-017/`.

## G01 — correção do parecer independente do 009-A (EVO-PROMPT-015) — 26/12/2026 — `ac1ba5c` (código), sucessor do PR #29
- Uma ação proposta tem no máximo 1.000 contêineres aninhados em todos os comandos e bibliotecas, conferidos antes de gravar (ADR-006, `contracts/CONTROL_G01.md` §10). O que é aceito pode ser consultado, pausado, retomado, cancelado e exportado; execuções paradas por versões anteriores voltam a ser operáveis.
- `demo --database` pausado, cancelado ou substituído por outro runner informa a causa; o contrato registra o prazo de lock de 30 s.
- Banco SQLite em UTF-16 volta a funcionar.
- Situação: execução só do autor; revisão independente e Windows pendentes. Evidência: `evidence/gates/correcao-015/`.

## G01 — correções e checkpoint por rodada (EVO-PROMPT-009 e 009-A) — 26/12/2026 — `a0580ee` (código), PR #29
- `ledger-check` e `demo` comparam JSON canônico (`true` e `1.0` deixam de passar por `1`); entrada aninhada demais vira recusa com mensagem, sem traceback.
- O evento que fecha uma rodada grava, na mesma transação, um checkpoint derivado; todo comando de controle o confere (ADR-005, `contracts/CONTROL_G01.md` §9). `demo --database` passa a gravar pelo controlador; a saída e o export do `demo` não mudam.
- Registros controlados antigos seguem operáveis, sem checkpoint. O código anterior recusa operar um registro novo.
- Situação: execução só do autor; revisão independente e Windows pendentes. Evidência: `evidence/gates/correcao-009/`.

## Correção 010 — ressalvas de D00/D01 — 25/12/2026 — `6d8b4d1` (código), `f80a88b` (documentos), PR #28
- Varredura de segredos: os hashes de `contracts/examples/` e de `findings/repro.txt` só são explicados por campo, lugar e valor recalculado; casos negativos para hash e credencial plantados. Somente `scripts/` e `tests/`; `src/` sem mudança.
- Documentos: política do repositório público, ambientes atualizado, ODD versão 0, este changelog e correções na matriz.
- Situação: sem revisão independente.

## D00/D01 — documentação e contratos (EVO-PROMPT-003) — 25/12/2026 — `6942fdd` **(retroativa)**
- JSON Schema v1, exemplos, `scripts/check_schemas.py`, ADR-003, matriz `docs/traceability.csv` e documentos em `docs/development/`. Nenhum comportamento do produto mudou.
- Situação: PR #28 em rascunho; D00 e D01 não aceitos.

## G01 — correções do reteste (EVO-PROMPT-004) — 25/12/2026 — `a4957c7` **(retroativa)**
- W-01, W-02 (fechamento de arquivos e relatório no Windows) e SEC-01 (regra de segredos exige campo, lugar e valor).
- Depois da entrega: `verify_windows.py` passou em `b6c6b1f` num runner Windows Server 2025 (execução 51863875306 do GitHub Actions).
- Situação: integrado à `main` em `9af46a2` (PR #2, 25/12/2026); G01 não homologado. Evidência: `evidence/gates/G01/a4957c7/`.

## G01 — pendências do PR #2 — 25/12/2026 — `024a4b1` **(retroativa)**
- Export vinculado ao plano e ao limite (ADR-002), ator e rodada testados contra a seed, árvore examinada por inteiro; medições de mutação, dependências, segredos e benchmark.
- Evidência: `evidence/gates/G01/024a4b1/`.

## G01 — candidato de controle do operador — 25/12/2026 — `51a4a90` **(retroativa)**
- `evo control`: pausa, retomada, cancelamento e recuperação após falha de processo (ADR-001, `contracts/CONTROL_G01.md`).
- Evidência: `evidence/gates/G01/ACCEPTANCE_G01_CANDIDATE.md`.

## R01-pre — fundação P0 — 23/12/2026 — `17a2fa4` (PR #1, integrado à `main`) **(retroativa)**
- Motor determinista, scheduler scripted, replay, ledger SQLite, CLI `demo`, oráculo independente e gate `verify.py`.
- Evidência: `evidence/gates/ACCEPTANCE_R01_PRE.md`.
