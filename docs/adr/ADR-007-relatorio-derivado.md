# ADR-007 — Relatório derivado `evo-report/1`
Estado: **proposto**; sem revisão independente. Contrato: `contracts/CONTROL_G01.md` revisão 8, §11. Requisitos: MD-001 §06 e §09 (MD-10, MD-13, MD-14, MD-17 na matriz). Esta primeira parte não fecha nenhum deles.

## Contexto
O §06 lista campos mínimos por entidade e manda a exportação incluir manifesto, eventos, respostas de ação, tarefas, hashes, métricas e versões de dependências. O evento gravado (v1) tem outros nomes, o produto só calculava o `score` (uma contagem) e nada registrava versões.

## Decisão
1. Um documento novo, derivado, gerado sob demanda a partir do envelope verificado (`evo-control-export/1`), que vai inteiro dentro dele. Nada gravado muda.
2. Os nomes do §06 são uma **projeção**. É uma interpretação: o §06 lista campos mínimos, não nomes de coluna, e nenhum campo deixa de existir. A projeção é recalculável a partir do `export` que vai dentro; o comando que confere isso vem na próxima parte e, até lá, o relatório não é evidência (§11.1).
3. `verified_with`, não `environment`: uma execução pode ser pausada numa máquina e retomada em outra, então só se declara o ambiente da verificação.
4. Timeout reconhecido pela ação exata, na projeção. Limite declarado na §11.2 para o G02.

## Equivalência dos nomes do MD-001 §06
| Evento (§06) | `events[]` do relatório | Origem no evento v1 |
| --- | --- | --- |
| run_id | `run_id` | `run_id` do envelope (o evento não o traz) |
| event_id | `event_id` | `seq` |
| round | `round` | `round` |
| turn_id | `turn_id` | `seq` (uma oportunidade por turno; um evento por oportunidade) |
| actor_id | `actor_id` | `actor_id` |
| type | `type` | `result.type`; `TIMEOUT` para a ação exata |
| payload | `payload` | `action` |
| status | `status` | `result.accepted` (`accepted` ou `rejected`) |
| rule_id | `rule_id` | `result.reason`; `TIMEOUT` para a ação exata |
| previous_hash | `previous_hash` | `previous_hash` |
| state_hash | `state_hash` | `state_hash` |

| Outros itens do §06 | No relatório |
| --- | --- |
| metric: metric_name, value, unit, definition_version | `metrics[]`, com esses nomes |
| metric: run_id | `run_id`, uma vez, no topo |
| manifesto | `export.manifest` e `export.manifest_hash` |
| respostas de ação | `export.run.events[].result`; `events[].status` e `rule_id` |
| tarefas | `export.run.scenario.tasks` e `export.run.final_state.tasks` |
| hashes | os do envelope e de cada evento |
| versões de dependências | `verified_with` |

Custo de execução (§09) não está aqui: é do 012-B.

## Alternativas rejeitadas
- **Renomear campos do evento gravado:** quebraria hashes, v1, schemas e bancos.
- **Gravar versões na execução:** uma única versão poderia ser falsa (decisão 3).
- **Razões como número de ponto flutuante:** arredondamento e `1` versus `1.0`; numerador e denominador são exatos.

## Consequências e rollback
Só código e um comando novo (`src/evo/report.py`, `report`). Reverter remove o comando; bancos e exports anteriores não dependem deles. Mudança de definição de métrica exige novo `definition_version`.
