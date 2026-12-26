# EVO-PROMPT-015 — handoff
26/12/2026 (UTC). Branch `claude/g01-correcoes-2`, sucessora da branch do PR #29, que ficou como estava (`a97e936`, rascunho). Execução do autor: **nada aqui é aprovação** e esta missão não homologa o G01. Faltam Windows, revisão independente e julgamento, de outros responsáveis.

## Estado
Os cinco achados têm correção e teste. Os quatro gates saíram com exit 0 em clone limpo e só desta branch, no SHA `3398bdf`. Depois dele há apenas este handoff e os relatórios dos gates; a varredura foi repetida no commit que os acrescenta, antes do push.

## Base e commits
| SHA | Conteúdo |
| --- | --- |
| a7c01f2 | árvore do PR #29 recommitada sobre `74830bf` (árvore `dbb58f0`, conferida) |
| 7f6c07a | único merge da `main`, `006dcb2` (árvore `632a14b`, conferida) |
| 490deed | testes N1 a N10, vermelhos antes do código (`vermelho-antes-do-codigo.txt`) |
| ac1ba5c | implementação (último commit em `src/`) |
| 51ef5b7, a3f18ce | contrato revisão 6, ADR-006, mutantes do gate, comparação com a base, invólucro da medição |
| a803aea, d030a9f | retratos parciais do log de mutação, publicados com a medição ainda rodando; substituídos depois |
| ac3cef4 | testes de Hypothesis ajustados para o mutmut |
| e76f2fc, c44390d | evidência de mutação e dois testes para as lacunas que ela mostrou |
| 3398bdf | benchmark; **SHA dos gates** |

`787ba64`, `1c67bdb` e `a97e936` não são ancestrais. Depois do passo 0 a `main` avançou para `a946232`, só em `ops/metrics/`; não foi incorporada, porque a missão previa um único merge.

## Achados
| Achado | Correção | Prova |
| --- | --- | --- |
| QA009-01 (alta): execução gravada que os comandos recusavam | Limite único de 1.000 contêineres por ação, conferido antes de gravar; validação, cópia e texto indentado sem recursão (`src/evo/jsontree.py`, contrato §10, ADR-006) | `tests/test_nesting.py`; `compare_depths.txt`: os 16 usos medidos aceitam 999 listas em `v` (antes, de 493 a 990) |
| QA009-02: varredura com exit 1 | Branch sucessora sem o relatório salvo com outro nome; regra inalterada | `scan_g01.py` exit 0 antes de cada push e no gate |
| QA009-03: `demo` interrompido dizia `event mismatch` | Informa pausa, cancelamento ou outro runner, com o número de eventos confirmados; exit 2 | `tests/test_demo_operator.py` |
| QA009-04: prazo de lock fora do contrato | §9.3 registra os 30 s e o comportamento sob comandos concorrentes | contrato revisão 6 |
| QA009-05: banco em UTF-16 recusado | Texto decodificado pela codificação do arquivo antes da comparação; nada é convertido no arquivo | `tests/test_utf16.py` |

## N1 a N10
| # | Onde | Resultado |
| --- | --- | --- |
| N1 fronteira e além em cada comando | `test_nesting.EveryCommand`, listas, objetos e mistura | passa |
| N2 ação nunca usada | `test_an_action_the_run_never_uses_counts_too` | passa. `replay` e `ledger-check` não recebem planos; neles não há caso "além" por ação não usada |
| N3 `complete`, `limit`, `cancelled` na fronteira | `TerminalStates` | passa |
| N4 morte real após 0, 1, 4, 7 e 23 eventos, por `demo` e `control start` | `RealDeath` | passa; retomada igual byte a byte à corrida contínua |
| N5 registro parado em `running` | `RecordOfAnEarlierVersion`; `compare_depths.py` com bancos gravados por `9af46a2` em 494, 495, 700 e 982 listas | passa |
| N6 `sys.setrecursionlimit(100)` | `SmallStack` | passa |
| N7 `jsontree` contra `json.dumps`, ordem de chaves, cópia, autorreferência | `tests/test_jsontree.py` | passa |
| N8 nada passou a ser recusado | `compare_depths.py` em 1, 493, 496, 982 e 990 | 163 invocações com exit 0 na base, 0 diferenças; 31 das 40 recusadas pela base agora passam |
| N9 `pause`, `cancel`, `pause`+`resume` e runner substituído, processos reais | `test_demo_operator.py` com `demo_worker.py` | passa |
| N10 UTF-16le e UTF-16be | `test_utf16.py` | passa; linhas e export iguais aos do UTF-8; adulterações do T3 e surrogate isolado recusados |

## Gates em clone limpo de 3398bdf
Clone do GitHub com `--single-branch`, em primeiro plano. Relatórios em `gates/`; no `verification.json` o caminho do clone foi trocado por `<repo>`.

| Comando | Exit | Resultado |
| --- | --- | --- |
| `uv sync --locked` | 0 | |
| `verify.py --profile release` | 0 | 229 testes, 31.841 subtestes, cobertura de ramos de `domain.py` 100% (o que o gate mede), 12/12 mutantes, 0 pulado |
| `verify_g01.py` | 0 | 116 testes, 1.306 subtestes, 65/65 mutantes, 0 pulado |
| `check_schemas.py` (`--with jsonschema==4.26.0`) | 0 | 0 falhas |
| `scan_g01.py` | 0 | segredos e dependências PASS |

## Mutantes do gate
K51 saiu, porque a linha que ele alterava não existe mais. K51 a K65 são novos: sem limite; limite em 990; margens de planos, documento, evento e selado; cópia rasa; `deepcopy` de volta; profundidade relatada como dado inválido; UTF-16 lido como UTF-8; causa ignorada; causa sempre igual; contagem deslocada; texto recursivo no `demo` e no export. `test_jsontree.py` fica por último na lista, porque sem limite os valores autorreferentes dele não terminam.

## Mutation score
`measure_mutation.py` com `jsontree.py` em `CRITICAL` (única mudança), Linux, medido em `ac3cef4`. **Críticos: 2.686 de 2.783; 96,51% bruto, 99,30% ajustado** (mínimo 85%); 78 equivalentes; nenhum sem classificação.

| Módulo | Detectados | Bruto | Ajustado |
| --- | --- | --- | --- |
| domain | 854/855 | 99,88 | 100,00 |
| scheduler | 400/407 | 98,28 | 99,75 |
| ledger | 307/331 | 92,75 | 99,68 |
| control | 763/811 | 94,08 | 99,61 |
| manifest | 248/250 | 99,20 | 100,00 |
| jsontree | 114/129 | 88,37 | 89,06 |

- **Duas lacunas reais**, ainda contadas como não detectadas no número acima: `replay` aceitaria `stop_after` 5.0 e a mensagem de dado não JSON não era conferida inteira (13 mutantes). Testes acrescentados em c44390d; `replay` e uma variante por ponto da mensagem foram conferidos em cópia. A medição não foi repetida depois.
- Dois mutantes de `indented` terminaram com o processo encerrado pelo sistema (SIGKILL) antes de um teste falhar, provavelmente por memória: uma string passa a ser percorrida como lista sem fim. `test_examples` falha nos dois quando aplicados a uma cópia.
- Fora do limite: `__main__.py` 36,6% e `control_cli.py` 21,3%, porque o mutmut não ativa mutantes em `python -m evo`. Os 20 sobreviventes novos deles são detectados pelos testes de processo (`mutation/cli-mutants.json`).
- A medição deixou fora só `test_imports_stay_local` e `test_the_repro_output_hash_is_recomputed`. Os testes de profundidade entraram.
- A primeira tentativa falhou antes do primeiro mutante: o mutmut roda a suíte duas vezes no mesmo processo e o Hypothesis recusa um método `@given` chamado em outra instância.

## Benchmark contra 9af46a2
`correcao-009/etapa3/bench_pair.py`, 7 repetições, 4 CPUs, Python 3.12.3, SQLite 3.45.1; candidato c44390d. Carga média de 1 min antes do início: 2,79, resíduo da varredura rodada logo antes; nenhum outro processo durante a medição. Dentro dos limites (35%; 20% aquecido). Amostras em `bench/bench-pair.json`.

| Caso | 100 eventos, frio | 100, aquecido | 700, frio | 700, aquecido |
| --- | --- | --- | --- | --- |
| `advance` que fecha rodada | +13,5% | −0,3% | +11,1% | −2,6% |
| `advance` no meio da rodada | +9,4% | −1,6% | +10,6% | −3,4% |
| `status` | +11,7% | −2,0% | +10,5% | −3,2% |

`demo --database`: +15,0% na fixture, +8,2% em 100 eventos, +3,7% em 700. O tamanho do banco cresce com os checkpoints, como no 009-A (700 eventos controlados: 258.048 → 1.699.840 bytes).

## Integração
Simulação local sobre a `main` `a946232`, sem publicar nada:

| Forma | `scan_g01.py` |
| --- | --- |
| só a `main` | exit 0 |
| com esta branch por **commit de merge** | exit 0 |
| com esta branch por **squash** | **exit 1**, 9 achados: SHAs de commit citados na evidência deixam de existir |

Integrar com commit de merge. A decisão é do gestor; nada foi integrado.

## Interpretações
- A mensagem da missão é `run ID was paused...; this demo recorded N events...`. Li `ID` e `N` como lugares a preencher: a saída é `run p0 was paused ...`.
- As profundidades de N8 (1, 493, 496, 982, 990) são listas dentro de `v`; a ação tem um contêiner a mais.

## Limites
- Só Linux e Python 3.12.3. Windows não foi exercitado. Os limites do JSON em C para 3.12.0, 3.12.1 e Windows vêm da missão, sem verificação minha.
- O `demo` não cede os 5 ms entre oportunidades. O contrato registra 0,82 s como maior espera observada (número da missão); em 24 tentativas aqui, a maior confirmação de `pause` levou 0,66 s. Não há promessa de prazo.
- Reverter o código devolve o limite antigo: antes, concluir ou cancelar e exportar execuções com ação acima de cerca de 490 níveis (§9.5).
- `docs/traceability.csv` MD-11 continua `PARCIAL`.
