# Status — fechamento documental de D00 e D01 (EVO-PROMPT-003), 25/12/2026
Base `b6c6b1f` (PR #2); PR #28 empilhado, em rascunho. Escritos: JSON Schema v1, exemplos, verificador, ADR-003, matriz `docs/traceability.csv` (32 PASS, 25 PARCIAL, 17 NAO_EXECUTADO) e documentos em `docs/development/`. Nenhum comportamento do produto mudou. PC do operador N/D; Windows nativo não executado. **`scan_g01.py` passa a falhar** nesta branch por hashes dos exemplos sem regra, e dois achados de código foram registrados sem correção. **D00, D01 e G01 não aceitos**: falta revisão independente e decisão do gestor. Relatório: evidence/gates/D00-D01/handoff.md. Não iniciar EVO-02. O estado do G01 descrito abaixo não mudou.

# Status — candidato G01, correções do reteste (EVO-PROMPT-004), 25/12/2026
Código `a4957c7` (partida `8315ef6`, `src/` idêntico): W-01, W-02 e SEC-01 corrigidos. Em Linux, em clone limpo: gates release e G01, varreduras e mutação com exit 0. **Windows nativo não executado. G01 não homologado**: falta reteste independente, execução no Windows e decisão do gestor. O limite do ponto de parada foi aceito como declarado (issue #26). Relatório: evidence/gates/G01/a4957c7/README.md. Não iniciar EVO-02.

# Status — candidato G01, pendências do PR #2, 25/12/2026
Código `024a4b1` (base `17a2fa4`): export vinculado ao plano e ao limite (ADR-002), ator e rodada testados contra a seed, árvore examinada por inteiro. Em Linux, em clone limpo: gates release e G01 com exit 0; mutation score crítico de 97,58% bruto; dependências e segredos sem achados; benchmark sem alerta. **Windows nativo bloqueado, não executado. G01 não homologado**: falta reteste independente e decisão do gestor. Relatório: evidence/gates/G01/024a4b1/README.md. Não iniciar EVO-02.

Os registros abaixo são históricos.

# Status — candidato G01, 25/12/2026
Código `51a4a90` (base `17a2fa4`): pausa, retomada, cancelamento e recuperação pelo operador, em `evo control`. Gate release e gate complementar G01 com exit 0 em clones limpos. **G01 não homologado**: falta execução independente dos ensaios multiprocesso e dos gates, e a decisão do integrador e do proprietário. Timeout real de decisor segue para G02. Relatório: evidence/gates/G01/ACCEPTANCE_G01_CANDIDATE.md. Não iniciar EVO-02.

O registro abaixo é histórico (R01-pre); o PR #1 já foi integrado à main.

# Status — R01-pre, 23/12/2026
Infraestrutura local, kernel, oráculo, scheduler, CLI e ledger construídos. Testes de autor e QA em sessões independentes; Claude Code/OpenCode não estavam instalados, não os contamos como participantes. Frentes com arquivos separados no mesmo workspace, não worktrees independentes. Revisão do scheduler encontrou dois defeitos na validação de replay, corrigidos e retestados. Commit candidato sujeito à execução de `scripts/verify.py --profile release` em checkout limpo. Dependências gratuitas travadas no uv.lock. Nenhum modelo/API, GitHub remoto ou workflow hospedado iniciado nesta etapa. Não declarar G01 completo: pausa/retomada ao vivo e outros limites permanecem. Ver relatório de aceite e evidências finais.

## Inspeção em clone limpo
Commit d27d70a: gate release aprovado, 34 testes, 30.112 subtestes, cobertura de ramos 89/90 e 12/12 mutantes críticos detectados. Registro detalhado: evidence/gates/ACCEPTANCE_R01_PRE.md. G01 integral pendente (AT-05 parcial); não iniciar LLM até resolver. GitHub remoto não criado, sessão requer login. Nenhum gasto de API/CI. 
