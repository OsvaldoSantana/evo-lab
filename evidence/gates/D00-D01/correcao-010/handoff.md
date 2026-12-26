# Handoff — correção 010, ressalvas de D00 e D01, 25/12/2026
Autor: um único executor de IA. **Nada aqui está aprovado**: os status são declarações do autor, a revisar por outra sessão.

## SHAs
| O quê | SHA |
| --- | --- |
| Partida (PR #28) | `0be1300517e79c069ccc3bfb4c69e16886740f25` |
| Base do PR no início (PR #2) | `b6c6b1f4e94a6488c3576bb38112eb989062c6c5` |
| main no início | `17a2fa43292562ecb925967e9691609735f27844` |
| main depois do PR #2 integrado (23:50 UTC) | `9af46a21380e47ff0d68bc3238ebbfb29c3dff3d` |
| Merge normal da main na branch | `93bf59e` |
| Regra do scanner e testes | `6d8b4d1` |
| Conteúdo verificado | `f80a88b041ecc8f3d123db34285e1a0be7d66840` |
| SHA final | o HEAD do PR #28 (acrescenta este handoff, a evidência e o SHA no CHANGELOG); o resultado dos gates nele está no corpo do PR |

O PR #2 foi integrado no fim da execução e o PR #28 passou a apontar para a main. A árvore de `9af46a2` é idêntica à de `b6c6b1f` (`src/` e `contracts/` sem mudança), então a main foi integrada à branch por merge comum, que não altera arquivo, e as conferências foram refeitas no SHA final. As primeiras conferências finais, em `33e10f0` (antes do merge), saíram todas com exit 0.

## Itens
| Item | Entrega | Status | Ressalva |
| --- | --- | --- | --- |
| 1 | Regra dos exemplos e do `repro.txt` em `scripts/scan_g01.py` | PASS | três escolhas a revisar, abaixo; clone com todas as branches segue em exit 1 |
| 2 | Negativos em `tests/test_secret_rules.py` | PASS | seis regras frouxas reprovadas (`regra_frouxa.py` e `.txt`) |
| 3 | `docs/development/ambientes.md`, seções 4 e 5 | PASS | permissões de Actions, runners e nome do plano: N/D |
| 4 | `docs/development/repositorio-publico.md` e linha em `AGENTS.md` | PASS | conteúdo anterior à política não a cumpre; histórico não reescrito |
| 5 | `docs/traceability.csv` | PASS | 74 linhas: 32 PASS, 27 PARCIAL, 15 NAO_EXECUTADO |
| 6 | `docs/odd.md`, versão 0 | PASS | sem revisão independente |
| 7 | `CHANGELOG.md` | PASS | cinco entradas anteriores retroativas |
| 8 | STATUS, README, PLANS e descrição do PR #28 | PASS | a descrição é escrita depois deste commit |
| Adendo 1 | Windows nativo executado em `b6c6b1f` | PASS | execução e log lidos; nada copiado para o repositório |
| Adendo 2 | G01 em HOLD | PASS | nada marcado como homologado |
| Adendo 3 | README e concorrência em Linux | PASS | já não havia negação; só a frase sobre Windows mudou |

## Escolhas do item 1 que o revisor precisa julgar
1. **Evento isolado** (`examples/*/event/`) não traz cenário. A ação dele é aplicada ao estado inicial dos cenários do repositório (`fixtures/p0.json` e `examples/valid/scenario/`) que bate com o `previous_hash`; no exemplo sem `previous_hash`, a todos.
2. **`run/event-removed.json`:** o `final_hash` não sai dos eventos que restaram. Sai do `final_state` do próprio documento, validado e passado pelo `state_hash` do motor.
3. **`repro.txt`:** os parâmetros da execução (planos, seed 42, uma rodada) estão escritos no scanner, copiados de `findings/repro.sh`; o valor é recalculado a cada varredura.

Além disso: o `detect-secrets` não acusa os 64 zeros, então esse ramo só é exercido por teste; e ele relata cada valor uma vez por arquivo, na primeira linha, comportamento anterior a esta correção.

## Status que mudaram na matriz
| Linha | De → para | Evidência nova |
| --- | --- | --- |
| MD-28 (ODD) | NAO_EXECUTADO → PARCIAL | `docs/odd.md` |
| ENV-WIN | NAO_EXECUTADO → PARCIAL | execução 51863875306 |
| LIM-12 | segue PARCIAL | exit 0 só na branch; ver abaixo |

## Comandos e exit codes
Conteúdo `f80a88b`, clone limpo só desta branch (`commands.txt`, `release/`, `control/`, `scan/`):

| Comando | Exit |
| --- | --- |
| `uv sync --locked` | 0 |
| `verify.py --profile release` (171 testes, 31.016 subtestes, 100% de ramos do kernel, mutações selecionadas) | 0 |
| `verify_g01.py` (59 testes, 484 subtestes, 30/30 mutações) | 0 |
| `check_schemas.py` com `jsonschema==4.26.0` | 0 |
| `scan_g01.py` | 0 |
| `git diff --stat 0be1300`, só arquivos do escopo | 0 |

## Varredura em clone com todas as branches: exit 1
Árvore desta branch: 0 sem explicação. Histórico de todas as refs: 355 sem explicação, todos em arquivos que só existem em outras branches: `evidence/gates/D10/` (113), `ui/` (239), `.github/workflows/windows-g01.yml` (2) e `tests/test_viewer_fixture.py` (1). O autor olhou o formato das linhas com os valores mascarados: integridade de `package-lock.json`, hashes de estado, a saída do próprio `detect-secrets` e JavaScript minificado; não identificou credencial. Isso é inspeção, não regra. **Quando essas branches forem integradas, `scan_g01.py` falha até haver regra para elas**, em missão que as tenha no escopo.

## Limites do que foi verificado
- Os testes novos de `tests/test_secret_rules.py` **não rodaram em Windows**: a execução citada é de `b6c6b1f`. O `src/` é idêntico.
- A execução em Windows não prova Windows 11, PC físico, Ctrl-C de console nem o perfil release.
- Tudo o que o autor rodou foi em um contêiner Linux. Nenhuma CI foi disparada por esta correção.
- A varredura não lê o texto de PRs e issues, nem procura nomes, e-mails ou caminhos.
- `tests.xml` e logs completos não foram gravados: o XML leva o nome da máquina.
- Continuam abertos: NC-G01-01, JZ-01 e checkpoint por rodada (issue #10).

## Decisões que cabem ao gestor
1. Regra da varredura para os arquivos das outras branches, antes de integrá-las.
2. O que fazer com o conteúdo anterior à política do repositório público.
3. Proteção da `main`: o recurso está disponível e não está configurado.
