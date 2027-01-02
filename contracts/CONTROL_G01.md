# EVO — contrato complementar de controle do operador (G01) — `evo-control/1`
Estado: **PROPOSTO, revisão 10**. A revisão 4 acrescentou o checkpoint por rodada (§9, `docs/adr/ADR-005-checkpoint-por-rodada.md`); a revisão 5 incorpora as emendas do H1 de 26/12/2026: criação da tabela sob lock, helper único do RNG, `demo --database` pelo controle e erros de estrutura. A revisão 6 responde ao parecer independente do 009-A: limite único de aninhamento (§10, `docs/adr/ADR-006-limite-de-aninhamento.md`), causa de um `demo` interrompido e prazo de lock dele (§9.3) e texto de banco em UTF-16 (§9.4). A revisão 7 responde ao achado QA015-01: o término programado do `demo` passa a ter o fencing do runner (§3, §9.3). As revisões 6 e 7 passaram por QA independente e juiz no PR #32. A revisão 8 acrescenta o relatório derivado `evo-report/1` (§11, `docs/adr/ADR-007-relatorio-derivado.md`), aprovado pelo juiz no PR #35. A revisão 9 acrescenta a verificação independente dele (`check-report`), no PR #36. A revisão 10 acrescenta o registro de falha de E/S (§12) e o hash das regras no relatório (§11.2), e ainda não teve revisão independente. A revisão 2 incorporou as emendas do H1 (`evidence/gates/G01/h1-review.md`); a revisão 3 acrescenta o export vinculado (`docs/adr/ADR-002-export-vinculado.md`, achado IR-03) e ainda não teve revisão independente. Homologação cabe ao integrador. Complementa `P0.md` e `RUNNER.md`, que continuam válidos e inalterados. Requisitos: MD-001 §05.2 e AT-05/06/10; PIT-001 INV-05/07/08/09. Escopo: execução scripted local, um arquivo SQLite, Python 3.12. Sem LLM.

## 1. Camadas e fonte de verdade
- **Autoridade do progresso: o prefixo de eventos confirmado no ledger.** Posição = número de eventos; próxima oportunidade = `schedule[posição]`, recalculado de `seed`, atores e `max_rounds`.
- O **registro de controle** é uma linha por execução, na tabela separada `controls` do mesmo arquivo, todas as colunas `NOT NULL`. Não altera cenário, estado nem evento P0, e não é visível a participantes. Campos: `contract` (`"evo-control/1"`; execuções com checkpoint gravam `"evo-control/1+checkpoint"`, §9.3), `manifest` (JSON canônico com exatamente `seed`, `max_rounds`, `plans`), `status`, `epoch` (int ≥ 1), `position` (int ≥ 0) e `control_hash`.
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
Cada oportunidade é uma única transação de escrita (`BEGIN IMMEDIATE`), nesta ordem: validar a execução inteira (§5) → exigir `status = running` e `epoch` igual ao do runner → calcular a próxima oportunidade → gravar controle, evento e snapshot, nesta ordem (mais o checkpoint, se o evento fecha a rodada, §9.2) → commit. Qualquer falha reverte tudo.

- `pause`, `resume` e `cancel` também são uma transação `BEGIN IMMEDIATE` cada. O SQLite serializa os escritores: **o commit do comando é a confirmação**, e ele só ocorre na fronteira entre oportunidades.
- **Evento em andamento:** se sua transação começou antes do comando, termina (commit ou rollback) e a confirmação já o contabiliza. Se começaria depois, encontra `paused` e não grava nada. Após a confirmação, posição, estado e hash ficam congelados até `resume`. A `position` devolvida por `pause` é a autoridade: o runner pode ainda **imprimir** depois dela uma linha de evento já confirmado, sempre com `seq` ≤ `position`.
- **Prazo de lock** (padrão 30 s), igual para operador e runner. A obtenção do `BEGIN IMMEDIATE` é sondada a cada 1 ms; abertura, leituras e `COMMIT` usam o mesmo prazo como `busy_timeout`, nunca zero, pois leitores e sondagens bloqueiam o `COMMIT` por instantes. Prazo esgotado em qualquer ponto = rollback e erro: **comando não confirmado**. No runner equivale à perda de processo (§4) e não desfaz as oportunidades já confirmadas. Na CLI é falha de E/S e deixa registro (§12). Nunca se informa sucesso presumido.
- `status` e `export` usam transação de leitura e não exigem o lock de escrita.
- Entre transações o runner cede 5 ms, para o comando não ser preterido indefinidamente por um runner em laço. É relógio administrativo, sem efeito sobre o mundo. Não há promessa de tempo real.
- **Fencing:** `resume` incrementa `epoch`. Um runner antigo que ainda exista para na próxima oportunidade, sem gravar. Ele também não encerra a execução: o término programado do `demo` (§9.3) segue a mesma regra. O comando `cancel` é do operador e vale para qualquer `epoch`.
- **Outros caminhos de escrita:** um trigger recusa inserir evento em execução controlada quando `position IS NOT NEW.seq`; por isso o controle é gravado antes do evento. Assim `Ledger.append` direto é recusado em qualquer estado da execução controlada, com `sqlite3.IntegrityError`. Execuções P0 sem controle não são afetadas.

## 4. Falha de processo e retomada
- Perda do processo não muda o estado administrativo: a execução fica `running`, sem runner. O prefixo contém exatamente as oportunidades confirmadas.
- Recuperação é sempre decisão do operador: `pause` (funciona sem runner vivo) e depois `resume`. Não há retomada automática.
- `resume` valida tudo (§5) e continua em `schedule[posição]`. Uma oportunidade confirmada nunca é reoferecida, inclusive propostas inválidas, que também consomem a oportunidade. A sequência e o hash finais são iguais aos da corrida contínua de mesmo manifesto.
- Se a falha ocorrer depois do commit e antes da resposta, a operação vale; repetir `pause` ou `cancel` é seguro e `status` informa a verdade.

## 5. Validação (falha fechada)
Toda operação sobre execução existente valida, na sua própria transação: `run_id` string não vazia existente; registro de controle existente (execução v1 sem controle é recusada, sem adoção automática); `contract` conhecido; checkpoints conforme §9.4; tipos estritos (`bool` não é `int`); manifesto canônico, com chaves exatas e valores válidos; `control_hash` igual; prefixo íntegro pelo ledger P0; cada evento igual ao que `schedule` e plano determinam (rodada, ator e proposta), **comparando JSON canônico**, já que em Python `1 == True`; `position` igual ao tamanho do prefixo; `status` coerente com o estado (`complete` se e somente se concluído; `limit` se e somente se schedule esgotado sem conclusão). Erro: `ValueError`, sem escrita. Execução corrompida não pode ser pausada, retomada, cancelada nem exportada; o runner também não consegue avançá-la.

Só `start` pode criar o banco, a tabela `controls` e o trigger, mesmo que depois seja recusado (nesse caso sem criar execução). Isso inclui `demo --database`, que grava por ele (§9.3). A tabela `checkpoints` nasce dentro da transação do `start` e só existe se ele for confirmado (§9.3). As demais operações exigem arquivo e tabela `controls` existentes e não executam DDL efetiva: não criam arquivo nem alteram um banco v1 (limite na §12.4). A única exceção é o arquivo de incidentes, criado só em falha de E/S (§12).

Hashes detectam inconsistência e edição acidental; **não autenticam**: quem recalcular os hashes, ou restaurar uma versão anterior coerente do banco, não é detectado. Se a linha de `controls` for apagada, o controlador recusa a execução, mas ela volta a ser uma execução v1 comum e o trigger deixa de protegê-la.

## 6. Export e compatibilidade v1
- `export` só aceita estado terminal e produz o JSON v1 de `RUNNER.md`, aceito por `replay` e `ledger-check` sem mudanças. Em `complete`/`limit`, `stop_after = null` e há igualdade estrutural com `run_scripted` (a ordem das chaves no texto pode diferir). Em `cancelled` com `n` eventos, `stop_after = n`, estruturalmente igual a `run_scripted(..., stop_after=n)`: no v1 esse campo registra a posição do cancelamento, e a origem (operador) fica no controle.
- Execução `running` ou `paused` não é exportável. `status` a descreve com `final:false`, formato distinto que `replay` rejeita.
- Bancos v1 continuam legíveis; as tabelas `controls` e `checkpoints` (§9) são aditivas. Versão futura exige novo identificador e migração com ADR.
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
- `check-export ARQUIVO [--expect-manifest HASH]`, sem banco (§6.2);
- `report DB RUN_ID SAIDA` e `check-report ARQUIVO [--expect-manifest HASH]` (§11).

Saída em stdout, um objeto JSON por linha:
- **status**: `contract, run_id, status, final, epoch, position, total, next, score, state_hash, manifest_hash` (§6.1). `next` é `{seq, round, actor_id}` ou `null` se terminal; `total` é o tamanho do schedule. `pause` e `cancel` acrescentam `changed`; `export` devolve o status.
- **evento** (runner), só após o commit: `confirmed, round, actor_id, accepted, state_hash`, com `confirmed` = `seq`.
- **fim do runner**: status mais `runner`: `stopped` (encontrou pausa ou terminal) ou `superseded` (o `epoch` atual difere do seu; prevalece sobre `stopped`).

Códigos: 0 se o comando valeu ou o runner parou em estado válido, inclusive `superseded`; 2 em erro, com mensagem em stderr. O código é 2 também quando a falha é do próprio stdout ou do stderr (cheio ou com o leitor fechado), com ou sem buffer. Isso vale para todos os comandos da CLI, inclusive `demo`, `replay` e `ledger-check`, e, com o stderr assim, também na recusa comum. O texto de ajuda e de uso do `argparse` fica fora desta regra. Só nos comandos da §12.3 a falha de E/S acrescenta em stderr, em linha própria, o registro da §12.

`--step`: antes de cada oportunidade o runner emite `{"awaiting": seq}` e espera uma linha em stdin, **fora de transação**. O conteúdo é ignorado. EOF encerra com código 2, como perda de processo (§4).

## 8. Fora do escopo e não alegado
AT-10: o `check-report` (§11) reproduz, em processo novo e a partir só do arquivo, manifesto, hashes, estado e métricas. Ficam para o G06 a **importação para um banco** e o pacote reproduzível; por isso AT-10 continua **parcial**. Timeout real de decisor (AT-05/G02): aqui só se ensaia proposta não reconhecida que consome a oportunidade sem efeito material. Também fora: ramificar ou retomar a partir de checkpoint (§9); vários runners como modo de uso, filesystems de rede, Windows (há um ensaio próprio, `scripts/verify_windows.py`, cujo resultado só vale por SHA executado), queda de energia/mídia (a §12 só registra o erro que o sistema devolve ao comando), morte no meio do `COMMIT`, autenticação do operador, trilha histórica de comandos (`epoch − 1` conta as retomadas), desempenho em históricos longos (custo quadrático herdado do ledger).

## 9. Checkpoint por rodada (revisão 4)
MD-001 §05.2 passo 9 e §06. **Derivado, nunca fonte de verdade:** nenhuma operação o lê para calcular progresso, estado ou ordem. Não é visível a participantes e não entra em export algum.

### 9.1 Tabela
`checkpoints`, no mesmo arquivo, colunas `NOT NULL`, chave `(run_id, event_id)`:

| Coluna | Conteúdo |
| --- | --- |
| `run_id` | execução controlada |
| `event_id` | inteiro: `seq` do evento que fechou a rodada |
| `state_hash` | o `state_hash` desse evento |
| `canonical_state` | JSON canônico (texto) do estado após o evento; seu SHA-256 é o `state_hash` |
| `environmental_rng_state` | JSON canônico (texto) de `[versão, [inteiros], gauss_next]`: `random.Random(seed).getstate()` depois de `k` chamadas de `shuffle`, cada uma sobre uma cópia da lista ordenada de atores, com `k = event_id / população` |

Chave estrangeira `(run_id, event_id)` → `events(run_id, seq)`. A definição gravada em `sqlite_master` tem de ser exatamente a do código; qualquer outra (coluna a mais ou a menos, tipo, visão no lugar da tabela) é corrupção.

As duas tuplas de `getstate()` (a externa e a do estado interno) viram listas antes da serialização. O texto esperado é sempre recalculado da seed; o texto gravado só é comparado, nunca restaurado como estado do schedule.

### 9.2 Quando é gravado
A rodada `k` fecha no evento `seq = k × população`. A oportunidade que confirma esse evento insere a linha **na mesma transação**, depois do snapshot. `start`, `pause`, `resume`, `cancel` e o término programado do `demo` (§9.3) não gravam checkpoint. Rodada aberta (conclusão ou cancelamento no meio dela, pausa) não tem linha; `limit` sempre fecha a última rodada.

### 9.3 Registro, criação da tabela e bancos anteriores
- `start` grava `controls.contract = "evo-control/1+checkpoint"`. O `control_hash` (§1) é calculado com o valor gravado na coluna. `status`, export e `manifest_hash` continuam informando e usando `"evo-control/1"`.
- Só `start` cria a tabela, **dentro da sua transação `BEGIN IMMEDIATE`**, antes de gravar a execução, nesta ordem: (a) a tabela existe: confere a definição (§9.1); (b) não existe e algum registro de `controls` tem `contract` diferente de `"evo-control/1"`: recusa com `Checkpoint table is missing`; (c) não existe e não há registro assim: cria. Se o `start` falhar por qualquer motivo, a criação é desfeita junto. Não se usa `executescript` nessa etapa, porque ele confirma a transação aberta.
- Consequência aceita: um banco que perdeu a tabela não recebe execuções novas, mesmo com outro `run_id`. Nada é recriado nem reparado; o operador usa outro arquivo e preserva o danificado.
- Registro `"evo-control/1"` (anterior) continua operável, sem checkpoint: não se preenche, não se converte, não se exige. Qualquer linha em `checkpoints` para ele é recusada. Outro valor é contrato desconhecido.
- **`demo --database`** grava pelo mesmo caminho: `start` com a seed, os planos e o limite do comando, uma oportunidade por evento e, se `--stop-after` interromper a execução, o término programado descrito abaixo. A saída do comando e o arquivo de `--output` não mudam. A execução passa a ter registro de controle: aceita `control status` e `control export`, e recusa `Ledger.append` direto. O `demo` é um runner desta execução: grava com o prazo de lock da §3 (30 s). A conferência final verifica antes que o banco continua no caminho: se não continua, é falha de E/S (§12.2), e ela não cria outro no lugar (limite na §12.4). Depois lê o banco, primeiro pelo `Ledger`, cujo prazo é de 5 s; se ele se esgotar, o `demo` termina com código 2 e não exporta, mas a execução já está encerrada no banco. Se for pausado, cancelado ou substituído por outro runner, termina com código 2, informa a causa e não exporta; os eventos confirmados permanecem. Interrompido no meio, deixa a execução em `running`, a recuperar conforme a §4. `resume` leva a execução até o fim do manifesto, porque `--stop-after` não é gravado. O `demo` não cede os 5 ms da §3 entre oportunidades, então a confirmação de um comando concorrente pode vir vários eventos depois; o maior tempo observado foi 0,82 s, sem promessa de prazo.

  **Término programado.** É do runner, não do operador. Uma única transação `BEGIN IMMEDIATE` valida a execução (§5), exige `status = running`, o `epoch` deste runner e a posição em que ele parou, e grava `cancelled`. Se algo disso mudou, nada é gravado e o `demo` termina com código 2, a causa e sem export. Se o commit ocorreu primeiro, a execução é terminal e os comandos seguintes a encontram assim (§2).
- `demo` sem `--database`, `run_scripted` e `replay` não gravam ledger, eventos nem checkpoint. O checkpoint é registro do ledger (MD-001 §05.1, M07; §06), e a rodada é recalculável do documento. `Ledger.create` e `Ledger.append` permanecem como biblioteca (`RUNNER.md`, D06), sem seed e sem checkpoint; nenhum comando grava por eles. Bancos P0 já existentes continuam legíveis.

### 9.4 Validação (complementa §5)
Depois das demais verificações da §5, na mesma transação. Para registro com checkpoint:
1. a tabela existe, senão `Checkpoint table is missing`; com a definição da §9.1, senão `Checkpoint table has an unexpected definition`;
2. os `event_id` da execução são inteiros e exatamente os múltiplos da população menores ou iguais a `position`, senão `Checkpoints differ from the closed rounds`;
3. em cada linha, `state_hash`, `canonical_state` e `environmental_rng_state` são texto, lido na codificação do arquivo (`PRAGMA encoding`: UTF-8, UTF-16le ou UTF-16be) e comparado em UTF-8, como a definição da tabela no item 1; bytes inválidos nessa codificação são divergência; `state_hash` é igual ao `state_hash` do evento `event_id` (já conferido pelo replay do prefixo); o SHA-256 dos bytes UTF-8 de `canonical_state` é esse mesmo valor; `environmental_rng_state` é byte a byte o texto recalculado da seed do manifesto. Senão `Checkpoint of event N differs from replay`.

Para registro anterior: nenhuma linha da execução, senão `Checkpoints differ from the closed rounds`; se a tabela existir, a definição também é conferida. Falha é `ValueError`, sem escrita, inclusive para BLOB, tipo trocado e texto inválido na codificação do arquivo; prazo de lock e erro de disco continuam `TimeoutError` e `sqlite3.Error`, sem serem convertidos em corrupção; na CLI deixam registro (§12). Como na §5, a execução não pode ser pausada, retomada, cancelada, avançada nem exportada. `ledger-check`, `replay` e `check-export` não leem `checkpoints`.

Toda operação confere todas as linhas. O `Controller` pode guardar **só o texto esperado** do RNG, para uma única combinação de seed e atores ordenados por vez; outra combinação descarta a anterior. Nunca guarda dado lido do banco nem o resultado de uma conferência.

Não se promete detectar um valor que o SQLite converteu antes de gravar (`4.0` em coluna inteira vira `4`), nem linhas de `run_id` sem registro de controle. Se um `start` posterior usar esse `run_id`, as linhas órfãs o fazem ser recusado.

O alcance é o da §5: hashes não autenticam. Quem recalcular o `control_hash` pode rebaixar o registro e apagar as linhas sem ser notado (IR-04).

### 9.5 Compatibilidade e rollback
Documento v1, envelope `evo-control-export/1`, saída de `status` e eventos não mudam. O código anterior à revisão 4 recusa operar registros com checkpoint (`Unsupported control contract`), mas o `Ledger` continua lendo a execução: antes de reverter, concluir ou cancelar e exportar essas execuções. O código anterior à revisão 6 recusa operar execuções com ação acima de cerca de 490 níveis; antes de reverter, concluir ou cancelar e exportar.

### 9.6 Exemplos (fixture P0, 4 atores)
| Execução | Linhas (`event_id`) |
| --- | --- |
| seed 42, planos da fixture: `complete` no evento 19, rodada 5 com 3 eventos | 4, 8, 12, 16 |
| planos vazios, `max_rounds` 2: `limit` no evento 8 | 4, 8 |
| cancelada com 6 eventos | 4 |
| pausada com 5 eventos | 4 |
| a mesma, retomada até o fim | 4, 8, 12, 16, idênticas byte a byte às da corrida contínua |
| `demo --database --stop-after 6`: `cancelled` | 4 |

Seed 42, rodada 1: os atores agem na ordem A03, A02, A04, A01; o checkpoint de `event_id` 4 traz o estado do RNG após esse único embaralhamento, `[3,[…625 inteiros…],null]`, cujo último inteiro (a posição do gerador) é 5. Restaurado com `setstate`, ele deve produzir a ordem da rodada 2.

Recusados (execução com checkpoint em `position` 9, linhas 4 e 8): linha 8 apagada; linha extra `event_id` 6 ou 12; um caractere trocado em `canonical_state`; `state_hash` de outro evento; estado de RNG da seed 43; o mesmo estado de RNG com espaços (não canônico); tabela apagada. Recusado também: linha de checkpoint em registro `"evo-control/1"`; `start` de outro `run_id` depois de `DROP TABLE checkpoints`, com a execução anterior em `position` 0, 3, 4 e 9; coluna acrescentada à tabela.

## 10. Limite de aninhamento
Uma ação proposta tem no máximo **1.000 contêineres aninhados** (listas e objetos), contando a própria ação. O limite é do contrato, não do interpretador: não depende da pilha nem de quem chama. Vale para `demo`, `control start`, `replay`, `ledger-check`, `check-export`, `report` e `check-report`, e para as bibliotecas `run_scripted`, `Ledger` e `Controller`, inclusive em ações do plano que a execução não chega a usar.

A conferência ocorre antes de gravar qualquer execução. Acima do limite: `ValueError`; na CLI, código 2 e `input JSON is nested too deeply`. Toda execução aceita pode ser consultada, pausada, retomada, cancelada, exportada e verificada, também depois da perda do processo.

Execuções gravadas por versões anteriores com `start` acima do que elas conseguiam executar, paradas em `running`, voltam a ser operáveis: `pause` e depois `resume` (§4). Não há migração.

## 11. Relatório derivado — `evo-report/1` (revisões 8 a 10)
MD-001 §06 e §09. **Derivado, nunca fonte de verdade:** não é gravado no banco e não altera evento, hash, documento v1, envelope `evo-control-export/1`, saída de `status` nem esquema. Nomes do MD-001 §06 e sua equivalência: `docs/adr/ADR-007-relatorio-derivado.md`.

### 11.1 Comandos
- `report DB RUN_ID SAIDA`: só estado terminal, sem sobrescrever. Parte do envelope da §6.1, que o replay já verificou. Imprime o `status`.

- `check-report ARQUIVO [--expect-manifest HASH]`: lê só o arquivo; não abre nem cria banco. Exige UTF-8 sem chave repetida e as chaves exatas; verifica `export` pelas regras da §6.2; recalcula `run_id`, `events` e `metrics` a partir dele e compara em JSON canônico (`1`, `true` e `1.0` diferem). Sucesso: código 0 e o objeto da §6.2 com `format` `"evo-report/1"` e as `metrics` recalculadas. Falha: código 2, mensagem em stderr, sem traceback.

**O que o sucesso prova:** o `export` passa pelo replay, e `run_id`, `events` e `metrics` são exatamente os que ele produz. **O que não prova:** `verified_with` é conferido só na **forma**, então outro ambiente bem escrito passa; hashes não autenticam e, sem um `--expect-manifest` guardado fora, um documento refeito por inteiro de forma coerente passa. O hash guardado fora cobre o manifesto (cenário, seed, limite e planos), não `verified_with` nem o ponto de parada: como na §6.2, um prefixo refeito como `cancelled` passa mesmo com o hash certo, com métricas diferentes das da execução original. Para provar o término, comparar também `stop_reason`, `events` e `final_hash` com o `status` final guardado fora do banco.

### 11.2 Conteúdo
Chaves exatas: `format`, `run_id`, `export` (o envelope da §6.1, completo), `events`, `metrics`, `verified_with`.

**`events`**, um por evento do `export`, na ordem, com as chaves exatas `run_id`, `event_id`, `round`, `turn_id`, `actor_id`, `type`, `payload`, `status`, `rule_id`, `previous_hash`, `state_hash`. `event_id` e `turn_id` são o `seq`; `payload` é a `action`; `type` é `result.type`; `rule_id` é `result.reason`; `status` é `accepted` ou `rejected`.

**Timeout.** Somente a ação cujo JSON canônico é `{"type":"TIMEOUT"}` tem `type` e `rule_id` iguais a `TIMEOUT`. Qualquer outra (chave a mais, número, texto, `null`, objeto vazio) é proposta comum. O evento gravado não muda: nele o resultado continua `INVALID_SCHEMA`. **No G01, quem escreve `TIMEOUT` é o plano do operador.** No G02, o motor terá de marcar o timeout fora da ação proposta, para que um texto de modelo não o forje.

**`metrics`**: lista, nesta ordem, cada item com `metric_name`, `value`, `unit` e `definition_version` (`"1"`). `run_id` aparece uma vez, no topo. Razão: `value` é `{numerator, denominator}` em inteiros, ou `"N/A"` se o denominador for zero. Contador: inteiro.

| `metric_name` | `unit` | `value` |
| --- | --- | --- |
| `score_s` | `percent` | 100 × conjuntos entregues / conjuntos requeridos. **O fator 100 já está no numerador** |
| `efficiency` | `per_100_opportunities` | 100 × conjuntos entregues / oportunidades. **O fator 100 já está no numerador** |
| `waste_invalid` | `proportion` | ações recusadas que não são timeout / oportunidades |
| `waste_timeout` | `proportion` | timeouts / oportunidades |
| `integrity_out_of_order` | `count` | eventos com `seq` menor que o do anterior |
| `integrity_duplicates` | `count` | eventos repetindo a oportunidade (rodada, ator) de outro |
| `integrity_hash_mismatches` | `count` | elos quebrados da cadeia: estado inicial, `previous_hash`, `state_hash`, `final_hash` |
| `integrity_invariant_failures` | `count` | 1 se o estado final viola as invariantes; senão 0 |

"Conjuntos entregues" é o `score` do estado final (contagem, que **não** é S); "requeridos", o número de tarefas; "oportunidades", o número de eventos. Inválida é toda ação recusada que não seja timeout, inclusive ID inexistente e valor fora de faixa (MD-001 §04).

**Integridade é zero por verificação:** a execução é validada (§5) e passa pelo replay antes de haver métrica, e um envelope com qualquer dessas falhas é recusado por `check-export` (§6.2) e, dentro de um relatório, por `check-report`.

**`verified_with`**, com as chaves exatas `python` e `sqlite` (versões, só dígitos e pontos), `runtime_dependencies` (lista; vazia neste produto; forma abaixo) e `rules_hash`. É o ambiente em que a execução foi **verificada ao gerar o relatório** e **não prova** o que a executou. Não há nome de máquina, caminho nem usuário.

**Cada item de `runtime_dependencies`** é texto ASCII, sem espaço nem quebra de linha, com um nome de pacote e, opcionalmente, especificadores de versão separados por vírgula (`numpy`, `numpy>=1.26,<3`). `check-report` recusa qualquer outra forma:
- **nome** (PEP 508): letras, dígitos, `.`, `_` e `-`, começando e terminando em letra ou dígito;
- **especificador:** um operador (`==`, `!=`, `<=`, `>=`, `<`, `>` ou `~=`) seguido de uma versão;
- **versão** (parte da PEP 440): números separados por ponto e, depois, nesta ordem e todos opcionais, `aN`, `bN` ou `rcN`; `.postN`; `.devN`. Com `==` e `!=` vale também números seguidos de `.*`. Com `~=` são ao menos dois números.

Assim não cabem `@`, URL, barra, extras (`[...]`) nem marcador (`;`). Também ficam fora, embora a PEP 440 os aceite, `===`, época (`1!2`) e versão local (`1+x`). A conferência é só da forma: não prova que o pacote existe ou foi usado. Um especificador como `>=1.26` é uma faixa, não a versão instalada: a primeira dependência de execução exigirá registrar a versão efetiva (MD-001 §06). Hoje a lista é vazia.

**`rules_hash`** é o SHA-256, em 64 hexadecimais minúsculos, do texto de `src/evo/domain.py` em UTF-8 com quebras de linha LF; assim um checkout com CRLF dá o mesmo valor. É calculado ao gerar o relatório, nunca escrito no código. Identifica as regras com que o replay **verificou** a execução; **não prova** as que a executaram. Cobre só esse arquivo: ordem dos turnos, término e métricas ficam em outros módulos. `check-report` confere a forma, sem comparar com as regras de quem confere.

Um `evo-report/1` gerado antes da revisão 10 não tem `rules_hash` e é recusado por `check-report`. Nenhum deles vale como evidência homologada; `report` gera outro a partir do banco. O identificador continua `evo-report/1` porque nenhuma versão dele foi homologada nem publicada como formato estável. Depois da homologação do G01, mudar as chaves exige identificador novo (§6).

## 12. Registro de falha de E/S (revisão 10)
MD-001 §10. Uma falha de E/S deixa um registro que sobrevive ao processo. **É diagnóstico, nunca fonte de verdade:** nenhuma operação o lê, e apagá-lo não muda execução alguma. Não é evento do ledger: o armazenamento que falhou pode não aceitar escrita, e a INV-07 proíbe gravação parcial.

### 12.1 Arquivo e linha
O arquivo é `<BANCO>.incidents.jsonl`: o caminho do banco como o comando o recebe, já normalizado (`./lab.db` chega como `lab.db`), com esse sufixo (`lab.db` → `lab.db.incidents.jsonl`). A falha acrescenta a ele uma linha JSON em ASCII, com escapes, e, depois, escreve a mesma linha em stderr. A mensagem `EVO: ...` continua, em linha própria, e o código é 2. Campos exatos:

| Campo | Valor |
| --- | --- |
| `event` | `"io_failure"` |
| `run_id` | o informado ao comando; a execução pode não existir |
| `command` | `start`, `resume`, `pause`, `cancel`, `status`, `export`, `report` ou `demo` |
| `error` | nome da classe da exceção |
| `code` | o primeiro que existir: nome do código SQLite da exceção; o da exceção que a causou; nome do `errno`; `null` |
| `recorded` | `true` se a linha foi gravada no arquivo; `false` se não foi, e então ela só existe em stderr |

- `code` pode ser o código estendido (`SQLITE_IOERR_WRITE`). A classificação da §12.2 usa o primário (`SQLITE_IOERR`).
- Prazo de lock esgotado tem `code` `SQLITE_BUSY`, chegue como `OperationalError` ou como `TimeoutError`.
- Não há caminho, usuário, máquina, horário nem texto da exceção. O `run_id` é escolhido pelo operador e sai sem alteração, só com os escapes do JSON, inclusive quando não é UTF-8 (o byte `0xFF` sai como `\udcff`).
- As linhas anteriores não mudam. Se a última estiver cortada, sem quebra de linha, a nova começa em outra linha. Quem lê o arquivo ignora linha vazia e linha que não é JSON.

**A linha não afirma se a última transação foi confirmada.** Isso se vê em `control status`. A execução fica como o último commit a deixou; se estiver em `running`, a recuperação é a da §4.

### 12.2 O que é falha de E/S
| Situação | Tratamento |
| --- | --- |
| Código primário `IOERR`, `FULL`, `READONLY` (inclusive `SQLITE_READONLY_DBMOVED`: banco movido ou apagado durante o comando), `BUSY`, `LOCKED`, `PERM` ou `CORRUPT` (no Linux, o SQLite devolve `CORRUPT` também quando o sistema não consegue ler o arquivo) | falha de E/S |
| Banco ausente do caminho na conferência final do `demo` (§9.3) | falha de E/S |
| Prazo de lock esgotado (§3), inclusive o de 5 s da conferência final do `demo` (§9.3) | falha de E/S |
| `CANTOPEN` | falha de E/S, salvo se, no momento da falha, o próprio caminho do banco for uma pasta (`start` e `demo`) ou não for arquivo regular (demais comandos): aí é recusa. Só `ENOENT` e `ENOTDIR` provam que o caminho não existe: qualquer outro erro ao consultá-lo (`EACCES`, `EIO` e semelhantes) é falha de E/S, salvo o laço, abaixo |
| Erro ao gravar o arquivo de saída, inclusive pasta de saída ausente (`ENOENT`), ou ao escrever em stdout, inclusive com o leitor fechado | falha de E/S |
| Código primário `NOTADB`, `CONSTRAINT` ou `ERROR` | recusa: inconsistência continua visível no próprio banco, e toda operação a recusa (§5) |
| Entrada inválida ou ilegível, inclusive arquivo de cenário ou de planos ausente; recusa de regra; saída já existente (`EEXIST`); interrupção do operador nos comandos `control` | recusa |
| Laço de atalhos em qualquer parte do caminho do banco, em todos os comandos, inclusive `start` e `demo`, em que o SQLite devolve `CANTOPEN` | recusa, sem traceback |
| Qualquer outro código primário do SQLite | falha de E/S |
| Exceção sem código que não é `OSError` | defeito de programa: código 2, sem registro e sem traceback |

A consulta do caminho decide pelo `errno`, e o erro dela nunca escapa como exceção. Ela só decide `CANTOPEN`, o laço e o banco ausente na conferência do `demo`. Recusa tem código 2 e a mensagem de sempre, e **não cria nem altera o arquivo de incidentes**. `start` e `demo --database` recusados podem criar o banco (§5).

**Nome reservado.** É recusado caminho de banco ou de saída cujo nome, como dado ou depois de resolvido, termine em `.incidents.jsonl`, sem diferenciar maiúsculas, exista o arquivo ou não. A recusa vem antes de abrir o banco e nada é criado. Um banco que já tenha esse nome precisa ser renomeado para ser operado.

### 12.3 Em que comandos vale
| Regra | `start` | `resume`, `pause`, `cancel`, `status` | `export`, `report` | `demo --database` |
| --- | --- | --- | --- | --- |
| Registra falha do banco e do stdout | sim | sim | sim | sim |
| Registra falha do arquivo de saída | não há | não há | sim | com `--output` |
| Recusa nome reservado | no banco | no banco | no banco e na saída | no banco e na saída |
| Pode criar o banco | sim | não | não | sim |
| `CANTOPEN` é recusa se o caminho | é ele próprio uma pasta, ou tem laço | não é arquivo regular, ou tem laço | não é arquivo regular, ou tem laço | é ele próprio uma pasta, ou tem laço |

`demo` sem `--database`, `replay`, `check-export` e `check-report` não usam banco e não registram, nem quando a saída falha. O nome reservado vale também para o `--output` do `demo` sem `--database`. `ledger-check` abre um banco, mas não é comando `control` nem runner: também não registra. A biblioteca (`Controller`, `Ledger`) continua levantando as mesmas exceções; o registro é dos comandos.

### 12.4 Limites declarados
| Limite | Vale em |
| --- | --- |
| Se o arquivo de incidentes também falhar (pasta do banco ausente, pasta no lugar dele, disco ainda cheio depois do rollback), sai `"recorded": false` em stderr e o arquivo fica sem a linha inteira: ausente, vazio ou com ela cortada. O código continua 2 | todos os da §12.3 |
| Se o próprio stderr falhar, o código continua 2, mas a mensagem e a linha podem se perder. Essa falha não gera registro próprio; o de uma falha de E/S já foi gravado antes. Se o arquivo de incidentes também falhar, não resta registro | todos os da §12.3 |
| stdout ausente desde o início (`>&-` no shell) não dá erro de escrita: o resultado não é impresso, o comando segue, o código é o do trabalho feito e não há registro por isso | toda a CLI |
| stderr ausente desde o início (`2>&-`): a mensagem `EVO: ...` e a linha do registro não são impressas, **nem em stdout**; código e arquivo de incidentes não mudam. Em argumento inválido, o `argparse` escreve o texto de uso em stdout | toda a CLI |
| Ctrl-C não vira recusa: o comando termina pela interrupção, com traceback e sem registro (130 no shell, em Linux). O que foi confirmado permanece (§9.3) | `demo` |
| Outro nome para o arquivo de incidentes, como um hardlink, não é reconhecido pela regra do nome reservado | todos os da §12.3 |
| Banco que some entre a consulta do caminho e a abertura: pode surgir um banco vazio no lugar, e o resultado é recusa sem registro | conferência final do `demo`; comandos `control`, exceto `start` |
| Banco com conteúdo corrompido também deixa registro, com `code` `SQLITE_CORRUPT`: o registro não distingue conteúdo inválido de leitura impossível | todos os da §12.3 |
| Processo morto, queda de energia e mídia não deixam registro: ele depende de o comando receber o erro | todos os da §12.3 |
| Duas falhas simultâneas no mesmo banco deixam duas linhas inteiras, talvez com uma vazia entre elas, em sistema de arquivos local no Linux. Em Windows e em rede não há garantia declarada | todos os da §12.3 |
| Falha depois do trabalho feito também dá código 2: em `start`, `resume`, `pause`, `cancel` e `demo` a mudança pode estar confirmada; em `export`, `report` e `demo --output` o arquivo pode estar completo | os citados |
| Saída cortada fica no lugar, e repetir o comando é recusado (`EEXIST`) até o operador removê-la. Ela não passa no verificador do seu formato: `check-export` (envelope), `check-report` (relatório) ou `replay` (v1 e `demo`). Se faltar só a quebra de linha final, o conteúdo está completo e passa | `export`, `report`, `demo --output` |
