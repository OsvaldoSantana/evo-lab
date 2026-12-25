# EVO — contrato complementar de controle do operador (G01) — `evo-control/1`
Estado: **PROPOSTO, revisão 3**. A revisão 2 incorporou as emendas do H1 (`evidence/gates/G01/h1-review.md`); a revisão 3 acrescenta o export vinculado (`docs/adr/ADR-002-export-vinculado.md`, achado IR-03) e ainda não teve revisão independente. Homologação cabe ao integrador. Complementa `P0.md` e `RUNNER.md`, que continuam válidos e inalterados. Requisitos: MD-001 §05.2 e AT-05/06/10; PIT-001 INV-05/07/08/09. Escopo: execução scripted local, um arquivo SQLite, Python 3.12. Sem LLM.

## 1. Camadas e fonte de verdade
- **Autoridade do progresso: o prefixo de eventos confirmado no ledger.** Posição = número de eventos; próxima oportunidade = `schedule[posição]`, recalculado de `seed`, atores e `max_rounds`.
- O **registro de controle** é uma linha por execução, na tabela separada `controls` do mesmo arquivo, todas as colunas `NOT NULL`. Não altera cenário, estado nem evento P0, e não é visível a participantes. Campos: `contract` (`"evo-control/1"`), `manifest` (JSON canônico com exatamente `seed`, `max_rounds`, `plans`), `status`, `epoch` (int ≥ 1), `position` (int ≥ 0) e `control_hash`.
- `control_hash` é o SHA-256 do JSON canônico de `{contract, run_id, scenario, manifest, status, epoch, position}`, com `manifest` e `scenario` como objetos JSON decodificados (não texto), regravado em toda transição. Edição isolada de qualquer campo é detectada, inclusive reabrir um terminal ou rebaixar `epoch`.
- `position` é uma **testemunha redundante**, gravada na transação do evento. Divergência do prefixo é corrupção: rejeita, nunca repara. (Cobre uma lacuna do ledger P0: apagar um último evento sem efeito material não muda o snapshot.)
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
- `start` grava `runs` e `controls` em **uma única transação** `BEGIN IMMEDIATE`: ou a execução existe com controle, ou não existe.
- Comando rejeitado não altera nenhuma execução. Comando repetido sem mudança informa `changed:false`.

## 3. Oportunidade e confirmação da pausa
Cada oportunidade é uma única transação de escrita (`BEGIN IMMEDIATE`), nesta ordem: validar a execução inteira (§5) → exigir `status = running` e `epoch` igual ao do runner → calcular a próxima oportunidade → gravar controle, evento e snapshot, nesta ordem → commit. Qualquer falha reverte tudo.

- `pause`, `resume` e `cancel` também são uma transação `BEGIN IMMEDIATE` cada. O SQLite serializa os escritores: **o commit do comando é a confirmação**, e ele só ocorre na fronteira entre oportunidades.
- **Evento em andamento:** se sua transação começou antes do comando, termina (commit ou rollback) e a confirmação já o contabiliza. Se começaria depois, encontra `paused` e não grava nada. Após a confirmação, posição, estado e hash ficam congelados até `resume`. A `position` devolvida por `pause` é a autoridade: o runner pode ainda **imprimir** depois dela uma linha de evento já confirmado, sempre com `seq` ≤ `position`.
- **Prazo de lock** (padrão 30 s), igual para operador e runner. A obtenção do `BEGIN IMMEDIATE` é sondada a cada 1 ms; abertura, leituras e `COMMIT` usam o mesmo prazo como `busy_timeout`, nunca zero, pois leitores e sondagens bloqueiam o `COMMIT` por instantes. Prazo esgotado em qualquer ponto = rollback e erro: **comando não confirmado**. No runner equivale à perda de processo (§4). Nunca se informa sucesso presumido.
- `status` e `export` usam transação de leitura e não exigem o lock de escrita.
- Entre transações o runner cede 5 ms, para o comando não ser preterido indefinidamente por um runner em laço. É relógio administrativo, sem efeito sobre o mundo. Não há promessa de tempo real.
- **Fencing:** `resume` incrementa `epoch`. Um runner antigo que ainda exista para na próxima oportunidade, sem gravar.
- **Outros caminhos de escrita:** um trigger recusa inserir evento em execução controlada quando `position IS NOT NEW.seq`; por isso o controle é gravado antes do evento. Assim `Ledger.append` direto é recusado em qualquer estado da execução controlada, com `sqlite3.IntegrityError`. Execuções P0 sem controle não são afetadas.

## 4. Falha de processo e retomada
- Perda do processo não muda o estado administrativo: a execução fica `running`, sem runner. O prefixo contém exatamente as oportunidades confirmadas.
- Recuperação é sempre decisão do operador: `pause` (funciona sem runner vivo) e depois `resume`. Não há retomada automática.
- `resume` valida tudo (§5) e continua em `schedule[posição]`. Uma oportunidade confirmada nunca é reoferecida, inclusive propostas inválidas, que também consomem a oportunidade. A sequência e o hash finais são iguais aos da corrida contínua de mesmo manifesto.
- Se a falha ocorrer depois do commit e antes da resposta, a operação vale; repetir `pause` ou `cancel` é seguro e `status` informa a verdade.

## 5. Validação (falha fechada)
Toda operação sobre execução existente valida, na sua própria transação: `run_id` string não vazia existente; registro de controle existente (execução v1 sem controle é recusada, sem adoção automática); `contract` conhecido; tipos estritos (`bool` não é `int`); manifesto canônico, com chaves exatas e valores válidos; `control_hash` igual; prefixo íntegro pelo ledger P0; cada evento igual ao que `schedule` e plano determinam (rodada, ator e proposta), **comparando JSON canônico**, já que em Python `1 == True`; `position` igual ao tamanho do prefixo; `status` coerente com o estado (`complete` se e somente se concluído; `limit` se e somente se schedule esgotado sem conclusão). Erro: `ValueError`, sem escrita. Execução corrompida não pode ser pausada, retomada, cancelada nem exportada; o runner também não consegue avançá-la.

Só `start` pode criar arquivo, tabela e trigger, mesmo que depois seja recusado (nesse caso sem criar execução). As demais operações exigem arquivo e tabela `controls` existentes e não executam DDL efetiva: não criam arquivo nem alteram um banco v1.

Hashes detectam inconsistência e edição acidental; **não autenticam**: quem recalcular os hashes, ou restaurar uma versão anterior coerente do banco, não é detectado. Se a linha de `controls` for apagada, o controlador recusa a execução, mas ela volta a ser uma execução v1 comum e o trigger deixa de protegê-la.

## 6. Export e compatibilidade v1
- `export` só aceita estado terminal e produz o JSON v1 de `RUNNER.md`, aceito por `replay` e `ledger-check` sem mudanças. Em `complete`/`limit`, `stop_after = null` e há igualdade estrutural com `run_scripted` (a ordem das chaves no texto pode diferir). Em `cancelled` com `n` eventos, `stop_after = n`, estruturalmente igual a `run_scripted(..., stop_after=n)`: no v1 esse campo registra a posição do cancelamento, e a origem (operador) fica no controle.
- Execução `running` ou `paused` não é exportável. `status` a descreve com `final:false`, formato distinto que `replay` rejeita.
- Bancos v1 continuam legíveis; a tabela `controls` é aditiva. Versão futura exige novo identificador e migração com ADR.
- Um documento v1 isolado **não prova plano nem limite**: ele não traz os planos, e `replay` aceita, por exemplo, outro `max_rounds` compatível com os eventos. Para evidência, usar o export vinculado (§6.1).

### 6.1 Export vinculado — `evo-control-export/1`
`export --with-manifest` produz um objeto com exatamente estas chaves: `format` (`"evo-control-export/1"`), `run_id`, `contract` (`"evo-control/1"`), `manifest` (exatamente `seed`, `max_rounds`, `plans`), `manifest_hash` e `run` (o documento v1 da §6, completo). Vale a mesma condição do v1: só estado terminal, sem sobrescrever. `replay` rejeita o envelope; o `run` de dentro continua sendo um v1.

`manifest_hash` é o SHA-256 do JSON canônico de `{contract, run_id, scenario, manifest}`, com `scenario` e `manifest` como objetos. É derivado, não é gravado no banco e não exige migração.

### 6.2 Verificação de arquivo
`check-export ARQUIVO [--expect-manifest HASH]` lê só o arquivo; não abre nem cria banco. Exige, e falha fechada em qualquer desvio:
- arquivo JSON em UTF-8, sem chave repetida; chaves exatas e tipos estritos no envelope e no manifesto;
- `run` aceito por `replay`;
- `seed` e `max_rounds` iguais em `run` e `manifest`;
- cada evento igual, em JSON canônico, ao que schedule e planos determinam (a mesma regra da §5);
- `stop_after` nulo em `complete`/`limit` e igual ao número de eventos em `cancelled` (§6);
- `manifest_hash` igual ao recalculado e, se informado, igual a `--expect-manifest`.

Sucesso: código 0 e um objeto com `verified, format, contract, run_id, manifest_hash, external_hash_compared, stop_reason, events, final_hash`. Falha: código 2, mensagem em stderr, sem traceback.

**Alcance.** Os hashes não autenticam (§5). `external_hash_compared:false` significa só que o arquivo é coerente consigo mesmo: passa quem faz qualquer alteração coerente e recalcula o `manifest_hash`, inclusive em ação futura do plano, `run_id`, seed (42 e −42 geram o mesmo schedule), limite ou eventos passados. A comparação externa só vale se o operador guardou o `manifest_hash` **fora do banco antes** da adulteração; sem isso o limite permanece (IR-04). O `manifest_hash` prova o que foi pedido, não o que foi executado: não cobre o ponto de parada. Um prefixo menor (reescrito como `cancelled`) ou maior, inclusive de execução nunca realizada, passa mesmo com o hash correto; para provar o término, comparar `stop_reason`, `events` e `final_hash` com o `status` final guardado fora do banco. O envelope não registra pausas nem retomadas.

## 7. Interface do operador
Biblioteca: `evo.control.Controller`. CLI `python -m evo control ...`:
- `start DB RUN_ID [--scenario --plans --seed --rounds] [--step]` cria e executa, com os padrões do `demo`; `resume DB RUN_ID [--step]` retoma e executa;
- `pause|cancel|status DB RUN_ID`, de outro terminal/processo; `export DB RUN_ID OUTPUT [--with-manifest]` (não sobrescreve);
- `check-export ARQUIVO [--expect-manifest HASH]`, sem banco (§6.2).

Saída em stdout, um objeto JSON por linha:
- **status**: `contract, run_id, status, final, epoch, position, total, next, score, state_hash, manifest_hash` (§6.1). `next` é `{seq, round, actor_id}` ou `null` se terminal; `total` é o tamanho do schedule. `pause` e `cancel` acrescentam `changed`; `export` devolve o status.
- **evento** (runner), só após o commit: `confirmed, round, actor_id, accepted, state_hash`, com `confirmed` = `seq`.
- **fim do runner**: status mais `runner`: `stopped` (encontrou pausa ou terminal) ou `superseded` (o `epoch` atual difere do seu; prevalece sobre `stopped`).

Códigos: 0 se o comando valeu ou o runner parou em estado válido, inclusive `superseded`; 2 em erro, com mensagem em stderr.

`--step`: antes de cada oportunidade o runner emite `{"awaiting": seq}` e espera uma linha em stdin, **fora de transação**. O conteúdo é ignorado. EOF encerra com código 2, como perda de processo (§4).

## 8. Fora do escopo e não alegado
Importação de export para banco (G06): por isso AT-10 continua **parcial**. Timeout real de decisor (AT-05/G02): aqui só se ensaia proposta não reconhecida que consome a oportunidade sem efeito material. Também fora: vários runners como modo de uso, filesystems de rede, Windows (há um ensaio próprio, `scripts/verify_windows.py`, cujo resultado só vale por SHA executado), queda de energia/mídia, morte no meio do `COMMIT`, autenticação do operador, trilha histórica de comandos (`epoch − 1` conta as retomadas), desempenho em históricos longos (custo quadrático herdado do ledger).
