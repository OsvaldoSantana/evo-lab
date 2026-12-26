# EVO-PROMPT-017 — handoff
26/12/2026 (UTC). Branch `claude/g01-correcoes-2`, PR #32, que continua em rascunho. Execução do autor: **nada aqui é aprovação** e esta missão não homologa o G01. Faltam reteste independente, julgamento e Windows, de outros responsáveis.

## Estado
O QA015-01 tem correção e teste. Os quatro gates saíram com exit 0 em clone limpo do GitHub, só desta branch, no SHA `730ffde`. Depois dele há apenas evidência (relatórios, mutação e este handoff); a varredura é repetida em cada commit antes do push. Um desvio da missão: o `verify_g01.py` rodou em segundo plano (ver Gates).

## Base e commits
| SHA | Conteúdo |
| --- | --- |
| f1c4830 | ponto de partida (head do PR #32) |
| 4acacf5 | merge da `main`, `a946232`, só `ops/metrics/`; árvore `4507ca7`, a prevista |
| 3ce32d8 | testes P1 a P6, vermelhos antes do código |
| 74600e8 | correção (último commit em `src/`) |
| 730ffde | contrato revisão 7, ADR-005, changelog, rastreabilidade, mutantes do gate, invólucro da mutação; **SHA dos gates** |
| 079cece | relatórios dos gates; a mutação foi medida aqui (`src/`, `tests/` e `scripts/` iguais aos de `730ffde`) |

## Achado QA015-01
Com `--stop-after`, o `demo` encerrava a execução com o `cancel` do operador, que dispensa `epoch` e posição. Agora chama `Controller.finish(run_id, epoch, position)`: numa única transação de escrita, valida a execução e só grava `cancelled` se o estado for exatamente `running` com o `epoch` recebido no `start` e a posição em que o runner parou. Se não for, nada é gravado e o `demo` termina com código 2, a causa e sem export. `cancel`, `advance`, `status` e `_command` não mudaram. Sem mudança de esquema, registro, saída ou export.

## P1 a P6
Vermelho: testes novos sobre `4acacf5`, sem código novo, 28 falhas (`vermelho-antes-do-codigo.txt`). Verde: a suíte inteira no gate.

| # | Ensaio | RED | GREEN |
| --- | --- | --- | --- |
| P1 | `pause`, `cancel`, runner substituído e `pause`+`resume` entre o último evento e o término, `--stop-after` 0, 3, 4 e 18 | 16 de 16 subensaios | passa; estados `paused/1/N`, `cancelled/1/N`, `running/2/N`, `complete/2/19`; `pause` e runner substituído retomam até o fim |
| P2 | término confirmado (0 e 4) e depois `pause`, `cancel`, `resume` | 2 de 2 | passa; códigos 2, 0, 2; `cancelled/1/N`; arquivo igual byte a byte ao do `demo` sem banco |
| P3 | o mesmo após `complete`, limite e `--stop-after` igual ao limite | passa (guarda) | passa; códigos 2, 2, 2; banco e arquivo intactos |
| P4 | morte real antes e depois do commit do término | 2 de 2 | passa; antes `running/1/4`, retomável; depois `cancelled/1/4`; sem arquivo de saída |
| P5 | `finish` com `epoch` e posição errados, `paused`, outro `epoch`, `cancelled` | 7 de 7 | passa; devolve o estado e não altera um byte do banco |
| P6 | transação do caso aceito e falha antes do commit | 1 de 1 | passa; um `BEGIN IMMEDIATE`, um `COMMIT`; a falha reverte tudo |

Só o P1 reproduz o defeito. P2, P4, P5 e P6 falhavam porque `finish`, o instante e a transação que eles observam ainda não existiam.

Os processos são reais; o comando do operador é outro processo `python -m evo control`. O instante é escolhido por `tests/demo_worker.py`, que envolve `Controller.advance` (P1) e `Controller.finish` (P2 e P4).

## Gates em clone limpo de 730ffde
Relatórios em `gates/`; no `verification.json` o caminho do clone foi trocado por `<repo>`.

| Comando | Exit | Resultado |
| --- | --- | --- |
| `uv sync --locked` | 0 | |
| `verify.py --profile release` | 0 | 235 testes, 31.871 subtestes, cobertura de ramos de `domain.py` 100% (o que o gate mede), 12/12 mutantes, 0 pulado |
| `verify_g01.py` | 0 | 122 testes, 1.336 subtestes, **71/71 mutantes**, 0 pulado |
| `check_schemas.py` (`--with jsonschema==4.26.0`) | 0 | 0 falhas |
| `scan_g01.py` | 0 | segredos e dependências PASS |

**Desvio:** a missão pede os gates em primeiro plano. `release`, schemas e varredura rodaram assim. O `verify_g01.py` passou de 10 minutos, o máximo de um comando em primeiro plano nesta sessão: a primeira tentativa foi interrompida pelo limite, já nos mutantes, e a que vale rodou em segundo plano. Antes, conferi que o SIGINT ali fica no tratamento padrão do Python, igual ao primeiro plano. Se o reteste exigir primeiro plano, é preciso um terminal sem esse limite.

Contra `9af46a2`, `correcao-009/etapa3/compare_with_base.py`: exit 0, 0 falhas (`compare-with-base.txt`).

## Mutantes do gate
O K46 foi reapontado para a chamada de `finish`, trocada por `(True, "cancelled")`. Novos: K66 volta ao `cancel` do operador; K67 sem conferir estado; K68 sem `epoch`; K69 sem posição; K70 conferência e escrita em transações separadas; K71 recusa ignorada pelo `demo`. Todos detectados.

## Mutation score
Só `control.py` medido agora (`mutation/measure.py`, classificação do 015), Linux, 1.706 s, em `079cece`.

**`control.py`: 786 de 834; 94,24% bruto, 99,62% ajustado** (mínimo 85%); 45 equivalentes, 3 lacunas aceitas e nenhum sem classificação.

- `finish`: 23 mutantes, 23 detectados.
- Os outros 811 têm os mesmos identificadores e o mesmo status do 015: nenhum antes detectado passou a sobreviver, e os 48 não detectados são os mesmos.
- As 3 lacunas aceitas vêm do 015 (`_require_controlled`, URI): não são observáveis num SQLite compilado com `USE_URI`. O ensaio do gestor citava 789 de 834; a diferença é desse tamanho, mas não conferi se é essa a causa.

Soma dos críticos, **juntando duas medições** (cinco módulos em `ac3cef4`, `control.py` em `079cece`):

| Módulo | Medido em | Detectados | Bruto | Ajustado |
| --- | --- | --- | --- | --- |
| domain | ac3cef4 | 854/855 | 99,88 | 100,00 |
| scheduler | ac3cef4 | 400/407 | 98,28 | 99,75 |
| ledger | ac3cef4 | 307/331 | 92,75 | 99,68 |
| manifest | ac3cef4 | 248/250 | 99,20 | 100,00 |
| jsontree | ac3cef4 | 114/129 | 88,37 | 89,06 |
| control | 079cece | 786/834 | 94,24 | 99,62 |
| **total** | duas | **2.709/2.806** | **96,54** | **99,30** |

## O que não foi repetido
- **Mutação dos cinco outros módulos:** `git diff --exit-code ac3cef4 HEAD` neles sai com 0. Desde então os testes só ganharam casos, e uma asserção de `test_jsontree.py` ficou mais estrita.
- **Benchmark:** o diff de `src/` contra `f1c4830` tem só o método novo e o trecho do `demo`, e nenhum caso de `bench_pair.py` usa `--stop-after`.
- **`check_cli_mutants.py` do 015:** `__main__.py` segue fora do limite, porque o mutmut não ativa mutantes em `python -m evo`. O trecho alterado é coberto por K46, K66 e K71.

## Tamanho (EVO-OPS-REC-001)
Delta contado de `4acacf5`, portanto sem o merge da `main`. O total do PR #32 é exceção legado.

| Classe | Previsto | Real (adições + exclusões) |
| --- | --- | --- |
| `src/` | 22 | 18 |
| Testes | 136 | 181 |
| `scripts/verify_g01.py` | 22 | 30 |
| Invólucro da mutação | 15 a 20 | 20 |
| **Revisáveis** | cerca de 200 (limite 400) | **249** |

À parte: contrato, ADR, changelog, rastreabilidade, handoff e relatórios gerados.

## Interpretações
- P2 pede stdout igual ao do `demo` sem banco. Uma linha difere por construção, `verified_ledger` (`true` com banco, `false` sem); a comparação troca só esse valor. O arquivo é comparado byte a byte.
- O parágrafo "Estado" do contrato ainda diz que a revisão 6 não teve revisão independente. Não mexi: a missão pede para não alegar revisão.

## Limites
- Só Linux e Python 3.12.3. Windows não foi exercitado; os testes novos usam o mesmo recurso de morte de processo dos anteriores, sem verificação lá.
- `--stop-after` não é gravado: uma execução que um comando preservou segue, se retomada, até o fim do manifesto (§9.3).
- `docs/traceability.csv` MD-11 continua `PARCIAL`.
- Integrar com commit de merge: a simulação do 015 mostrou que o squash quebra a varredura. Não repeti a simulação.
