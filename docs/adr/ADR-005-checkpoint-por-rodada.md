# ADR-005 — Checkpoint derivado ao fechar cada rodada
Estado: **aceito para implementação** (H1 de 26/12/2026, com emendas); não homologado. Contrato: `contracts/CONTROL_G01.md` revisão 5, §9. Desenho revisado sobre `9af46a2`; implementação sobre a junção com `ba3c6bf`. Requisito: MD-001 §05.2 (passo 9) e §06 (entidade `checkpoint`); achado JZ-02.

## Contexto
O ledger guarda o prefixo de eventos e só o snapshot mais recente. A retomada funciona pelo prefixo (ADR-001), mas não existe registro do estado ao fim de cada rodada, que o memorial pede. A ADR-001 rejeitou um checkpoint **em JSON separado** (duas fontes de verdade sem atomicidade comum) e não registrou exceção ao passo 9.

## Decisão
1. Tabela aditiva no mesmo SQLite:
   `checkpoints(run_id TEXT, event_id INTEGER, state_hash TEXT, canonical_state TEXT, environmental_rng_state TEXT)`, todas `NOT NULL`, chave `(run_id, event_id)`.
   `event_id` é o `seq` do evento que fecha a rodada (o ledger identifica evento por `(run_id, seq)`; não há outra coluna de identificação). A rodada é `event_id / população` e não é gravada.
   Chave estrangeira `(run_id, event_id)` → `events(run_id, seq)`. A definição em `sqlite_master` tem de ser exatamente a do código: coluna a mais ou a menos, outro tipo ou visão no lugar da tabela é corrupção.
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
- Só `start` cria a tabela, dentro da sua transação `BEGIN IMMEDIATE`: (a) se ela existe, confere a definição; (b) se não existe e algum registro de `controls` tem `contract` diferente de `"evo-control/1"`, recusa com `Checkpoint table is missing`, sem gravar nada; (c) se não existe e não há registro assim, cria, inclusive num banco antigo que receba uma execução nova. Motivo: com `CREATE TABLE IF NOT EXISTS`, um `DROP TABLE` seguido de `start` de outro `run_id` apagava o sinal de corrupção de execuções sem rodada fechada.
- O marcador no registro é necessário porque a ausência da tabela não pode significar "não conferir": bastaria um `DROP TABLE` para desligar a validação.

Alternativas rejeitadas: coluna nova em `controls` (DDL em banco antigo e quebra do `INSERT` atual); tabela marcadora separada (apagável junto); decidir pela existência da tabela (um banco pode ter execuções antigas e novas).

### `demo` e execuções P0 sem controle
`demo --database` passa a gravar pelo `Controller`: `start` com a seed, os planos e o limite do comando, uma oportunidade por evento e `cancel` quando `--stop-after` interrompe. Assim toda execução que um comando grava tem checkpoint, sem exceção ao passo 9. A saída e o arquivo de `--output` não mudam; o banco passa a ter registro de controle. O término programado de `--stop-after` deixou de usar `cancel`, que é do operador e dispensa `epoch`, e passou a gravar só enquanto o runner ainda detém a execução (contrato revisão 7, QA015-01).

`demo` sem `--database`, `run_scripted` e `replay` não gravam ledger, eventos nem checkpoint: o checkpoint é registro do ledger (MD-001 §05.1, M07; §06), e a rodada é recalculável do documento. `Ledger.create` e `Ledger.append` permanecem como biblioteca (`RUNNER.md`, D06), sem seed e sem checkpoint; nenhum comando grava por eles.

Rejeitadas: exceção ao passo 9 para o `demo` (dispensável); guardar a seed no ledger P0 (muda contrato protegido); passar o `demo` sem banco por um ledger em memória (1.000 rodadas hoje levam cerca de 1 s, e o custo do ledger é quadrático).

### Export v1 e envelope
Não mudam: mesmas chaves, mesmos valores, mesmo `manifest_hash`, mesmas regras de `replay`, `ledger-check` e `check-export`. O checkpoint não é exportado (é recalculável de cenário, eventos, seed e limite). Esses três verificadores não leem `checkpoints`.

### Custo
Estimativa com protótipo descartável (não é o benchmark de aceite), cenário P0, 4 atores, uma validação completa:

| Rodadas (eventos) | Carga atual do ledger | Conferência a mais, sem cache |
| --- | --- | --- |
| 12 (48) | 5 ms | 1 ms |
| 200 (800) | 84 ms | 16 ms |
| 1.000 (4.000) | 420 ms | 81 ms |

São cerca de 19%, quase tudo na serialização canônica do estado do RNG (~70 µs por rodada). Como o texto esperado é função pura de `(seed, atores, k)`, o `Controller` o memoriza para uma única combinação de seed e atores ordenados por vez, estendendo a sequência à medida que as rodadas fecham. O cache nunca contém dado lido do banco nem resultado de conferência. Assim o runner paga o cálculo uma vez por rodada; um comando isolado (`status`, `pause`) paga os ~19% na primeira validação do processo.

Espaço: ~6,7 KB de estado de RNG por linha, mais o estado canônico (461 bytes no P0; ~100 KB com as coleções nos máximos). P0 com 12 rodadas: ~86 KB. Pior caso de 1.000 rodadas com coleções máximas: da ordem de 100 MB. Escrita: um `INSERT` por rodada.

A etapa 3 roda `scripts/bench_g01.py` como está (ele pareia contra `17a2fa4` e não mede o checkpoint) e, à parte, um roteiro pareado contra `9af46a2`, com 5 repetições ou mais e máquina ociosa. Vale o alerta de 20% do PIT-001 §06.

### Rollback
Reverter os commits. Nenhum dado foi migrado e os eventos não mudam: `Ledger.load`, `replay` e `ledger-check` continuam lendo tudo, e o trigger continua barrando `Ledger.append` em execução controlada. Porém o código anterior **recusa operar** execuções `evo-control/1+checkpoint` ("Unsupported control contract"), inclusive `export` e `cancel`. É intencional (falha fechada: ele avançaria sem gravar checkpoint). Antes de reverter, concluir ou cancelar e exportar essas execuções com o código novo. Não apagar a tabela nem editar registros.

## Alternativas de desenho rejeitadas
- **Retomar ou conferir a partir do checkpoint**, sem replay do prefixo: tornaria o derivado uma segunda autoridade.
- **Só `state_hash`:** não atende MD-001 §06.
- **`environmental_rng_state` como `{seed, k}`:** é a receita, não o estado.
- **Codificação binária compacta do estado:** reduz espaço, mas perde a inspeção direta e acrescenta um formato.
- **Repetir em `control.py` o sorteio de `_schedule`** (proposta anterior): duas cópias da mesma regra (PIT-001 §03). Adotado um helper puro em `scheduler.py`.
- **Triggers protegendo `checkpoints`:** o dado é conferido na leitura; o trigger não protegeria contra quem edita o arquivo.

## Limites
- **IR-04 permanece:** quem recalcular o `control_hash` pode rebaixar o registro para `evo-control/1` e apagar os checkpoints sem ser notado. Apagar a linha de `controls` também devolve a execução ao estado v1.
- Linhas órfãs de `run_id` sem registro de controle não são examinadas.
- O estado do RNG depende de `random.Random` no Python 3.12 (o mesmo de que o schedule já depende). Seeds `s` e `-s` dão o mesmo estado, como já declarado em §6.2.
- Ramificar ou retomar a partir de checkpoint está fora do escopo (MD-001 §08 P3, D15).

## Consequências para a etapa 3
- `src/evo/control.py`: tabela, gravação, conferência, cache. `ledger.py` não muda: o replay já confere cada `event.state_hash`, e `sha256(canonical_state)` igual a ele prova o texto canônico do estado naquele ponto.
- `src/evo/scheduler.py`: um helper puro com o sorteio de uma rodada (lista nova ordenada, um `shuffle`), usado por `_schedule` e por `control.py`, com a mesma sequência de sorteio. `scheduler.py` não é caminho protegido do gate.
- `src/evo/__main__.py`: o ramo `demo --database` grava pelo `Controller`.
- Provas que deixam de valer com a mudança no escalonador: mutation score, benchmark e Windows. As três já teriam de ser repetidas por causa de `control.py`.
- Testes novos, em arquivo novo: exatamente uma linha por rodada fechada; cada campo adulterado, linha removida, linha extra e tabela apagada recusados; morte antes e depois do commit; pausa e retomada iguais à corrida contínua; registro antigo. Um teste existente muda, por consequência do `demo`: em `tests/test_cli_refusals.py`, um registro trocado antes do último evento passa a ser recusado mais cedo.
- `scripts/verify_g01.py`: só acréscimos de mutantes e de arquivos de teste. Mutation score crítico ≥ 85% com sobreviventes classificados.

## Respostas do H1 (26/12/2026)
1. Tabela ausente (H1-009-01): `start` decide sob o lock de escrita, antes de qualquer DDL; com registro marcado, recusa sem gravar.
2. RNG: um helper puro em `scheduler.py`, usado por `_schedule` e por `control.py`; nenhum gate muda.
3. `demo --database` grava pelo `Controller`; não há exceção ao MD-001.
4. Rodada aberta em `complete`, `cancelled` ou `paused` não tem checkpoint.
5. Registros `"evo-control/1"` continuam operáveis, sem checkpoint, sem migração e sem preenchimento.
6. H1-009-03 e 04: representação, cache, erros, estrutura e chave estrangeira fixados no contrato §9.
