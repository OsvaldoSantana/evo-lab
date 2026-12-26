# ADR-005 — Checkpoint derivado ao fechar cada rodada
Estado: **proposto, aguardando revisão independente H1**. Nenhum código desta decisão foi escrito. Base: `9af46a2`. Contrato: `contracts/CONTROL_G01.md` revisão 4, §9. Requisito: MD-001 §05.2 (passo 9) e §06 (entidade `checkpoint`); achado JZ-02.

## Contexto
O ledger guarda o prefixo de eventos e só o snapshot mais recente. A retomada funciona pelo prefixo (ADR-001), mas não existe registro do estado ao fim de cada rodada, que o memorial pede. A ADR-001 rejeitou um checkpoint **em JSON separado** (duas fontes de verdade sem atomicidade comum) e não registrou exceção ao passo 9.

## Decisão
1. Tabela aditiva no mesmo SQLite:
   `checkpoints(run_id TEXT, event_id INTEGER, state_hash TEXT, canonical_state TEXT, environmental_rng_state TEXT)`, todas `NOT NULL`, chave `(run_id, event_id)`.
   `event_id` é o `seq` do evento que fecha a rodada (o ledger identifica evento por `(run_id, seq)`; não há outra coluna de identificação). A rodada é `event_id / população` e não é gravada.
2. **Rodada fechada** é a que teve confirmadas todas as oportunidades agendadas, uma por ator: `seq` múltiplo da população. A linha é inserida por `advance` na mesma transação `BEGIN IMMEDIATE` do evento, na ordem controle → evento → snapshot → checkpoint → commit. Morte do processo deixa os quatro ou nenhum.
3. `environmental_rng_state` é o JSON canônico de `[versão, estado_interno, gauss_next]`, o `getstate()` de `random.Random(seed)` depois de `k` embaralhamentos da lista ordenada de atores (`k` = rodadas fechadas): o estado no fechamento da rodada `k`, antes de sortear a `k+1`.
4. O checkpoint é **derivado, nunca fonte de verdade**. Nenhuma operação o lê para calcular progresso, estado ou ordem; a retomada continua partindo do prefixo. A validação (§5) o confere e falha fechada se faltar, sobrar ou divergir.
5. O registro de controle das execuções criadas a partir desta mudança grava `contract = "evo-control/1+checkpoint"` na coluna de `controls`. É o identificador do **formato do registro**, coberto pelo `control_hash`. O contrato de comportamento, informado por `status`, export e `manifest_hash`, continua `evo-control/1`.

## Decisões que o requisito não fixa

### Fim no meio da rodada
Sem checkpoint para a rodada aberta.
- `complete`: a conclusão pode ocorrer no meio da rodada (fixture, seed 42: 19 eventos, rodada 5 com 3). A rodada não fechou. O estado final já é gravado e conferido em `runs`. Se a última tarefa cai no último turno da rodada, o checkpoint é gravado como em qualquer outra.
- `cancelled`: o cancelamento é um comando, não um evento. Não há "transação do evento que fecha a rodada", e gravar no `cancel` criaria um segundo caminho de escrita.
- `limit`: o schedule acaba sempre em fim de rodada; a última linha existe.
- `paused` no meio da rodada: a linha nasce quando a rodada fechar, após `resume`.

Alternativa rejeitada: gravar também no evento terminal. "Checkpoint" deixaria de significar "fim de rodada", e a regra de conferência passaria a ter um segundo caso, sem informação nova sobre o RNG.

### Bancos controlados criados antes
Sem migração, sem preenchimento retroativo e sem DDL fora do `start`.
- Registro `evo-control/1` continua operando como antes (status, pause, resume, cancel, export), sem gravar nem exigir checkpoint. Linha de checkpoint para ele é "sobra" e é recusada.
- Só `start` cria a tabela (mesma regra de `controls`, §5), inclusive num banco antigo que receba uma execução nova; as execuções antigas não são tocadas.
- O marcador no registro é necessário porque a ausência da tabela não pode significar "não conferir": bastaria um `DROP TABLE` para desligar a validação.

Alternativas rejeitadas: coluna nova em `controls` (DDL em banco antigo e quebra do `INSERT` atual); tabela marcadora separada (apagável junto); decidir pela existência da tabela (um banco pode ter execuções antigas e novas).

### Execuções P0 sem controle
`demo` (com ou sem `--database`), `run_scripted`, `Ledger.append` direto e os documentos v1 **ficam sem checkpoint**. O ledger P0 não guarda a seed, logo o estado do RNG não poderia ser conferido; gravá-lo sem conferência contrariaria o item 4, e guardar a seed mudaria o contrato P0. O passo 9 fica atendido **apenas para execuções controladas** (`evo control`). Para `demo`, a saída de JZ-02 exige exceção expressa do titular.

### Export v1 e envelope
Não mudam: mesmas chaves, mesmos valores, mesmo `manifest_hash`, mesmas regras de `replay`, `ledger-check` e `check-export`. O checkpoint não é exportado (é recalculável de cenário, eventos, seed e limite). Esses três verificadores não leem `checkpoints`.

### Custo
Estimativa com protótipo descartável (não é o benchmark de aceite), cenário P0, 4 atores, uma validação completa:

| Rodadas (eventos) | Carga atual do ledger | Conferência a mais, sem cache |
| --- | --- | --- |
| 12 (48) | 5 ms | 1 ms |
| 200 (800) | 84 ms | 16 ms |
| 1.000 (4.000) | 420 ms | 81 ms |

São cerca de 19%, quase tudo na serialização canônica do estado do RNG (~70 µs por rodada). Como o texto esperado é função pura de `(seed, atores, k)`, o `Controller` o memoriza por instância, estendendo a sequência à medida que as rodadas fecham. O cache nunca contém dado lido do banco. Assim o runner paga o cálculo uma vez por rodada; um comando isolado (`status`, `pause`) paga os ~19% na primeira validação do processo.

Espaço: ~6,7 KB de estado de RNG por linha, mais o estado canônico (461 bytes no P0; ~100 KB com as coleções nos máximos). P0 com 12 rodadas: ~86 KB. Pior caso de 1.000 rodadas com coleções máximas: da ordem de 100 MB. Escrita: um `INSERT` por rodada.

A etapa 3 mede com `scripts/bench_g01.py` (≥ 5 repetições, máquina ociosa) na base `9af46a2` e no candidato e compara os casos controlados, já que o script só pareia contra `17a2fa4`. Vale o alerta de 20% do PIT-001 §06.

### Rollback
Reverter os commits. Nenhum dado foi migrado e os eventos não mudam: `Ledger.load`, `replay` e `ledger-check` continuam lendo tudo, e o trigger continua barrando `Ledger.append` em execução controlada. Porém o código anterior **recusa operar** execuções `evo-control/1+checkpoint` ("Unsupported control contract"), inclusive `export` e `cancel`. É intencional (falha fechada: ele avançaria sem gravar checkpoint). Antes de reverter, concluir ou cancelar e exportar essas execuções com o código novo. Não apagar a tabela nem editar registros.

## Alternativas de desenho rejeitadas
- **Retomar ou conferir a partir do checkpoint**, sem replay do prefixo: tornaria o derivado uma segunda autoridade.
- **Só `state_hash`:** não atende MD-001 §06.
- **`environmental_rng_state` como `{seed, k}`:** é a receita, não o estado.
- **Codificação binária compacta do estado:** reduz espaço, mas perde a inspeção direta e acrescenta um formato.
- **Triggers protegendo `checkpoints`:** o dado é conferido na leitura; o trigger não protegeria contra quem edita o arquivo.

## Limites
- **IR-04 permanece:** quem recalcular o `control_hash` pode rebaixar o registro para `evo-control/1` e apagar os checkpoints sem ser notado. Apagar a linha de `controls` também devolve a execução ao estado v1.
- Linhas órfãs de `run_id` sem registro de controle não são examinadas.
- O estado do RNG depende de `random.Random` no Python 3.12 (o mesmo de que o schedule já depende). Seeds `s` e `-s` dão o mesmo estado, como já declarado em §6.2.
- Ramificar ou retomar a partir de checkpoint está fora do escopo (MD-001 §08 P3, D15).

## Consequências para a etapa 3
- `src/evo/control.py`: tabela, gravação, conferência, cache. `ledger.py` não muda: o replay já confere cada `event.state_hash`, e `sha256(canonical_state)` igual a ele prova o texto canônico do estado naquele ponto.
- O consumo do RNG (ordenar atores, um `shuffle` por rodada) fica repetido em `control.py`, porque `scheduler.py` está fora do escopo da missão. Um teste deve restaurar cada estado gravado e exigir que ele produza a rodada seguinte de `_schedule`.
- Testes novos, em arquivo novo: exatamente uma linha por rodada fechada; cada campo adulterado, linha removida, linha extra e tabela apagada recusados; morte antes e depois do commit; pausa e retomada iguais à corrida contínua; registro antigo. Pela leitura deles, os testes existentes não precisam mudar: o `reseal` lê a coluna `contract`, e `evo-control/2` continua desconhecido.
- `scripts/verify_g01.py`: só mutantes novos. Mutation score crítico ≥ 85% com sobreviventes classificados.

## Perguntas para o H1 e o gestor
1. Aceitar a repetição do consumo do RNG, ou ampliar o escopo para extrair um helper em `scheduler.py`?
2. Confirmar que rodada aberta em `complete`/`cancelled` não gera checkpoint.
3. Conceder a exceção do passo 9 para `demo`/P0 sem controle, ou exigir outra solução (que mudaria o contrato P0)?
4. Confirmar que registros antigos continuam operáveis sem checkpoint.
