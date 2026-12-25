# G01 — evidência do SHA `a4957c7f99c1cc1eecae615c7f60448578ee4b4b`
EVO-PROMPT-004: correções do reteste (W-01, W-02, SEC-01). Partida `8315ef6`, base `17a2fa4`. Execução do **autor**, em Linux, em clone limpo desse SHA, em 25/12/2026. **G01 não homologado.** Windows nativo não foi executado. Depois deste SHA só entram documentos e evidências.

## Comandos e códigos de saída
Em `commands.txt`, todos exit 0: `git diff --exit-code 8315ef6 -- src`, `uv sync --locked`, `verify.py --profile release`, `verify_g01.py`, `scan_g01.py`, `measure_mutation.py` com `--classification` de `024a4b1`.

| Verificação | Resultado | Evidência |
| --- | --- | --- |
| `src/` igual a `8315ef6` | sem diferença | `commands.txt` |
| Gate release | 164 testes, 30.815 subtestes, 0 falhas, 0 pulados; 12/12 mutações | `release/` |
| Gate G01 | 59 testes, 484 subtestes; 30/30 mutações; 3 manifestos com 23 pausas; 14 casos de estresse com 22 processos mortos | `control/` |
| Dependências | 15 pacotes, 0 vulnerabilidades, 0 status adversos | `scan/uv-audit.json` |
| Segredos | árvore 133 arquivos / 1.115 ocorrências; histórico 172 / 1.087; 0 sem regra | `scan/scans.json` |
| Mutação, crítico | 2.435 mutantes, 2.376 detectados, 59 sobreviventes, 55 equivalentes; 97,58% bruto, 99,83% ajustado | `mutation/mutation-score.json` |
| Mutação, à parte | `control_cli.py` 20,83%, `__main__.py` 12,36% | idem |

Os sobreviventes são **os mesmos** de `024a4b1`, um a um (mesmo ID, diff e estado). Não há sobrevivente novo; as análises e a classificação de `024a4b1` continuam valendo. Por módulo: `domain` 99,88/100, `scheduler` 97,58/100, `ledger` 91,84/99,68, `control` 96,86/99,46, `manifest` 99,20/100 (bruto/ajustado).

**Benchmark: não repetido**, porque `src/` não mudou. Vale o de `024a4b1` (`../024a4b1/bench/benchmark.json`): variação mediana de -0,2% a +4,2%, sem alerta.

## W-01
Os dois `Ledger` de `test_control.py` agora são fechados, sem mudar asserções. `tests/open_files.py` recusa apagar pasta temporária com arquivo aberto pelo processo (`/proc/self/fd`), nas pastas de `test_control`, `test_export`, `test_control_locks` e `test_control_stateful`. No Linux o coletor de lixo fica pausado durante o teste, nunca forçado antes da verificação. Fora do Linux a guarda só cria e remove a pasta. Sem a correção, a guarda reprova exatamente os dois testes (`findings/w01-without-fix.txt`, medido em `a58d4e1`). Prova da guarda: `tests/test_open_files_guard.py`.

## W-02
Falha de ensaio, `close()` ou limpeza vira registro; limpeza tenta por 10 s; o erro original é mantido; `windows.json` é gravado logo no início (`passed: false`), após cada verificação e no fim, inclusive em interrupção. Testes em `tests/test_windows_report.py`. Contra o script de `8315ef6`, 6 dos 9 falham (`findings/w02-without-fix.txt`; como o script antigo não tem a constante de prazo da limpeza, essa substituição foi neutralizada na comparação).

## SEC-01
Valores aleatórios plantados num clone descartável, com o `detect-secrets` real (`findings/planted-values.txt`, `scan_g01.py` idêntico ao deste SHA): o script antigo explicou os 6; o novo deixa todos sem explicação.

Regras agora:
- Os sete campos de 64 hex do reteste se confirmam. Cada um exige nome completo, arquivo de evidência esperado **e valor recalculado**: mutantes (substituições sobre as versões de `domain.py`), hashes de estado (kernel), `lock_sha256` e `classification_sha256` (blobs do histórico).
- `diff_key` recalculado do `diff`; `commit`/`base`/`candidate` exigem commit existente; `SEED_42_HASH` e `V1_AT_BASE` por valor exato e arquivo.
- Duas exceções por valor exato: o commit `d27d70a…`, nunca publicado, e um digest antigo de `tests/test_reference.py` em `evidence/gates/mutation_results.json` sem blob correspondente.
- Outras regras revistas: removida "SHA-256 de qualquer arquivo do histórico"; "objeto git de 40 hex" virou só `BASE` nos dois scripts de gate; `source_files_sha256` exige que o valor seja de uma versão do arquivo citado; estatísticas do Hypothesis só em XML sob `evidence/`; `uv.lock` só no próprio arquivo. Magic do SQLite e versão fixada: inalterados.
- No histórico, um blob precisa satisfazer a regra em todos os caminhos que já teve (árvores de todos os commits).

## Limites
- Campo de evidência novo fica **sem explicação** até ganhar regra. Se a evidência do Windows for versionada, o `manifest_hash` de `windows.json`, se presente, e `final_hash` nesse arquivo serão acusados.
- A conferência de hashes usa o kernel e as fixtures atuais; se mudarem, evidência antiga passa a ser acusada (falha fechada).
- O `detect-secrets` reporta a primeira linha de cada valor repetido num arquivo.
- A guarda só vê arquivos do próprio processo, e só em Linux. Não é prova sobre Windows.
- Nada aqui teve revisão independente.

## Histórico desta rodada
Em `a58d4e1` os gates e a varredura passaram, mas a mutação parou antes de rodar mutantes: um teste novo lia `domain.py`, instrumentado pelo mutmut. O teste ganhou um kernel sintético (`a4957c7`) e tudo foi executado de novo.
