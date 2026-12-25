# Handoff G01 — correções do reteste, EVO-PROMPT-004 (25/12/2026)
- Branch `claude/practical-pasteur-qw797z`, PR #2 em rascunho. Base `17a2fa4`. Partida: `8315ef6`. **Código testado: `a4957c7`**; depois dele só documentos e evidências. `src/` idêntico ao de `8315ef6`.
- Concluído: W-01, W-02, SEC-01; gates, varreduras e mutação repetidos. Detalhe: `evidence/gates/G01/a4957c7/README.md`. Benchmark: o de `024a4b1`.
- **Não executado:** Windows nativo (PD-001).
- Falhas reproduzíveis abertas: nenhuma conhecida.
- Para o revisor: as regras novas de `scripts/scan_g01.py` e suas duas exceções por valor exato; a pausa do coletor de lixo na guarda de arquivos abertos.
- Reteste, em clone limpo do HEAD do PR: `uv sync --locked`, `scripts/verify.py --profile release`, `scripts/verify_g01.py`, nessa ordem.
- Pacote do Windows, merge, saída de rascunho e homologação são do gestor. Não iniciar EVO-02.
