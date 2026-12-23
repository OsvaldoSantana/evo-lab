# EVO — Relatório de inspeção R01-pre | 23/12/2026
**Commit de código testado em clone limpo:** `d27d70aad3eeedbcc48fa2b65d3fb98c6894c48d`.

## Resultado verificado
- Instalação reproduzida offline via uv.lock em clone limpo, Python 3.12.16.
- Gate `scripts/verify.py --profile release`: PASS; 34 testes, 30.112 subtestes, 0 falhas. Dentre eles 1.000 sequências determinísticas de 30 ações (30.000 transições comparadas a oráculo separado) e propriedades Hypothesis stateful.
- Kernel: 89 de 90 ramos exercitados (98,8889%, acima da meta interna de 90%); 193/194 linhas. Lint, formatação, tipagem em 5 módulos: aprovados. Não confundir cobertura com correção.
- 12/12 mutações críticas selecionadas detectadas; não equivale a mutation score abrangente. Script reexecutável em scripts/check_mutations.py. Fonte não alterada.
- Revisor independente reproduziu 2 não conformidades no scheduler (corrupção de tipos e NaN), corrigidas com testes de regressão; reteste independente aprovado. Veja review.md.
- Demo seed 42: 19 eventos, 1 entrega completa, hash final `f154d45b1f2227060f91651b0d8596d6e54bb0e0d4a76ac7e2f6084a1f3dd25d`, replay e SQLite conferem. Testes reais do CLI com processos novos e PYTHONHASHSEED distintos geraram JSON byte-idêntico. Ledger reaberto e comparado ao manifesto. Teste de reinserção física invertida preserva ordem explícita, e rollback entre as duas escritas foi verificado.

## Matriz de aceite
| ID | Estado | Evidência |
| --- | --- | --- |
| AT-01 | PASS P0 | fixture e oráculo independente |
| AT-02 | PASS P0 | 30.000 passos, propriedades e invariantes |
| AT-03 | PASS P0 | disputa de custódia |
| AT-04 | PASS P0 | replay, hashes, processo independente |
| AT-05 | PARCIAL | limite/cancelamento programado e parada por conclusão; pausa/retomada ao vivo e timeout de LLM não implementados |
| AT-06 | PASS no escopo local | rollback e reabertura; não ensaiada concorrência multiprocesso ou interrupção de processo externo |
| AT-10 | PASS P0 | JSON/ledger, comparação de histórico e estado |
| AT-07..09, AT-11..15 | NÃO EXECUTADOS | fases posteriores, não declará-las atendidas |

## Limites e decisão
P0 executável e gate automatizado release aprovado no escopo R01-pre. G01 integral ainda não homologado: implementar pausa/retomada verificável, verificar encerramento persistente, testar outros ambientes e revisar. Coverage geral e cobertura por arquivo disponíveis no JSON. Testes de dependências/segredos e isolamento de adaptador LLM não foram concluídos. Nenhuma assinatura ou API paga usada. Git local privado; repositório remoto não criado porque GitHub web/CLI não autenticados e conector não oferece criação. Nenhuma CI hospedada. Claude Code/OpenCode não estavam disponíveis; as frentes independentes rodaram como agentes desta sessão, sem alegar provedores distintos.

Evidências geradas em `clean-d27d70a/` são do commit de código identificado acima, não de eventual commit posterior exclusivamente documental. Relatórios anteriores na pasta são preliminares. Para reproduzir, instale com `uv sync --locked`, execute `uv run --locked python scripts/verify.py --profile release --output evidence/retest`.
