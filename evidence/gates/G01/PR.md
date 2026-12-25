# G01: pausa, retomada e cancelamento controlados pelo operador

## Cartão / requisito
AT-05 (parte G01), com AT-06 e AT-10. Matriz: `docs/traceability_g01.md`.

## SHA de base e candidato
Base `17a2fa4`. Código testado `51a4a90`; commits seguintes só trazem documentação e evidência.

## Escopo e contratos preservados
- Novo `python -m evo control start|pause|resume|cancel|status|export` (`src/evo/control.py`, `src/evo/control_cli.py`).
- Cada oportunidade e cada comando é uma transação de escrita no SQLite. O commit da pausa é a confirmação, e o runner relê o estado antes de cada evento.
- O progresso é o prefixo de eventos validado. Manifesto, estado e `epoch` ficam em tabela separada; o evento P0 não mudou.
- `ledger.py` e `scheduler.py`: extração de helpers internos, sem mudança de comportamento. Domínio, oráculo, fixtures, contratos v1, testes existentes, `verify.py` e `uv.lock` sem diff.
- Contrato `contracts/CONTROL_G01.md`, decisão em `docs/adr/ADR-001-controle-operador-g01.md`.

## Testes executados e evidências
Em clones limpos de `51a4a90`: gate release exit 0 (67 testes, 30.424 subtestes, 89/90 ramos, 12/12 mutações) e gate G01 exit 0 (18/18 mutações do controlador, 14 SIGKILLs aleatórios). Relatório: `evidence/gates/G01/ACCEPTANCE_G01_CANDIDATE.md`.

```sh
uv sync --locked
uv run --locked python scripts/verify.py --profile release --output evidence/retest-release
uv run --locked python scripts/verify_g01.py --output evidence/retest-g01
```

## Limitações / riscos
Sem Windows, WAL, queda de energia ou timeout real de decisor (G02). Custo por evento cresce com o histórico. **Rollback:** reverter os commits do PR. O código v1 lê os bancos controlados e continua gravando execuções próprias neles (`51a4a90/cli-and-rollback.log`), mas não consegue avançar uma execução controlada enquanto o trigger `controls_guard` existir.

## Revisão independente e resolução de achados
H1 do contrato: aprovado com condições, 3 altas fechadas antes do código, depois liberado. Revisão final em `7937d35`: aprovado com ressalvas, 3 achados baixos corrigidos em `51a4a90`. **A revisão final foi parcial** (sem execução multiprocesso nem dos gates) e as correções não tiveram reteste independente.

Antes do merge: o integrador roda os dois gates em clone limpo e revisa `git diff 7937d35 51a4a90`. Depois: decisão sobre G01; EVO-02 só após o aceite.
