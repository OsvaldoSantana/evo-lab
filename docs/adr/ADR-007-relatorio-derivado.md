# ADR-007 — Relatório derivado `evo-report/1`
Estado: **proposto**; sem revisão independente. Contrato: `contracts/CONTROL_G01.md` revisões 8 a 10, §11. Requisitos: MD-001 §06 e §09 (MD-10, MD-13, MD-14, MD-17 na matriz; MD-30, `rules_hash`, a criar na 012-B). Este ADR não marca nenhum deles como atendido.

## Contexto
O §06 lista campos mínimos por entidade e manda a exportação incluir manifesto, eventos, respostas de ação, tarefas, hashes, métricas e versões de dependências. O evento gravado (v1) tem outros nomes, o produto só calculava o `score` (uma contagem) e nada registrava versões.

## Decisão
1. Um documento novo, derivado, gerado sob demanda a partir do envelope verificado (`evo-control-export/1`), que vai inteiro dentro dele. Nada gravado muda.
2. Os nomes do §06 são uma **projeção**. É uma interpretação: o §06 lista campos mínimos, não nomes de coluna, e nenhum campo deixa de existir. `check-report` recalcula a projeção a partir do `export` que vai dentro, então uma projeção que divirja do evento é recusada.
3. `verified_with`, não `environment`: uma execução pode ser pausada numa máquina e retomada em outra, então só se declara o ambiente da verificação.
4. Timeout reconhecido pela ação exata, na projeção. Limite declarado na §11.2 para o G02.
5. `verified_with.rules_hash` (revisão 10): o §06 pede `rules_hash` em `run`, as regras existem (`src/evo/domain.py`) e nenhum outro campo as identifica. `manifest_hash` não as cobre, e `evo-control/1` é um rótulo que não muda com elas. O valor é o SHA-256 do texto com quebras LF, calculado ao gerar o relatório. Pela mesma razão da decisão 3, são as regras da **verificação**, não as da execução.
6. O identificador continua `evo-report/1`, embora as chaves de `verified_with` mudem: nenhuma versão foi homologada nem publicada como formato estável. Relatório anterior é recusado e gerado de novo a partir do banco. Depois da homologação do G01, mudar as chaves exige identificador novo.
7. `runtime_dependencies` aceita só nome de pacote e, opcionalmente, especificadores de versão, para não caber caminho, usuário nem máquina. Só o nome não serviria, porque o §06 pede versões. A lista hoje é vazia; a primeira dependência de execução exigirá a versão efetiva, e não só a faixa.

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
| run: rules_hash | `verified_with.rules_hash` |

Custo de execução (§09) não está aqui: é do 012-B.

## Alternativas rejeitadas
- **Renomear campos do evento gravado:** quebraria hashes, v1, schemas e bancos.
- **Gravar versões na execução:** uma única versão poderia ser falsa (decisão 3).
- **`rules_hash` constante no código:** ficaria velho sem aviso quando as regras mudassem.
- **`rules_hash` dos bytes do arquivo:** um checkout com CRLF daria outro valor para as mesmas regras.
- **Razões como número de ponto flutuante:** arredondamento e `1` versus `1.0`; numerador e denominador são exatos.

## Consequências e rollback
Só código e comandos novos (`src/evo/report.py`, `report`, `check-report`). Reverter remove os dois comandos; bancos e exports anteriores não dependem deles. Reverter só a revisão 10 faz `check-report` recusar os relatórios que trazem `rules_hash`. Mudança de definição de métrica exige novo `definition_version`.
