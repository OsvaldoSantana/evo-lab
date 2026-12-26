# ODD do EVO — versão 0 (só o P0)
Descrição no protocolo ODD (visão geral, conceitos de desenho, detalhes), segunda atualização: JASSS 23(2):7, 2020, DOI 10.18564/jasss.4259.

Descreve **o código existente** (`src/evo/`), não o projeto planejado. O que é futuro fica **N/D**. Onde este texto e o código divergirem, vale o código. Este documento **não alega** comportamento emergente, cognição, inteligência, transferência nem validade científica: o P0 executa listas de ações escritas antes da execução. Versão 0, sem revisão independente.

# 1. Visão geral

## 1.1 Propósito e padrões
**Propósito:** de engenharia. Verificar um mundo de logística determinista e auditável, em que participantes propõem ações e um motor externo as valida, antes de qualquer experimento. Não serve, nesta versão, para explicar ou prever fenômeno social.

**Padrões para avaliar o modelo:** N/D. Não há dado empírico nem padrão a reproduzir. O que existe é **verificação** do programa: invariantes, comparação com um oráculo escrito à parte e replay. Isso não é validação.

## 1.2 Entidades, variáveis de estado e escalas
| Entidade | Variáveis | Limites |
| --- | --- | --- |
| Mundo | `width`, `height`, `capacity` (igual para todos), `score` | dimensões 1..100; capacidade 1..10 |
| Ator | identificador, posição `[x, y]` | 1..100 atores |
| Item | identificador, `category`, `position` ou nulo, `holder` ou nulo, `inspected`, `delivered` | 1..1000 itens |
| Tarefa | identificador, `destination`, `recipe` (categoria → quantidade), `delivered_ids` em ordem | 1..100 tarefas |

O ator não tem estado interno no modelo: sem memória, crença, meta ou atributo individual. Sua lista de ações (o "plano") fica fora do estado do mundo. Vários atores podem ocupar a mesma célula.

**Espaço:** grade retangular discreta; o movimento é de uma célula ortogonal (distância Manhattan 1). **Tempo:** discreto, em rodadas de 1 até `max_rounds` (1..1000, padrão 12); cada ator tem uma oportunidade por rodada. Célula e rodada **não têm equivalente físico**.

## 1.3 Processos e ordem de execução
Para cada rodada:
1. A ordem dos atores é a lista lexicográfica dos identificadores, embaralhada por um único gerador `random.Random(seed)`, que segue de uma rodada para a outra.
2. Para cada ator, na ordem:
   1. se todas as tarefas estão entregues, a execução termina (`complete`);
   2. se o ponto de parada programado foi atingido (`stop_after`), termina (`cancelled`);
   3. a proposta é a entrada do plano do ator para a rodada, ou `WAIT` se o plano acabou;
   4. o motor valida e aplica a proposta sobre o estado atual (atualização assíncrona: o ator seguinte já encontra o resultado);
   5. grava-se o evento, com a proposta, o resultado e os hashes do estado antes e depois.

Esgotadas as rodadas sem conclusão, o motivo é `limit`. Conclusão prevalece sobre limite e sobre parada.

No modo controlado (`evo control`), o operador pode pausar, retomar ou cancelar **entre** duas oportunidades. Cada oportunidade é uma transação SQLite. Isso governa a execução, não as regras do mundo: a sequência de eventos retomada é igual à contínua (`contracts/CONTROL_G01.md`).

# 2. Conceitos de desenho
| Conceito | No P0 |
| --- | --- |
| Princípios básicos | conservação de estoque, custódia única e explícita, regras externas ao participante. Nenhuma teoria de comportamento social é implementada |
| Emergência | N/D. Nenhum resultado emergente é modelado nem alegado: cenário, planos, `seed` e limites determinam o resultado |
| Adaptação | N/D. O ator não muda o que faz conforme o que acontece; ação recusada não é repetida nem corrigida |
| Objetivos | N/D. O ator não tem função objetivo. `score` é um contador do mundo (tarefas entregues) |
| Aprendizagem | N/D |
| Previsão | N/D |
| Percepção | N/D. O ator não observa estado nem evento; o plano é fixo antes do início |
| Interação | direta: `HANDOFF` na mesma célula. Indireta: disputa por item (quem age antes o pega), item deixado no chão, entrega com itens trazidos por outros. Não há comunicação |
| Estocasticidade | só a ordem dos atores em cada rodada, fixada por `seed`. `seed` e `-seed` produzem a mesma ordem |
| Coletivos | N/D. Sem grupos, papéis ou organização |
| Observação | eventos (`seq`, `round`, `actor_id`, `action`, `result`, `previous_hash`, `state_hash`), estado final, `final_hash`, `stop_reason` e `score`. O produto não calcula outra métrica |

# 3. Detalhes

## 3.1 Inicialização
`initial_state(scenario)` valida o cenário e cria o estado: itens sem portador, não inspecionados e não entregues; tarefas com `delivered_ids` vazio; `score` 0. Cenário inválido gera erro e nada começa.

Cenário de referência (`fixtures/p0.json`): grade 3×2; capacidade 2; quatro atores em `[0,0]`; itens `X1` e `X2` (categoria X) e `Y1` (categoria Y) em `[0,0]`; uma tarefa em `[1,0]` com receita X: 2, Y: 1. Planos em `fixtures/p0_plans.json`, `seed` 42 por padrão.

## 3.2 Dados de entrada
Os planos: para cada ator, uma lista de propostas em JSON, uma por rodada, entregue no início. Não há série temporal, dado externo, rede ou modelo consultado durante a execução.

## 3.3 Submodelos: as ações
Toda proposta passa, nesta ordem, por: tipo no catálogo (senão `UNKNOWN`); ator existente (`UNKNOWN_ACTOR`); exatamente as chaves do tipo, com os tipos certos (`INVALID_SCHEMA`); regra da ação. A primeira condição violada dá o código. Proposta recusada **não altera o estado, mas consome a oportunidade** e é registrada.

| Ação | Recusas, na ordem em que são testadas | Efeito quando aceita |
| --- | --- | --- |
| `WAIT` | — | nenhum |
| `MOVE x y` | `OUT_OF_BOUNDS`; `NOT_ADJACENT` (distância diferente de 1) | o ator muda de célula; o que carrega vai junto |
| `INSPECT item_id` | `UNKNOWN_ITEM`; `ALREADY_DELIVERED`; `NOT_AVAILABLE` (nem no chão da célula, nem com o próprio ator) | `inspected` passa a verdadeiro; repetir é aceito |
| `PICK item_id` | `UNKNOWN_ITEM`; `ALREADY_DELIVERED`; `NOT_AVAILABLE` (não está no chão da célula); `CAPACITY` | o ator passa a portador; o item perde a posição |
| `DROP item_id` | `UNKNOWN_ITEM`; `ALREADY_DELIVERED`; `NOT_HELD` | o item vai ao chão da célula do ator |
| `HANDOFF item_id recipient_id` | `UNKNOWN_ITEM`; `ALREADY_DELIVERED`; `NOT_HELD`; `UNKNOWN_RECIPIENT`; `NOT_AVAILABLE` (o próprio ator ou outra célula); `CAPACITY` | o destinatário passa a portador |
| `DELIVER task_id item_ids` | `UNKNOWN_TASK`; `ALREADY_DELIVERED`; `WRONG_DESTINATION`; `UNKNOWN_ITEM`; `NOT_AVAILABLE` (algum item fora do chão da célula ou não inspecionado); `WRONG_RECIPE` | todos os itens ficam entregues; a tarefa os registra; `score` = tarefas entregues |

**Invariantes**, conferidos no estado antes de toda proposta e depois de cada ação aceita: todo item não entregue está em uma posição válida ou com um ator existente; a capacidade é respeitada; item entregue não tem posição nem portador, foi inspecionado e pertence a exatamente uma tarefa; a tarefa concluída tem exatamente sua receita; `score` é o número de tarefas concluídas.

**Verificação da execução:** o replay recalcula cada evento com o mesmo motor. Os hashes SHA-256 do JSON canônico detectam inconsistência, **não autenticam**: quem recalcular o histórico inteiro não é detectado.

# 4. Fora desta versão (N/D)
Decisor com modelo de linguagem, memória, comunicação e notas, papéis, observação parcial, biblioteca entre mundos, populações ou condições experimentais, interface, métricas além do `score` e qualquer protocolo experimental ou análise estatística.
