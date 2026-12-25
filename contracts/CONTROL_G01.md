# EVO — contrato complementar de controle do operador (G01) — `evo-control/1`
Estado: **PROPOSTO**, sujeito a revisão independente H1. Complementa `P0.md` e `RUNNER.md`, que continuam válidos e inalterados. Requisitos: MD-001 §05.2 e AT-05/06/10; PIT-001 INV-05/07/08/09. Escopo: execução scripted local, um arquivo SQLite, Python 3.12. Sem LLM.

## 1. Camadas e fonte de verdade
- **Autoridade do progresso: o prefixo de eventos confirmado no ledger.** Posição = número de eventos; próxima oportunidade = `schedule[posição]`, recalculado de `seed`, atores e `max_rounds`.
- O **registro de controle** é uma linha por execução, na tabela separada `controls` do mesmo arquivo. Não altera cenário, estado nem evento P0, e não é visível a participantes. Campos: `contract` (`"evo-control/1"`), `manifest` (JSON canônico com exatamente `seed`, `max_rounds`, `plans`), `manifest_hash` (SHA-256 canônico de `{contract, scenario, seed, max_rounds, plans}`), `status`, `epoch` (int ≥ 1), `position` (int ≥ 0), `state_hash`.
- `position` e `state_hash` são **testemunhas redundantes**, gravadas na transação do evento. Divergência entre elas e o prefixo é corrupção: rejeita, nunca repara. (Elas cobrem uma lacuna do ledger P0: apagar um último evento sem efeito material não muda o snapshot.)
- O manifesto é imutável. Não há comando para mudar seed, plano, cenário ou limite.

## 2. Estados e transições
`running`, `paused` (não terminais); `complete`, `limit`, `cancelled` (terminais).

| De | start | oportunidade | pause | resume | cancel |
| --- | --- | --- | --- | --- | --- |
| inexistente | running, epoch 1 | — | erro | erro | erro |
| running | erro (run_id duplicado) | running, complete ou limit | paused | erro | cancelled |
| paused | erro | não ocorre | sem mudança, sucesso | running, epoch+1 | cancelled |
| cancelled | erro | não ocorre | erro | erro | sem mudança, sucesso |
| complete, limit | erro | não ocorre | erro | erro | erro |

- **Pausa** é reversível e só o operador a desfaz. **Cancelamento** é terminal. **Conclusão** (todas as tarefas entregues) e **limite** (schedule esgotado) são terminais e decididos pelo motor; conclusão prevalece sobre limite. O estado terminal é gravado **na mesma transação** do último evento.
- Comando rejeitado não altera nada. Comando repetido sem mudança informa `changed:false`.

## 3. Oportunidade e confirmação da pausa
Cada oportunidade é uma única transação de escrita (`BEGIN IMMEDIATE`), nesta ordem: validar a execução inteira (§5) → exigir `status = running` e `epoch` igual ao do runner → calcular a próxima oportunidade → gravar controle, evento e snapshot → commit. Qualquer falha reverte tudo.

- `pause`, `resume` e `cancel` também são uma transação `BEGIN IMMEDIATE` cada. O SQLite serializa os escritores: **o commit do comando é a confirmação**, e ele só ocorre na fronteira entre oportunidades.
- **Evento em andamento:** se sua transação começou antes do comando, termina (commit ou rollback) e a confirmação já o contabiliza. Se começaria depois, encontra `paused` e não grava nada. Após a confirmação, posição, estado e hash ficam congelados até `resume`.
- Sem o lock dentro do prazo (padrão 30 s), o comando falha com erro: **pausa não confirmada**. Nunca se informa sucesso presumido.
- Para o comando não ser preterido indefinidamente por um runner em laço, o runner cede 5 ms entre transações e a espera pelo lock sonda a cada 1 ms. É relógio administrativo, sem efeito sobre o mundo. Não há promessa de tempo real.
- **Fencing:** `resume` incrementa `epoch`. Um runner antigo que ainda exista para na próxima oportunidade, sem gravar.
- **Outros caminhos de escrita:** um trigger recusa inserir evento em execução controlada cuja `seq` difira da `position` já gravada na mesma transação. Assim `Ledger.append` direto é recusado em qualquer estado da execução controlada. Execuções P0 sem controle não são afetadas.

## 4. Falha de processo e retomada
- Perda do processo não muda o estado administrativo: a execução fica `running`, sem runner. O prefixo contém exatamente as oportunidades confirmadas.
- Recuperação é sempre decisão do operador: `pause` (funciona sem runner vivo) e depois `resume`. Não há retomada automática.
- `resume` valida tudo (§5) e continua em `schedule[posição]`. Uma oportunidade confirmada nunca é reoferecida, inclusive propostas inválidas, que também consomem a oportunidade. A sequência e o hash finais são iguais aos da corrida contínua de mesmo manifesto.
- Se a falha ocorrer depois do commit e antes da resposta, a operação vale; repetir `pause` ou `cancel` é seguro e `status` informa a verdade.

## 5. Validação (falha fechada)
Toda operação sobre execução existente valida, na sua própria transação: `run_id` string não vazia existente; registro de controle existente (execução v1 sem controle é recusada, sem adoção automática); `contract` conhecido; tipos estritos (`bool` não é `int`); manifesto canônico, com chaves exatas, valores válidos e hash igual; prefixo íntegro pelo ledger P0; cada evento igual ao que `schedule` e plano determinam (rodada, ator e proposta); testemunhas iguais ao prefixo; `status` coerente com o estado (`complete` se e somente se concluído; `limit` se e somente se schedule esgotado sem conclusão). Erro: `ValueError`, sem escrita. Execução corrompida não pode ser pausada, retomada, cancelada nem exportada; o runner também não consegue avançá-la.

Hashes detectam inconsistência e edição acidental; **não autenticam** contra quem reescreva todos os registros.

## 6. Export e compatibilidade v1
- `export` só aceita estado terminal e produz o JSON v1 de `RUNNER.md`, aceito por `replay` e `ledger-check` sem mudanças. Em `complete`/`limit`, `stop_after = null` e o documento é igual ao de `run_scripted`. Em `cancelled` com `n` eventos, `stop_after = n`: no v1 esse campo registra a posição do cancelamento, e a origem (operador) fica no controle.
- Execução `running` ou `paused` não é exportável. `status` a descreve com `final:false`, formato distinto que `replay` rejeita.
- Bancos v1 continuam legíveis; a tabela `controls` é aditiva. Versão futura exige novo identificador e migração com ADR.

## 7. Interface do operador
Biblioteca: `evo.control.Controller(path)`. CLI `python -m evo control ...`:
- `start DB RUN_ID [--scenario --plans --seed --rounds] [--step]` cria e executa; `resume DB RUN_ID [--step]` retoma e executa;
- `pause|cancel|status DB RUN_ID`, de outro terminal/processo; `export DB RUN_ID OUTPUT` (não sobrescreve).
- Saída: uma linha JSON por evento confirmado, só após o commit, e o status ao final. Erro: código 2 e mensagem em stderr.
- `--step`: antes de cada oportunidade o runner emite `{"awaiting": seq}` e espera uma linha em stdin, **fora de transação**. O conteúdo da linha é ignorado. EOF encerra o runner como em perda de processo (§4).

## 8. Fora do escopo e não alegado
Timeout real de decisor (AT-05/G02): aqui só se ensaia proposta não reconhecida que consome a oportunidade sem efeito material. Também fora: vários runners como modo de uso, filesystems de rede, Windows, queda de energia/mídia, autenticação do operador, trilha histórica de comandos (`epoch − 1` conta as retomadas), desempenho em históricos longos (custo quadrático herdado do ledger).
