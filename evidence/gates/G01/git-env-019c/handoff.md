# EVO-PROMPT-019-C — handoff
02/01/2027. Branch `claude/g01-git-env`, PR em rascunho. Execução do autor: **nada aqui é aprovação**. QA e juiz depois.

**O estado atual é o da seção "Adendos 1 e 2".** O que vem depois dela é o registro da primeira entrega (`7571e28`), que recebeu HOLD do juiz.

## Adendos 1 e 2
Autorização: o gestor liberou o adendo 1 (ampliar o escopo a `measure_mutation.py`, `verify_g01.py`, `verify_windows.py` e `bench_g01.py`) e o adendo 2 (QC-07, só no medidor). O titular confirmou os dois antes da execução. `verify.py`, `PROTECTED`, `CRITICAL` (com `incidents.py`), `THRESHOLD`, mutmut 3.10.0, a pontuação, `src/` e `contracts/` não mudaram.

| SHA | Conteúdo |
| --- | --- |
| `1fe2e9c` | merge normal da main `09359a7`; conflito só em `CHANGELOG.md`, mantidos os dois lados |
| `b7501cd` | adendo 1 |
| `752be6f` | adendo 2 (último commit de código) |

Depois de `752be6f` há só `CHANGELOG.md` e este diretório. **O aceite do SHA final está no corpo do PR**, porque um arquivo não registra o SHA que o contém.

| Trabalho | O que mudou |
| --- | --- |
| Medidor (QC-01/A1 e A2) | copia `contracts/`, que também entra em `MEASURED` |
| PASS indevido (QC-02/A3) | Git sem `GIT_*` em `verify_g01.call`, `verify_windows.output_of`, `measure_mutation.git` e nas duas chamadas de `bench_g01.py` |
| QC-06 | `tests/test_git_env.py` carrega os scripts com `importlib`; sem `noqa` novo |
| R1 | o teste da varredura roda também com as cinco variáveis juntas |
| Árvore que o Git esconde | `clean_tree` reprova `assume-unchanged` e `skip-worktree` |
| QC-07 | o medidor recusa essas marcas antes de copiar |

Controles negativos: `controle-negativo-752be6f.log` (H1, item 4, QC-02/A3 por script, item 6, QC-07), todos por asserção.

**Exclusões só da medição de mutação**, porque a cópia não tem `evidence/` nem é repositório Git e nenhum desses julga `src/`:
- `tests/test_control.py::Boundaries::test_imports_stay_local` (já existia);
- `tests/test_secret_rules.py::Rules::test_the_repro_output_hash_is_recomputed`;
- `tests/test_git_env.py` (arquivo inteiro).

Nenhum teste saiu do release.

**Tempo do passo de testes do `release` (cobertura, 1000 sequências), todas as execuções antes do SHA final:** base `f4ae052` 160,8 s; `fca5fb7` 167,9 s; `7571e28` 197,3 s e 157,5 s; `b7501cd` **210,7 s** (acima do teto de 210 s; a repetição foi adiada para rodar sozinha e o adendo 2 mudou o código antes). Suíte sem cobertura: 101,0; 104,8; 111,6; 119,7 s.

**Linhas pelo guard** (`pr_size.py 09359a7`): 288 (`testes` 224, `scripts` 64), faixa `NORMAL`.

**Limites novos**
- `verify.py` continua lendo o commit e o estado do repositório apontado por `GIT_DIR`, e o `git status` dele regrava o índice de lá. Está em `PROTECTED`; rodar com `env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE`.
- Os registros em `evidence/` que chamam Git não mudaram.
- A leitura do commit em `bench_g01.main` não tem teste próprio; o teste cobre `extract`.
- `clean_tree` também reprova clone com checkout esparso (`S`).
- A medição de mutação do aceite prova que coleta e executa; não é pontuação.
- Windows não executado.

---

## Primeira entrega (`7571e28`), registro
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
