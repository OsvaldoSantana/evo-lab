# Handoff G01
- Branch local `claude/practical-pasteur-qw797z`, base `17a2fa4`, código testado `51a4a90`. Sem push, PR ou merge, por instrução do proprietário.
- Decisões: pausa em uma fase por transação SQLite, `epoch`, `control_hash` (ADR-001). H1 liberou o contrato em `42d11b4`.
- Concluído: baseline, contrato, código, dois gates em clone limpo, correção de FR-01…03.
- Falhas reproduzíveis abertas: nenhuma conhecida.
- Restante: reteste independente com execução real; decisão do integrador e do proprietário; publicação autorizada.
- Próximo comando, em clone limpo de `51a4a90`: `uv sync --locked && uv run --locked python scripts/verify_g01.py --output <pasta>`, e `scripts/verify.py --profile release`.
- Não iniciar EVO-02.
