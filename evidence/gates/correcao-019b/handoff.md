# EVO-PROMPT-019-B, B1 e B2 — handoff
27/12/2026 (UTC). Dois PRs empilhados, em rascunho, com uma só rodada de QA e juiz no SHA final do B2. Execução do autor: **nada aqui é aprovação** e nenhum status da matriz mudou.

| PR | Branch | Base |
| --- | --- | --- |
| B1 | `claude/g01-falha-es` | `main` em `f4ae052` |
| B2 | `claude/g01-falha-es-2` | branch do B1 |

## Itens pedidos
| Item | Situação | Onde e prova |
| --- | --- | --- |
| 1 registro em arquivo e em stderr | com prova | B1: H5 a H8, `Classification`; B2: H4, H17 |
| 2 arquivo não gravável, `recorded: false` | com prova | B1: H3, H5 |
| 3 todos os comandos que usam banco | com prova | B1: H1, H2; B2: H4, H9, H10, H12 |
| 4 falha de saída, `demo`, `CANTOPEN` | com prova | B1: H1, H3, H14; B2: H9, H15, H16, H19 |
| 5 classificação por código primário | com prova | B1: `test_primary_code_decides`, `test_extended_cantopen_still_looks_at_the_path` |
| 6 nome reservado | com prova | B2: H20 |
| 7 gate, medidor e matriz | com prova | B1: K90 a K99, `CRITICAL`, MD-22; B2: K100 a K109 |
| 8 `rules_hash`, 9 QA2-01 a 04 | **adiados para o B3** | adendo 3, ponto 1; sem código aqui |
| 10 código 2, nunca 120, com H13 | **adiado para o B3** | adendo 4, ponto 2; medida em "Contrato à frente do código" |

### Reduzido, adiado ou mudado, e por quê
- **Divisão em PRs.** O conjunto tinha 774 linhas revisáveis, contra o teto de 400.
- **H17 e H15 foram do B1 para o B2**, na ordem do adendo 4. O B1 mediu 426 com os dois, 415 sem H17 e 364 sem H15. H14 e H8 ficaram.
- **Código do H15 que ficou no B1:** o B1 já trata como falha de E/S um erro ao consultar o caminho, para não sair traceback. A prova dessa linha está no B2.
- **Função de saída própria retirada.** `cli.exit`, do `argparse`, já tolera stderr ausente. A versão com ponto único de saída está na branch do item 10.
- **`Path.resolve()` mantido em `control.py`.** Num laço ele levanta `RuntimeError`, que agora vira recusa com código 2. A troca que eu tinha feito ali era desnecessária.
- **Dois testes além da lista:** `CANTOPEN` estendido e erro ao consultar a saída do `demo`.

## Casos por PR
Todos em `tests/test_incidents.py`. Comando: `uv run --locked python -m pytest -q tests/test_incidents.py`; exit 0 nos dois PRs (B1: 11 testes; B2: 25 testes). Em todo caso abaixo o comando `evo` sai com código 2.

| Caso | PR | Resultado observado |
| --- | --- | --- |
| H1, H14 | B1 | banco ou pasta ausente nos seis comandos, pasta no lugar do banco em `start` e `demo`: recusa, nada criado |
| H2 | B1 | arquivo que não é SQLite e página corrompida: recusa sem registro, nos oito comandos |
| H3 | B1 | pasta do banco ausente em `start` e `demo`: `SQLITE_CANTOPEN`, `recorded: false` |
| H5 | B1 | escrita que falha, escrita curta e pasta no lugar do arquivo: `recorded: false` |
| H6 | B1 | linha cortada: bytes anteriores idênticos, linha nova separada |
| H7 | B1 | quatro processos ao mesmo tempo: quatro linhas inteiras (Linux) |
| H8 | B1 | `run_id` com quebra, acento, aspas e `\udcff`: uma linha ASCII válida |
| H21 | B1 | K90: falha por asserção (abaixo) |
| H4 | B2 | `PRAGMA max_page_count`: `SQLITE_FULL`, `integrity_check` ok, posição igual ao último evento confirmado |
| H9 | B2 | pasta de saída ausente e escrita cortada em `export`, `report` e `demo`: registro; saída parcial recusada pelo verificador |
| H10 | B2 | prazo de lock: `SQLITE_BUSY`; `status` mostra que não foi confirmado; inclui a conferência final do `demo` |
| H11 | B2 | sete recusas comuns, sem registro, com a mensagem exata de antes |
| H12 | B2 | banco movido em `start` e `resume`: `SQLITE_READONLY_DBMOVED` |
| H15 | B2 | `EACCES` e `EIO` simulados: falha; só `winerror` 1921: recusa |
| H16 | B2 | laço no banco e na pasta, oito comandos: recusa, sem traceback |
| H17 | B2 | stderr ausente: stdout vazio, registro no arquivo |
| H19 | B2 | banco movido antes da conferência do `demo`: `ENOENT`, nenhum banco novo |
| H20 | B2 | nome reservado direto, por `..`, por atalho nos dois sentidos e em maiúsculas: recusa, nada criado; laço na pasta de saída: `ELOOP` |
| H13, H18 | B3 | não entregues aqui |

## Defeitos plantados
- **`CANTOPEN` estendido (o que tinha escapado):** replantado, é o K96. `test_extended_cantopen_still_looks_at_the_path` falha com `AssertionError: '{"event": "io_failure", ...}' is not None`.
- **Registro retirado (H21):** é o K90. Falham 38 verificações, entre elas `AssertionError: ('SQLITE_IOERR', True) != ('SQLITE_IOERR', False)`.
- **Um mutante escapou na montagem do B2** (`winerror` 1921, K102): nos comandos de controle o `Path.resolve()` recusa antes do classificador. O H15 passou a exercitar também `start`, e o K102 é detectado.

## Contrato à frente do código
O v6 não mudou. Até o B3 faltam:

| O que falta | Seção | Hoje |
| --- | --- | --- |
| `rules_hash` | §11.2 | o relatório não traz o campo |
| forma nova de `runtime_dependencies` | §11.2 | `check-report` só exige texto não vazio |
| código 2 com canal ruim (item 10) | §12.4 | com buffer sai **120** em `demo`, `replay` e `ledger-check` com stdout cheio, e em recusa ou falha com stderr cheio; com `PYTHONUNBUFFERED=1` sai 2. O registro em arquivo é gravado nos dois modos |

## Limites declarados
- **Janela entre a conferência e a abertura (§12.4).** Forcei o sumiço do banco nesse intervalo em `status`, `pause`, `resume`, `cancel`, `export` e `report`: cada um criou um banco vazio de 20.480 bytes e saiu com 2, `EVO: Unknown run ID`, sem registro.
- Em Windows não há garantia para o H7; o teste imprime quantas linhas obteve.
- Códigos fora das duas listas da §12.2 são tratados como falha de E/S. Exercitei `SQLITE_PROTOCOL`.
- A lista de códigos que são recusa está num ponto só: `_REFUSED`, em `src/evo/incidents.py`.

## Bateria
| Item | Resultado |
| --- | --- |
| B1 aceito por um, aceito por todos | H11 e H20 nos comandos; `tests/test_nesting.py` segue passando no gate |
| B2 limite e um além | não se aplica: nenhum limite numérico novo |
| B3 tipo parecido, chave repetida | não se aplica: nenhuma entrada JSON nova |
| B4 ambiente hostil do git | não se aplica ao código; os gates rodaram sem `GIT_*`; defeito da base fica para a 019-C |
| B5 mudou entre conferir e usar | H12, H19; a janela acima é limite declarado |
| B6 falha em cada etapa | H3 a H5, H9, H10, H12: sempre 2 |
| B7 falha ao fechar ou limpar | H5 e H9; o canal que só falha no encerramento é o item 10 |
| B8 campo ausente | não se aplica: o arquivo de incidentes não é lido por nenhum comando |
| B9 segredos | `scan_g01.py` com exit 0 antes de cada push |
| B10 texto que ficou falso | observação da MD-22 corrigida; busca por "sem gerar evento" em `docs`, `contracts` e `STATUS.md`: nenhuma sobra |
| B11 sem a correção, falha por asserção | K90 e K96, acima |

## Linhas revisáveis (guard, cada PR contra a própria base)
| Arquivo | B1 | B2 |
| --- | --- | --- |
| `src/evo/incidents.py` | 90 | 30 |
| `src/evo/__main__.py` | 12 | 14 |
| `src/evo/control_cli.py` | 5 | 0 |
| `tests/test_incidents.py` | 225 | 294 |
| `tests/test_control.py` (`errno`) | 2 | 0 |
| `scripts/verify_g01.py` | 29 | 22 |
| `scripts/measure_mutation.py` | 1 | 0 |
| **Total** | **364** | **360** |

## SHAs
| Ponto | SHA |
| --- | --- |
| B1 final | `7e7cb1091b57f7d70457cf5995728d057bdfb909` |
| Cópia congelada do conjunto (`claude/g01-falha-es-copia`) | `4bec9c7c2861b66a96831c6a7bf75671521fc273` |
| Cópia congelada com o item 10 (`claude/g01-falha-es-item10`) | `33dc1980241d7905f2f55bf510c1284bff2a6dde` |

O SHA final do B2 e os gates nele estão no corpo do PR, porque um arquivo não registra o SHA que o contém.

## Gates do B1, em clone limpo no SHA final
Clone só desta branch, com `env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE`.

| Comando | Exit | Resultado |
| --- | --- | --- |
| `uv sync --locked` | 0 | |
| `verify.py --profile release` | 0 | 261 testes, 31.992 subtestes, nenhum pulado; suíte em **140 s** com cobertura (limite de aviso: 190 s) |
| `verify_g01.py` | 0 | 148 testes, 1.457 subtestes, **99/99 mutantes**; 878 s no total |
| `check_schemas.py` (`jsonschema==4.26.0`) | 0 | 0 falhas |
| `scan_g01.py` | 0 | segredos e dependências PASS |
| `pytest ops` | 0 | 56 testes |
| `pr_size.py origin/main` | 0 | 364, `NORMAL` |

## Não executado
`measure_mutation.py`, `bench_g01.py`, Windows e CI hospedada: só no candidato final do B3. O medidor não aceita um só módulo sem alteração, então o módulo novo não foi medido à parte.

## Próximo passo
QA independente e juiz no SHA final do B2, uma rodada. Depois do READY, o gestor mescla B1 e B2 em sequência. O B3 não está liberado.
