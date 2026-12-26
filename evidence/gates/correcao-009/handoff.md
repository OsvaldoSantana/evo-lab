# EVO-PROMPT-009 — handoff das etapas 1 e 2
26/12/2026 (UTC). Base `main` 9af46a21380e47ff0d68bc3238ebbfb29c3dff3d (árvore 42aa26be4e85fed8936847a7b454084f4efab464, sem avanço). Branch `claude/g01-correcoes`. **Parado antes da etapa 3**, aguardando H1 independente e liberação do gestor. Execução do autor; nada aqui é aprovação. Esta missão não homologa o G01.

## SHAs
| SHA | Conteúdo |
| --- | --- |
| ba6815f | testes novos, que falham na base |
| 40294089d00da3f637d8e13e270870109036c2ec | correção de A e B (gates da etapa 1) |
| a89a6e2 | evidência da etapa 1 |
| 7c1da8f78e79b5f28bc96f20600a9da23b9f4da8 | ADR-005 e contrato revisão 4 (gates da etapa 2) |

## Gates, em clone limpo de cada SHA
| Etapa | release | G01 | varredura |
| --- | --- | --- | --- |
| 1 (4029408) | exit 0: 170 testes, 30.858 subtestes | exit 0: 59 testes, 30/30 mutações | exit 0: 0 sem regra |
| 2 (7c1da8f) | exit 0: 170 testes, 30.858 subtestes | exit 0: 59 testes, 30/30 mutações | exit 0: 0 sem regra |

Comandos: `etapa1/commands.txt`, `etapa2/commands.txt`. O commit deste handoff vem depois desses SHAs e só acrescenta documentos; o resultado dos gates sobre o HEAD publicado está no PR.

## Defeitos
| | Antes (9af46a2) | Depois (4029408) |
| --- | --- | --- |
| A, NC-G01-01 (média): `ledger-check` com `true` ou `1.0` no lugar de `1` em ação recusada | exit 0, `verified_ledger: true` | exit 2, `EVO: ledger differs from saved run` |
| B, NC-D00-B (baixa): 100.000 listas aninhadas em `replay`, `ledger-check`, `demo` | exit 1, traceback `RecursionError` | exit 2, `EVO: input JSON is nested too deeply` |
| JZ-01 (média): comparação sem teste negativo | removida, 164 testes passam | removida, o arquivo novo falha |

- A comparação de `demo` tinha o mesmo defeito e foi corrigida. O teste usa um gatilho SQLite que retipa o registro durante a gravação.
- B também ocorria entre 500 e 990 níveis no `demo` (o parser aceita, o `deepcopy` estoura); coberto por teste próprio.
- Nenhuma troca alterou ação aceita, estado, escore ou hash (o teste exige `replay` com os mesmos valores antes de cada recusa). O achado **não** sobe para ALTO.
- Não mudaram: formato, contrato P0, export, envelope. O v1 isolado continua sem prender o conteúdo de ações recusadas (`CONTROL_G01.md` §6).

## Etapa 2
`docs/adr/ADR-005-checkpoint-por-rodada.md` e `contracts/CONTROL_G01.md` §9 (com exemplos). Sem código. A revisão H1 deve responder:
1. Repetir em `control.py` o consumo do RNG, ou ampliar o escopo para um helper em `scheduler.py`?
2. Rodada aberta em `complete`/`cancelled` sem checkpoint: aceito?
3. `demo`/P0 sem controle fica sem checkpoint: o titular concede a exceção (saída de JZ-02) ou exige outra solução?
4. Registros controlados antigos continuam operáveis sem checkpoint: aceito?

## Limites
- Tudo em Linux, Python 3.12. A mudança em `src/` exige novo Windows no candidato de homologação; nada foi disparado.
- Mutation score e benchmark não foram refeitos (são da etapa 3); `__main__.py` fica fora do escopo crítico medido.
- O custo do checkpoint no ADR é estimativa de protótipo descartável, não benchmark.
- Matriz: a linha MD-11 não existe na base (está no PR #28, não integrado); nada alterado. STATUS não foi editado.
- A política de repositório público proposta no PR #28 também veta `Co-Authored-By`; os commits desta branch o usam, como o histórico da `main`, e a missão veta apenas `Claude-Session`. Decisão do gestor antes do merge.
