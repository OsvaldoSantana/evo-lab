# EVO-PROMPT-019-A2 — handoff
26/12/2026 (UTC). Branch `claude/g01-relatorio-a2`, base `73f9475`, PR em rascunho. Execução do autor: **nada aqui é aprovação** e nenhum status da matriz mudou.

A missão chegou por outro chat: um aviso aprovado pelo usuário, com o SHA-256 do arquivo, e depois o texto. O texto recebido tem o mesmo hash (`c820bdb1…`, 5081 bytes).

## Estado
Itens 1 a 7 entregues. Gates com exit 0 em clone limpo do GitHub, só desta branch, no SHA `3ec83fc`. Depois dele há apenas este diretório de evidência. O resultado no SHA final está no corpo do PR, porque um arquivo não registra o SHA que o contém.

## Commits
| SHA | Conteúdo |
| --- | --- |
| 99a5d60 | contrato revisão 9 e ADR-007 |
| cc0d8b9 | testes e stub (RED) |
| c787de1 | `check_report` e `control check-report` (último commit em `src/`) |
| 3ec83fc | mutantes K81 a K89, `report.py` no medidor, matriz, changelog; **SHA dos gates** |

`claude/g01-relatorio` (`07e00dd`) e `claude/g01-relatorio-a1` (`60dedb5`) não foram tocadas. `30e1eaa` serviu só de fonte de trechos.

## Itens
| Item | Entregue |
| --- | --- |
| 1 comando | `check_report` e `check-report [--expect-manifest]`, sem banco; `check-export` com a mesma saída |
| 2 testes | tabela `REFUSED`; relatório adulterado em cada contador; hash externo certo e errado; AT-10 em processo novo, outra pasta, sem banco, métricas iguais; 0 eventos; ação no limite de aninhamento |
| 3 JZ-07 | tabela abaixo; o código dos contadores e de `verified_with` não mudou |
| 4 preservar A1 | K72 a K80, teste na lista do gate, `check_export` recusando o documento e a comparação do arquivo gravado continuam |
| 5 mutação | K81 a K89; `report.py` em `CRITICAL`; medição completa não executada |
| 6 contrato e ADR | revisão 9: o que o comando prova e não prova, aninhamento, ressalva da §11.1 retirada, AT-10 no §8, frase das revisões 6 e 7 (JZ-08) |
| 7 matriz | teste e evidência em MD-10, 13, 14 e 17; teste e observação no AT-10; todos seguem `PARCIAL` |

## JZ-07
Registro em `jz07-defeitos-plantados.txt`.

| Defeito plantado | Teste que falha |
| --- | --- |
| `final_hash` fora da conta de elos | `Integrity::test_what_each_counter_compares` |
| estado inicial fora da conta de elos | `Integrity::test_what_each_counter_compares` |
| duplicata por `seq` | `Integrity::test_what_each_counter_compares` |
| `<=` na ordem | `Integrity::test_what_each_counter_compares` |
| versão do SQLite fixa | `Content::test_verified_with_follows_the_running_environment` |
| versão do Python fixa | `Content::test_verified_with_follows_the_running_environment` |

## RED e GREEN
RED em `cc0d8b9`: 54 falhas e 10 aprovações, contando subtestes (`vermelho-antes-do-codigo.txt`). GREEN em `c787de1`: `test_report.py` e `test_export.py` com 34 testes e 166 subtestes; a suíte inteira passa no gate.

## Gates em clone limpo de 3ec83fc
Registro em `gates/commands.txt`; caminhos da máquina trocados por marcadores.

| Comando | Exit | Resultado |
| --- | --- | --- |
| `uv sync --locked` | 0 | |
| `verify.py --profile release` | 0 | 250 testes, 31.931 subtestes, nenhum pulado |
| `verify_g01.py` | 0 | 137 testes, 1.396 subtestes, **89/89 mutantes** |
| `check_schemas.py` (`jsonschema==4.26.0`) | 0 | 0 falhas |
| `scan_g01.py` | 0 | segredos e dependências PASS |
| `pytest ops` | 0 | 56 testes |
| `pr_size.py origin/main` | 0 | 271, `NORMAL` |

## Desvios
- `verify_g01.py` rodou em segundo plano: os mutantes levaram 817 s e o primeiro plano desta sessão para aos 600 s. SIGINT no tratamento padrão.
- Além do checkpoint: `check-report` exige dígitos **ASCII** em `python` e `sqlite` (`isdecimal` aceita outros alfabetos), com um caso em `REFUSED`.
- Na matriz, além de teste e evidência, atualizei as observações de MD-10, 13, 14 e 17, que diziam faltar o que agora existe; o texto anterior ficou depois de "antes:".
- Entrada no `CHANGELOG.md` (MD-29), fora da lista da missão.

## Linhas por classe (guard, em 3ec83fc)
| Classe | Linhas |
| --- | --- |
| src | 62 |
| testes | 178 |
| scripts | 31 |
| **revisáveis** | **271** (teto 400; projeção ~255) |
| à parte: contratos / documentos | 18 / 22 |

Guard medido antes dos mutantes (240) e antes do push (271).

## Limites
- `verified_with` é só forma. Sem hash guardado fora, um documento refeito por inteiro passa. O hash não cobre `verified_with`.
- Nomes em `runtime_dependencies` só precisam ser texto não vazio.
- Integridade é sempre zero num relatório aceito; os contadores são exercitados com documento adulterado.
- `TIMEOUT` é escrito pelo plano do operador no G01. AT-10 segue parcial: importação para banco é G06.
- Não executados: mutação completa (inclusive se o medidor completa com `report.py`), benchmark, Windows, CI hospedada.

## Próximo passo
QA independente no SHA final, julgamento e merge do gestor. 019-B, 012, Windows e G02 não estão liberados.
