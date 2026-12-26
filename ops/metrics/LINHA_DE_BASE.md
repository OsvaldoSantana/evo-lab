# EVO | Visão operacional (gerada por evo_metrics.py; não editar à mão)

Janela UTC: 2026-12-25T12:57:45Z a 2026-12-26T03:15:59Z (0.60 dia). Eventos efetivos: 55.

**Amostra pequena: p50/p90 com n<10 são só descrição, não previsão.**

## Por PR

| PR | Integrado | Início→merge | Liberação→merge | SHAs entregues | SHAs com HOLD | Aprovado sem retorno | Entrega→revisão | READY→merge |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PR-2 | sim | 10h53 | N/D (liberacao_apos_inicio) | 3 | 2 | não | 21 min, 40 min, 13 min | 12 min |
| PR-28 | sim | 2h03 | 2h22 | 2 | 1 | não | 18 min, 29 min | 2 min |
| PR-29 | aberto | N/D (sem_merge) | N/D (sem_merge) | 2 | 1 | N/D (sem_merge) | 6 min, N/D (sem_revisao) | N/D (sem_merge) |
| PR-30 | sim | 22 min | 28 min | 1 | 0 | sim | 11 min | 3 min |

N/D: `sem_merge` = não integrado; `liberacao_apos_inicio` = released posterior ao started; `sem_revisao` = sem revisão independente.

## Indicadores

- Início→merge (PRs integrados; substituto, não é o lead time do PD): n=3: [22 min, 2h03, 10h53]; p50 2h03, p90 10h53 ⚠ n<10
- Lead time Ready→aceite (PD-001 §12, em horas corridas): N/D (nenhum pacote aceito)
- Pacotes aceitos ao fim da janela: 0 em 0.60 dia; taxa N/D (janela menor que 1 dia). Com decisão registrada: PKG-D00, PKG-D01, PKG-G01.
- PRs integrados: 3. Integração não é homologação.
- Aprovados sem retorno (1ª revisão independente PASS/READY e nenhum HOLD/FAIL): 1/3 (33%)
- Reabertura de pacote aceito: N/D (nenhum pacote aceito)
- Defeitos escapados após merge: 0 registrados; exposição por PR: 3.4, 2.8, 2.1 h. Não é taxa.
- Espera entrega→1ª revisão independente: n=7: [6 min, 11 min, 13 min, 18 min, 21 min, 29 min, 40 min]; p50 18 min, p90 40 min ⚠ n<10
- Espera READY→merge (mesmo head): n=3: [2 min, 3 min, 12 min]; p50 3 min, p90 12 min ⚠ n<10
- Duração ativa (trabalho x ociosidade dentro da sessão): N/D (não registrada).

## Bloqueios

- OPS-BENCH, `g01_nao_homologado`: aberto há 1h13 (censurado no fim da janela)
- PR-2, `prova_windows_ausente`: 2h19
