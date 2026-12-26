# EVO-PROMPT-009 e 009-A — handoff
26/12/2026 (UTC). Branch `claude/g01-correcoes`, PR #29 em rascunho. Execução do autor; nada aqui é aprovação. Esta missão não homologa o G01.

# Etapa 3 (EVO-PROMPT-009-A, liberada após H1)
Checkpoint por rodada implementado conforme o contrato emendado (`CONTROL_G01.md` revisão 5, ADR-005). Os quatro gates passam em clone limpo de `74830bf`; **no HEAD publicado a varredura sai com exit 1** por um erro meu (ver abaixo). Faltam revisão independente e Windows. Relatórios dos gates em `etapa3/gates/`.

## Base e commits
| SHA | Conteúdo |
| --- | --- |
| 3cb0a56 | merge de `main` ba3c6bf (sem conflito); quatro gates com exit 0 antes de editar |
| 1f89a20 | emenda do contrato e do ADR-005, antes do código |
| 4c6ec16 | testes T1 a T12, vermelhos antes do código (107 falhas; `etapa3/vermelho-antes-do-codigo.txt`) |
| db6f8f1 | implementação |
| 47c47e9 | 20 mutantes novos no gate e benchmark pareado |
| a0580ee | correção do limite de aninhamento do `demo --database` (último commit em `src/`) |
| 09be1dc a 74830bf | comparação com 9af46a2, invólucro e evidência de mutação e benchmark, um teste novo |

Os commits deste handoff vêm depois de `74830bf` e só acrescentam documentos e evidência; o resultado dos gates sobre o HEAD publicado está no PR.

## Gates em clone limpo de 74830bf
O clone veio do repositório local, que só tem branches desta missão e a `main`.

| Comando | Exit | Resultado |
| --- | --- | --- |
| `uv sync --locked` | 0 | |
| `uv run --locked python scripts/verify.py --profile release --output <dir>` | 0 | 204 testes, 31.679 subtestes, cobertura de ramos 100%, 0 pulado |
| `uv run --locked python scripts/verify_g01.py --output <dir>` | 0 | 92 testes, 1.147 subtestes, 51/51 mutantes detectados, 0 pulado |
| `uv run -q --locked --with jsonschema==4.26.0 python scripts/check_schemas.py` | 0 | 0 falhas |
| `uv run --locked python scripts/scan_g01.py --output <dir>` | 0 | segredos e dependências PASS |

## Pendência: varredura
A varredura percorre o histórico de **todas** as referências presentes no clone. Por isso o resultado depende do que se clona. Medido em 26/12/2026, sem alterar a regra:

| Clone | `scan_g01.py` |
| --- | --- |
| direto do GitHub, todas as branches, mesmo na `main` | exit 1: centenas de achados de outras branches, anteriores a este PR |
| só a `main` | exit 0 |
| só a `main`, com este PR integrado por commit de merge | **exit 1: 1 achado, meu** |
| só a `main`, com este PR integrado por squash | **exit 1: 12 achados**, os SHAs de commit citados na evidência deixam de existir |
| só a `main`, com os commits posteriores a 74830bf refeitos e merge | exit 0 (simulação local, nada publicado) |

- O achado meu é o `lock_sha256` (SHA-256 do `uv.lock`, não é segredo) de um relatório de gate que salvei em 787ba64 como `release-verification.json`; a regra só explica o campo em arquivo chamado `verification.json`.
- O arquivo foi movido para `etapa3/gates/release/verification.json`, o que resolve o achado da árvore. O histórico mantém o nome antigo, e a regra exige que todos os caminhos de um conteúdo sejam explicados.
- **Decisão do gestor antes do merge:** autorizar a reescrita dos commits posteriores a 74830bf (push forçado só desta branch) e integrar com commit de merge. **Não usar squash.** Sem a reescrita, a integração deixa a varredura da `main` falhando.
- Os achados das outras branches (`claude/lucid-hopper-f881pm`, `ops/windows-g01`) não são deste PR e nada foi alterado lá.

## T1 a T12
Os testes estão em `tests/test_checkpoint.py` (C) e `tests/test_checkpoint_processes.py` (P).

| Item | Prova | Resultado |
| --- | --- | --- |
| T1 uma linha por rodada fechada | C `OneRowPerClosedRound` (complete, limit, rodada aberta, execuções intercaladas) | passa |
| T2 pausa e retomada em cada posição | C `test_pause_and_resume_at_each_position_changes_no_byte` | passa |
| T3 adulterações, a frio e com cache | C `TamperedCheckpoints` | passa; arquivo não muda |
| T4 tabela apagada não é recriada | C `test_a_dropped_table_is_not_recreated_by_another_start`; P `test_a_database_that_lost_the_table_takes_no_new_demo` | passa |
| T5 criação da tabela no `start` | C `test_start_creates_the_table_only_when_it_is_confirmed` | passa |
| T6 8 `start` concorrentes | P `ConcurrentStarts` | passa |
| T7 marcador selado no registro | C `test_marker_is_part_of_the_sealed_record` | passa |
| T8 registro anterior | C `PreviousRecords` (SQL); `etapa3/compare_with_base.py` (banco gravado pelo código 9af46a2) | passa |
| T9 morte real do processo | P `AbruptDeath` (antes da linha, depois dela sem commit, depois do commit) | passa |
| T10 gerador contra `random.Random` | C `ExpectedGeneratorState` | passa |
| T11 `demo` igual à base | P `Demo`; `compare_with_base.py`, 9 variantes | igual em stdout, export, `runs`, `events`; `ledger-check` 0 |
| T12 `control` igual à base | `compare_with_base.py`, 3 variantes | eventos, status, export v1, envelope e `manifest_hash` iguais |

Saída da comparação: `etapa3/compare_with_base.txt` (23 verificações, 0 falhas; candidato 74830bf, já com a correção de aninhamento). A base recusa operar um registro novo (`Unsupported control contract`) e o `ledger-check` dela ainda o lê.

## Mutantes e mutation score
- Gate: 30 mutantes anteriores mais K31 a K51, todos detectados. Só acréscimos em `scripts/verify_g01.py`.
- `measure_mutation.py`, módulos críticos: 2.567 de 2.652 detectados; 96,79% bruto, **99,81% ajustado** (mínimo 85%); 80 equivalentes justificados; nenhum sem classificação. `control.py`: 94,41% bruto, 99,46% ajustado.
- Fora do limite: `__main__.py` 34% e `control_cli.py` 21%. O mutmut não ativa mutantes em `python -m evo`. Dos 44 sobreviventes novos de `__main__.py`, 43 são detectados quando aplicados a uma cópia (`check_cli_mutants.py`) e 1 é equivalente.
- A medição precisou de um invólucro (`etapa3/mutation/measure.py`), porque `measure_mutation.py` está fora do escopo e não roda a suíte atual: copia `contracts/` e deixa fora **da medição** um teste que lê `evidence/` e dois de profundidade de recursão. O primeiro e um dos dois de profundidade já existiam antes desta etapa.
- Um sobrevivente de `control.py` não era equivalente (o filtro que ignora um gatilho chamado `checkpoints`). Teste acrescentado em a15f961, depois da medição, e verificado contra o mutante à parte.

## Benchmark contra 9af46a2
7 repetições após 1 descartada, ordem alternada, 4 CPUs, Python 3.12.3, SQLite 3.45.1. Medianas, com dispersão e amostras em `etapa3/bench/bench-pair.json`. Candidato medido: 8cc985b (mesmo `src/` de a0580ee).

| Caso (ms) | 100 eventos | | | 700 eventos | | |
| --- | --- | --- | --- | --- | --- | --- |
| | base | novo | Δ | base | novo | Δ |
| `advance` que fecha rodada, frio | 12,11 | 14,58 | +20,5% | 77,70 | 93,79 | +20,7% |
| `advance` que fecha rodada, aquecido | 12,04 | 12,47 | +3,6% | 77,46 | 78,98 | +2,0% |
| `advance` sem fechar, frio | 12,16 | 14,57 | +19,8% | 77,72 | 93,86 | +20,8% |
| `advance` sem fechar, aquecido | 12,12 | 12,44 | +2,6% | 77,60 | 78,44 | +1,1% |
| `status`, frio | 11,16 | 13,51 | +21,0% | 76,51 | 92,15 | +20,4% |
| `status`, aquecido | 11,09 | 11,31 | +1,9% | 76,43 | 77,66 | +1,6% |

| `demo --database` (processo inteiro, ms) | base | novo | Δ |
| --- | --- | --- | --- |
| padrão | 90,9 | 105,2 | +15,7% |
| 100 eventos | 694,6 | 763,5 | +9,9% |
| 700 eventos | 26.714 | 28.594 | +7,0% |

| Tamanho e memória | 100 base | 100 novo | 700 base | 700 novo |
| --- | --- | --- | --- | --- |
| banco controlado (KiB) | 60 | 268 | 252 | 1.660 |
| pico de RSS de um `status` (KiB) | 22.400 | 22.880 | 23.668 | 25.684 |

- Nenhum caso passa de 35%, nem o aquecido de 20%.
- **Alerta PIT-001 §06 (20%) a frio, esperado:** um controlador novo reconstrói o texto do gerador de cada rodada fechada para conferi-lo (625 inteiros por rodada). No perfil de um `status` a frio com 700 eventos, essa reconstrução responde por quase todo o tempo da conferência. Um processo que avança várias vezes paga isso uma vez.
- O banco cresce cerca de 6,6 vezes em 700 eventos; o estado do gerador (cerca de 6,7 KB por rodada) é cerca de 93% de cada linha.
- `bench_g01.py` rodou sem alteração (base 17a2fa4, não mede o checkpoint): maior diferença pareada +0,5%.

## Defeito encontrado e corrigido nesta etapa
Gravando pelo controlador, o `demo --database` aceitava um nível a menos de aninhamento (495 em vez de 496) e, nesse nível, recusava **depois de gravar 4 eventos**. O controlador copia as mesmas ações alguns frames mais fundo. Corrigido com folga de 32 frames só durante a gravação (a0580ee), com teste e mutante K51.

O teste `test_a_row_for_it_is_refused_and_so_is_a_wrong_table`, commitado vermelho, tinha um defeito próprio: mantinha a conexão aberta enquanto o arquivo era restaurado, e o SQLite reaproveitava o cache de páginas. Corrigido em db6f8f1 abrindo de novo; as asserções não mudaram.

## Limites e pontos para o revisor
- Tudo em Linux, Python 3.12. `src/` mudou: falta Windows no candidato; nada foi disparado.
- Revisão independente pendente. MD-11 fica `PARCIAL`.
- Aninhamento extremo: `demo --database` e `ledger-check` aceitam até 496 níveis, mas num banco gravado assim `control status` aceita só até 494 e `control export` até 493; acima disso recusam com mensagem, sem alterar o arquivo.
- `demo --database` agora grava uma execução controlável: um `control pause` ou `cancel` concorrente faz o `demo` terminar com `event mismatch before persistence`, mensagem pouco clara para essa causa. Interrompido no meio, o `demo` deixa a execução em `running`.
- O `demo` passa a esperar o bloqueio do banco por 30 s (controlador), não 5 s (ledger).
- A correção de aninhamento muda o limite de recursão do processo durante a gravação. O revisor pode preferir outra solução.
- `main` avançou para 006dcb2 durante o trabalho, só em documentos e evidência; o merge é limpo e não foi feito.
- Os 5 commits das etapas 1 e 2 (ba6815f a 04e4653) têm `Co-Authored-By`, feitos antes de a regra valer para esta branch. Reescrever histórico não está autorizado; decisão do gestor no merge.

# Etapas 1 e 2 (EVO-PROMPT-009)
Base `main` 9af46a21380e47ff0d68bc3238ebbfb29c3dff3d.

| SHA | Conteúdo |
| --- | --- |
| ba6815f | testes novos, que falham na base |
| 40294089d00da3f637d8e13e270870109036c2ec | correção de A e B (gates da etapa 1) |
| a89a6e2 | evidência da etapa 1 |
| 7c1da8f78e79b5f28bc96f20600a9da23b9f4da8 | ADR-005 e contrato revisão 4 (gates da etapa 2) |

| Etapa | release | G01 | varredura |
| --- | --- | --- | --- |
| 1 (4029408) | exit 0: 170 testes, 30.858 subtestes | exit 0: 59 testes, 30/30 mutações | exit 0: 0 sem regra |
| 2 (7c1da8f) | exit 0: 170 testes, 30.858 subtestes | exit 0: 59 testes, 30/30 mutações | exit 0: 0 sem regra |

Comandos: `etapa1/commands.txt`, `etapa2/commands.txt`.

| Defeito | Antes (9af46a2) | Depois (4029408) |
| --- | --- | --- |
| A, NC-G01-01 (média): `ledger-check` com `true` ou `1.0` no lugar de `1` em ação recusada | exit 0, `verified_ledger: true` | exit 2, `EVO: ledger differs from saved run` |
| B, NC-D00-B (baixa): 100.000 listas aninhadas em `replay`, `ledger-check`, `demo` | exit 1, traceback `RecursionError` | exit 2, `EVO: input JSON is nested too deeply` |
| JZ-01 (média): comparação sem teste negativo | removida, 164 testes passam | removida, o arquivo novo falha |

- A comparação de `demo` tinha o mesmo defeito e foi corrigida. O teste usa um gatilho SQLite que retipa o registro durante a gravação.
- B também ocorria entre 500 e 990 níveis no `demo` (o parser aceita, o `deepcopy` estoura); coberto por teste próprio.
- Nenhuma troca alterou ação aceita, estado, escore ou hash. O achado não sobe para ALTO.
- Não mudaram: formato, contrato P0, export, envelope. O v1 isolado continua sem prender o conteúdo de ações recusadas (`CONTROL_G01.md` §6).
