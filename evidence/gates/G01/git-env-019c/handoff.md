# EVO-PROMPT-019-C — handoff
26/12/2026. Branch `claude/g01-git-env`, base `f4ae052c620667514f08d010c3d9872e5cff93fa`, PR em rascunho. Execução do autor: **nada aqui é aprovação**. Revisão por sessão distinta, com juiz.

A execução foi interrompida por limite de uso com o aceite em andamento. Os comandos terminaram e gravaram resultado; nenhum foi repetido.

## SHAs
| SHA | Conteúdo |
| --- | --- |
| `fca5fb7` | testes e `scan_g01.git` (**SHA do aceite abaixo**) |

Depois dele há só `CHANGELOG.md` e este diretório. O resultado no SHA final está no corpo do PR, porque um arquivo não registra o SHA que o contém.

## Itens
| Item | Resultado |
| --- | --- |
| 1 variáveis `GIT_*` nos três arquivos | PASS: `mock.patch.dict` por teste (`test_gate_scripts.py`) e por classe (`test_secret_rules.py`); fixture `autouse` com `monkeypatch` (`test_pr_size.py`). O caso `git_dir` segue definindo `GIT_DIR` |
| 2 teste novo | PASS: compara o descartável inteiro, `.git` incluído, antes do exit code; `tests/test_git_env.py` cobre os dois de `tests/`, e `test_pr_size.py` cobre a si mesmo com `-k` |
| 3 outros com o mesmo efeito | PASS: lista abaixo; nada corrigido |
| 4 `scan_g01.git` | PASS: só a função mudou (o `import os` ficou dentro dela); nenhuma regra mudou |

## Casos
| Caso | Resultado |
| --- | --- |
| H1 | PASS: cada arquivo sem a sua correção falha por asserção (`controle-negativo.log`) |
| H2 | PASS: exit 0, 54 testes, descartável sem mudança |
| H3 | PASS: suíte 253 e `ops/` 58, exit 0, descartável sem mudança |
| H4 | PASS: `tests/` 250 → 253, `ops/pr-size` 29 → 31, `ops/metrics` 27 → 27; nenhum pulado |
| H5 | PASS: mesmo resultado, 422 arquivos na árvore e 550 no histórico, 4608 e 3112 achados, 0 sem explicação |

## Aceite em `fca5fb7` (comandos completos em `aceite-fca5fb7.log`)
| Comando | Exit | Tempo |
| --- | --- | --- |
| `uv sync --locked` | 0 | 0,1 s |
| `verify.py --profile release` | 0 | 176,8 s |
| `verify_g01.py` | 0 | 1012,7 s |
| `check_schemas.py` (`jsonschema==4.26.0`) | 0 | 4,1 s |
| `scan_g01.py` | 0 | 26,2 s |
| `pytest ops/metrics` | 0 | 0,5 s |
| `pytest ops/pr-size` | 0 | 9,2 s |

**Suíte em Linux:** 104,8 s (base: 101,0 s), limite da missão 190 s. No perfil release, o passo de testes com cobertura levou 167,9 s, contra o timeout de 240 s de `verify.py`.

**Linhas pelo guard** (`pr_size.py f4ae052`): 131 revisáveis, `ALVO`: testes 125, scripts 6.

**Escopo:** `git diff --name-only f4ae052...HEAD` mostra só arquivos permitidos.

## Item 3: outros com o mesmo efeito (não corrigidos)
Levantamento por um `git` intermediário que registrou as chamadas da suíte e de `ops/` com `GIT_DIR` definido, mais leitura de `scripts/` e dos scripts em `evidence/`.

**Escrevem no repositório apontado** (só o índice: `git status` o regrava; observado uma vez com o mesmo comando, pelo hash do `.git/index`):
- `scripts/verify.py` (commit e `tracked_changes_before_evidence`);
- `scripts/verify_g01.py` (`clean_tree`; `protected` e `commit` também leem o outro);
- `scripts/measure_mutation.py` (`status`; `ls-files` e `rev-parse` leem o outro).

**Só leem o repositório errado:**
- `scripts/bench_g01.py` (`rev-parse HEAD`, `archive`);
- `scripts/verify_windows.py` (`rev-parse HEAD` do relatório) e, por meio dele, `tests/test_windows_report.py`;
- registros em `evidence/`: `compare_depths.py`, `bench_pair.py`, `compare_with_base.py`, `mutation_proof.sh.txt` (usam `git -C`, que não vence `GIT_DIR`) e `regra_frouxa.py` (`ls-files`).

`ops/pr-size/pr_size.py` já retirava as variáveis. Nenhuma chamada a Git em `src/`.

## Limites
- Windows não executado até o Windows final.
- A configuração global do usuário (`core.hooksPath`, `init.templateDir`) continua valendo nos repositórios de teste.
- Retirar todas as `GIT_*` também retira `GIT_CONFIG_*` e afins nos três arquivos e em `scan_g01.git`: um ambiente que dependa delas (por exemplo, `safe.directory`) perde o ajuste ali.
- Com `GIT_DIR` num repositório vazio, a varredura da base falhava (`ReadError`); o `PASS` indevido aparece quando o outro repositório tem arquivos.
- CI hospedada não executada.
