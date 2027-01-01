# EVO-PROMPT-019-B, B1 e B2 — handoff
01/01/2027 (UTC). Dois PRs empilhados, em rascunho, com uma só rodada de QA e juiz no SHA final do B2. Execução do autor: **nada aqui é aprovação** e nenhum status da matriz mudou.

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
| 5 classificação por código primário, com `CORRUPT` como falha (v7) | com prova | B1: H2, H22, `test_primary_code_decides`, `test_extended_cantopen_still_looks_at_the_path` |
| 6 nome reservado | com prova | B2: H20 |
| 7 gate, medidor e matriz | com prova | B1: K90 a K99 e K110, `CRITICAL`, MD-22; B2: K100 a K109 |
| 8 `rules_hash`, 9 QA2-01 a 04 | **adiados para o B3** | adendo 3, ponto 1; sem código aqui |
| 10 código 2, nunca 120, com H13 | **adiado para o B3** | adendo 4, ponto 2; medida em "Contrato à frente do código" |

### Reduzido, adiado ou mudado, e por quê
- **Contrato v7 em commit próprio, e não no primeiro.** O B1 foi publicado em rascunho com o v6 (`7e7cb10`) antes de esta sessão ler o adendo 5, que mandava esperar. Como o adendo previa, nada foi reescrito: a diferença v6 → v7 entrou em commit novo. Ela tem o SHA-256 publicado, `81dde7c6…`, e o blob de `CONTROL_G01.md` é `672e94b`. O B2 não tinha sido publicado.
- **Divisão em PRs.** O conjunto tinha 774 linhas revisáveis, contra o teto de 400.
- **H17 e H15 foram do B1 para o B2**, na ordem do adendo 4. O B1 mediu 426 com os dois, 415 sem H17 e 364 sem H15. H14 e H8 ficaram. Com H2 revisto e H22, o B1 fechou em 399.
- **Código do H15 que ficou no B1:** o B1 já trata como falha de E/S um erro ao consultar o caminho, para não sair traceback. A prova dessa linha está no B2.
- **Função de saída própria retirada.** `cli.exit`, do `argparse`, já tolera stderr ausente. A versão com ponto único de saída está na branch do item 10.
- **`Path.resolve()` mantido em `control.py`.** Num laço ele levanta `RuntimeError`, que agora vira recusa com código 2. A troca que eu tinha feito ali era desnecessária.
- **Dois testes além da lista:** `CANTOPEN` estendido e erro ao consultar a saída do `demo`.

## Casos por PR
Todos em `tests/test_incidents.py`. Comando: `uv run --locked python -m pytest -q tests/test_incidents.py`; exit 0 nos dois PRs (B1: 14 testes; B2: 28 testes). Em todo caso abaixo o comando `evo` sai com código 2.

| Caso | PR | Resultado observado |
| --- | --- | --- |
| H1, H14 | B1 | banco ou pasta ausente nos seis comandos, pasta no lugar do banco em `start` e `demo`: recusa, nada criado |
| H2 | B1 | arquivo que não é SQLite: recusa sem registro. Página corrompida: registro com `SQLITE_CORRUPT`, nos oito comandos; a página é a raiz da tabela `runs`, lida do próprio `sqlite_master`, e a página 1 fica inteira |
| H2, erro sem código | B1 | texto guardado que não é UTF-8: o teste prova que a exceção não tem `sqlite_errorcode`; código 2, sem registro e sem traceback |
| H22 | B1 | `CORRUPT` simulado depois da abertura, oito comandos: código 2, com registro |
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
- **Registro retirado (H21):** é o K90. Falham 55 verificações, entre elas `AssertionError: ('SQLITE_IOERR', True) != ('SQLITE_IOERR', False)`.
- **`CORRUPT` de volta às recusas (H22):** é o K110. Falham 17 verificações, com `AssertionError: (2, 1) != (2, 2)`: a linha do registro não sai.
- **Um mutante escapou na montagem do B2** (`winerror` 1921, K102): nos comandos de controle o `Path.resolve()` recusa antes do classificador. O H15 passou a exercitar também `start`, e o K102 é detectado.

## JZ-11 (adendo 8)
Dois testes do H10 alteravam `__init__.__kwdefaults__`, que sob o mutmut é `None`: o teste quebrava e a coleta do medidor abortava. Agora eles substituem o próprio `__init__`. Só `tests/test_incidents.py` mudou (SHA-256 `a833500b…`); `src/`, `contracts/` e `scripts/` são idênticos a `7a73373`, e o B1 não mudou.

**O medidor não foi rodado.** Na `main` ele ainda aborta por outra causa, que a 019-C corrige; a prova com o medidor real fica na 019-C. Aqui a correção só foi verificada com a suíte normal.

## Contrato à frente do código
Vale o v7. Até o B3 faltam:

| O que falta | Seção | Hoje |
| --- | --- | --- |
| `rules_hash` | §11.2 | o relatório não traz o campo |
| forma nova de `runtime_dependencies` | §11.2 | `check-report` só exige texto não vazio |
| código 2 com canal ruim (item 10) | §12.4 | com buffer sai **120** em `demo`, `replay` e `ledger-check` com stdout cheio, e em recusa ou falha com stderr cheio; com `PYTHONUNBUFFERED=1` sai 2. O registro em arquivo é gravado nos dois modos |

## Limites declarados
- **Janela entre a conferência e a abertura (§12.4).** Forcei o sumiço do banco nesse intervalo em `status`, `pause`, `resume`, `cancel`, `export` e `report`: cada um criou um banco vazio de 20.480 bytes e saiu com 2, `EVO: Unknown run ID`, sem registro.
- Em Windows não há garantia para o H7; o teste imprime quantas linhas obteve.
- **Leitura curta sem erro do sistema** pode chegar como `NOTADB` e ficar sem registro (adendo 6, ponto 5).
- O registro com `SQLITE_CORRUPT` não distingue conteúdo inválido de leitura impossível (§12.4).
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
| `src/evo/incidents.py` | 89 | 30 |
| `src/evo/__main__.py` | 12 | 14 |
| `src/evo/control_cli.py` | 5 | 0 |
| `tests/test_incidents.py` | 256 | 298 |
| `tests/test_control.py` (`errno`) | 2 | 0 |
| `scripts/verify_g01.py` | 34 | 22 |
| `scripts/measure_mutation.py` | 1 | 0 |
| **Total** | **399** | **364** |

## SHAs
| Ponto | SHA |
| --- | --- |
| B1 final | `42762dab99f1815728ec46bb6769a2da71282e62` |
| Cópia congelada do conjunto (`claude/g01-falha-es-copia`) | `4bec9c7c2861b66a96831c6a7bf75671521fc273` |
| Cópia congelada com o item 10 (`claude/g01-falha-es-item10`) | `33dc1980241d7905f2f55bf510c1284bff2a6dde` |

O SHA final do B2 e os gates nele estão no corpo do PR, porque um arquivo não registra o SHA que o contém.

## Gates do B1, em clone limpo no SHA final
Clone só desta branch, com `env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE`.

| Comando | Exit | Resultado |
| --- | --- | --- |
| `uv sync --locked` | 0 | |
| `verify.py --profile release` | 0 | 264 testes, 32.006 subtestes, nenhum pulado; suíte em **158 s** com cobertura (limite de aviso: 190 s). No SHA anterior do B1 foram 140 s |
| `verify_g01.py` | 0 | 151 testes, 1.471 subtestes, **100/100 mutantes**; 1.030 s no total |
| `check_schemas.py` (`jsonschema==4.26.0`) | 0 | 0 falhas |
| `scan_g01.py` | 0 | segredos e dependências PASS |
| `pytest ops` | 0 | 56 testes |
| `pr_size.py origin/main` | 0 | 399, `NORMAL` |

## Não executado
`measure_mutation.py`, `bench_g01.py`, Windows e CI hospedada: só no candidato final do B3. O medidor não aceita um só módulo sem alteração, então o módulo novo não foi medido à parte.

## Próximo passo
QA independente e juiz no SHA final do B2, uma rodada. Depois do READY, o gestor mescla B1 e B2 em sequência. O B3 não está liberado. Condições do merge registradas pelo gestor: B1 e B2 entram num push só, depois da regressão na árvore final, e a `main` não muda entre a QA e o merge. A 019-C está no PR #38, aberta, e não foi incorporada.
