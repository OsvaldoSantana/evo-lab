# EVO-PROMPT-019-A1 — handoff
26/12/2026 (UTC). Branch `claude/g01-relatorio-a1`, base `d889f2f`, PR em rascunho. Execução do autor: **nada aqui é aprovação**, nenhum requisito é declarado fechado e o relatório **ainda não é evidência** (sem verificador independente, que é da A2).

## Estado
Itens 1 a 5 entregues. Os gates saíram com exit 0 em clone limpo do GitHub, só desta branch, no SHA `a221dba`; o guard precisou ser repetido por um defeito do meu script (abaixo). Depois de `a221dba` há apenas este diretório de evidência. O resultado dos gates no SHA final está no corpo do PR, porque um arquivo não pode registrar o SHA que o contém.

## Commits
| SHA | Conteúdo |
| --- | --- |
| 284a81d | contrato revisão 8 e ADR-007, **ainda com o texto do checkpoint** (ver abaixo) |
| 66c78e0 | testes e stub (RED) |
| 108213e | `report.py` e `control report` (último commit em `src/`) |
| 43d046b | teste na lista do gate, mutantes K72 a K80, changelog |
| a221dba | recorte do contrato e da ADR; **SHA dos gates** |

Erro de execução: `git checkout 30e1eaa -- <arquivo>` pôs no índice a versão antiga do contrato e da ADR, e o primeiro commit levou essa versão; o recorte só entrou em `a221dba`. Em `a221dba` nenhum dos dois promete `check-report`. O histórico não foi reescrito.

`claude/g01-relatorio` continua em `07e00dd`. Nenhum commit dela foi trazido.

## Itens
| Item | Entregue |
| --- | --- |
| 1 `report.py` | `verified_with`, projeção `events`, `integrity`, `metrics`, `build_report` |
| 2 CLI | só `report`: estado terminal, sem sobrescrever, a partir de `export_bound`. `check-export` não mudou |
| 3 testes | `tests/test_report.py`, 8 testes: conteúdo, um negativo por contador (com `check_export` recusando o documento) e o comando |
| 4 gate | teste na lista; K72 timeout exato, K73 timeout separado de inválida, K74 e K75 fator 100, K76 N/A, K77 a K80 um por contador |
| 5 contrato e ADR-007 | só o que existe; §11.1 diz que o relatório não é evidência até a próxima parte; §8 mantém o AT-10 parcial; §10 sem mudança |

Fora da lista da missão: uma entrada no `CHANGELOG.md`, pela regra de cada pacote ter a sua (MD-29).

## RED e GREEN
RED em `66c78e0`: 8 falhas em 8 testes (`vermelho-antes-do-codigo.txt`). GREEN: os 8 passam, e a suíte inteira passa no gate.

## Gates em clone limpo de a221dba
Registro em `gates/commands.txt`; os caminhos da máquina foram trocados por marcadores.

| Comando | Exit | Resultado |
| --- | --- | --- |
| `uv sync --locked` | 0 | Python 3.12.3 |
| `verify.py --profile release` | 0 | 243 testes, 31.876 subtestes, cobertura de ramos de `domain.py` 100%, nenhum pulado |
| `verify_g01.py` | 0 | 130 testes, 1.341 subtestes, **80/80 mutantes** |
| `check_schemas.py` (`jsonschema==4.26.0`) | 0 | 0 falhas |
| `scan_g01.py` | 0 | segredos e dependências PASS |
| `pr_size.py origin/main` | 0 | 375, `NORMAL` |

O guard saiu primeiro com 2 (`INDETERMINADO`) porque o clone de branch única não tinha a referência `origin/main`. Criei a referência no mesmo clone e repeti: exit 0.

**Desvio:** a missão pede o `verify_g01.py` em primeiro plano. Só os mutantes levaram 769 s, e um comando em primeiro plano nesta sessão é interrompido aos 600 s. Rodou em segundo plano, com o SIGINT no tratamento padrão do Python, o mesmo do primeiro plano. Se o reteste exigir primeiro plano, é preciso um terminal sem esse limite.

## Linhas por classe (guard, em a221dba)
| Classe | Linhas |
| --- | --- |
| src | 117 |
| testes | 233 |
| scripts | 25 |
| **revisáveis** | **375** (teto 400) |
| à parte: contratos / documentos | 39 / 51 |

O guard foi medido antes dos mutantes (350) e antes de cada push.

## Limites
- Sem verificador do relatório: editar `events`, `metrics` ou `verified_with` num arquivo não é detectado.
- Os contadores de integridade são sempre zero num relatório gerado; o que os exercita são os testes com documento adulterado.
- Ação no limite de 1.000 níveis no `report`: sem teste nesta parte (A2).
- `TIMEOUT` é escrito pelo plano do operador no G01. `verified_with` não prova o ambiente que executou.
- Não executados: mutação completa, benchmark, Windows, CI hospedada. `report.py` ainda não está em `CRITICAL` de `measure_mutation.py` e não foi medido.

## Próximo passo
QA independente, julgamento e merge do gestor. A2 (`check-report`, negativos, AT-10, aninhamento, `measure_mutation.py`, matriz) não está liberada.
