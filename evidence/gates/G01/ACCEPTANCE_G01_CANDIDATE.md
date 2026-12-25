# G01 — relatório do candidato | 25/12/2026
**Código testado:** `51a4a90f1a8dfc87741f0e130741e80a853bb2b1`. **Base:** `17a2fa4`. Commits posteriores são só de documentação e evidência. **Situação: candidato; G01 NÃO homologado.** A decisão é do proprietário e do integrador.

Ambiente: Linux x86_64, 4 CPUs, Python 3.12.3, SQLite 3.45.1, uv 0.11.32, `uv.lock` inalterado (sha256 `8a1951ca…9cd2`). `uv sync --locked --offline` falhou no início por cache vazio; o proprietário autorizou baixar os pacotes já travados. Os clones limpos instalaram offline.

## Gates em clones limpos do SHA
| Gate | Resultado | Números |
| --- | --- | --- |
| `scripts/verify.py --profile release` (inalterado) | exit 0 | 67 testes, 30.424 subtestes, 0 falhas; 1.000 × 30 transições; 89/90 ramos do kernel (98,889%); 12/12 mutações |
| `scripts/verify_g01.py` (novo) | exit 0 | 33 testes, 312 subtestes; 3 manifestos com 23 pausas iguais à corrida contínua; 14 casos de estresse com 14 SIGKILLs aleatórios; 18/18 mutações do controlador |

Baseline em `17a2fa4`: 34 testes, 30.112 subtestes, 89/90, 12/12 (`evidence/retest-baseline-17a2fa4/`). `control.py`: 48/52 ramos na cobertura em processo; a CLI é exercida em subprocessos, que a medição não contabiliza.

## Critérios complementares
PASS = execução do autor no SHA acima. A última coluna diz o que o revisor também comprovou em `7937d35`. Testes em `tests/test_control.py` salvo indicação.

| ID | Status | Prova | Revisor |
| --- | --- | --- | --- |
| G01-C01 | PASS | `PauseWhileRunning`: processos reais em 0, 1, 4, 6 e 18 eventos; sem confirmação com transação aberta; runner livre | por análise |
| G01-C02 | PASS | `ResumeMatchesContinuousRun`: as 19 posições da seed 42, outras seeds, várias pausas; `replay-checks.json` | executado em memória |
| G01-C03 | PASS | `Transitions`; `tests/test_control_stateful.py` | executado em memória |
| G01-C04 | PASS | `ProcessFailure`: SIGKILL antes, entre as 3 escritas e depois; hot journal; `start`, `pause`, `resume`, `cancel`; `stress.json` | atomicidade em memória; SIGKILL não |
| G01-C05 | PASS no escopo scripted | `Transitions`: três terminais após reabrir; proposta `TIMEOUT` consome uma oportunidade sem efeito | em memória |
| G01-C06 | PASS | `Validation`: corrupção isolada, registros resselados, tipos, v1 intocado, prefixo não exportável | executado em memória |
| G01-C07 | PASS | `protected` em `g01.json` (diff vazio); suíte v1; `Boundaries` | executado |
| G01-C08 | PASS | tabela de gates | não executado |

## Matriz original
| ID | Status | Observação |
| --- | --- | --- |
| AT-01, AT-02, AT-03 | PASS P0 | suíte v1 inalterada |
| AT-04 | PASS P0 | hash da seed 42 reproduzido com e sem pausas |
| AT-05 | PASS candidato (parte G01) | pausa, retomada, cancelamento, limite e conclusão. **Timeout real de decisor: NÃO EXECUTADO, fica em G02** |
| AT-06 | PASS P0 | agora com morte real de processo |
| AT-10 | PARCIAL | export e verificação em nova sessão comprovados; importação para outro banco não existe e segue para G06 |
| AT-07…09, AT-11…15 | NÃO EXECUTADO | fases posteriores |

## Não conformidades e limites
- Críticas ou altas abertas: nenhuma conhecida. H1 (3 altas) fechado antes do código; FR-01…03 (baixas) corrigidas.
- **Pendente:** execução independente dos ensaios multiprocesso e dos gates; reteste independente das correções (ver `final-review.md`).
- PIT-001 §06 ainda sem prova: mutation score ≥ 85% abrangente, scan de dependências e segredos, benchmark de desempenho.
- Não testado: Windows, WAL, filesystem de rede, disco cheio, queda de energia, morte no meio do `COMMIT`.
- Custo por oportunidade cresce com o histórico (medição do revisor: 1,5 ms no evento 1, 165 ms no 700). A pausa espera a oportunidade em andamento.
- Hashes não autenticam; não há trilha de comandos do operador além de `epoch`.
