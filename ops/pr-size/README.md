# Guard local de tamanho de PR (REC-001, issue #25)

Mede o tamanho revisável antes de abrir o PR. Só biblioteca padrão e git; não é gate, hook nem CI, e não faz parte do produto.

```sh
python ops/pr-size/pr_size.py BASE [HEAD] [--exception CAMINHO]
pytest -q ops/pr-size
```

## Regra
- Soma adições e exclusões de `git diff-tree --numstat` entre o merge-base único e HEAD (padrão `HEAD`). Só commits contam.
- **À parte** (lista fechada): `contracts/*.md|json` (`contratos`); `.md` e `docs/*.csv` (`documentos`); `uv.lock`, `eventos.jsonl` e `.json .jsonl .log .txt .csv` em `evidence/` (`gerados`).
- **Conta** todo o resto, inclusive o que não for reconhecido. Qualquer sufixo `.py .sh .ps1 .js .ts` conta, mesmo `.py.txt` em `evidence/`.
- Classes, nesta ordem: `evidencia` (`evidence/`), `testes` (`test_*.py` ou `tests/`), `src`, `scripts` (`scripts/`, `ops/`), `outros`.
- Até 200 `ALVO`; 201 a 400 `NORMAL`; acima de 400 `BLOQUEADO`.
- `INDETERMINADO`: binário (NUL nos primeiros 8000 bytes, a heurística do git), submódulo, referência inexistente ou ambígua (tag e branch com o mesmo nome), merge-base ausente ou ambíguo, clone raso ou parcial, repositório SHA-256, erro do git ou exceção malformada.
- Link simbólico conta como uma linha.

## Isolamento
A medição roda num repositório vazio e temporário, que só lê os objetos do repositório do diretório atual. São ignorados de propósito: configuração local, global e de sistema, atributos (inclusive `.gitattributes` versionado, que não altera a contagem), drivers, textconv, grafts, refs `replace` e as variáveis `GIT_*` (`GIT_DIR` inclusive).

Saída: um JSON em uma linha. Exit 0 (`ALVO`, `NORMAL`, `EXCECAO`), 1 (`BLOQUEADO`), 2 (`INDETERMINADO`; argumento inválido também sai com 2, sem JSON).

## Exceção
`--exception` recebe um caminho relativo à raiz, lido **no merge-base**, nunca da branch:

```json
{"branch": "claude/x", "max_lines": 600, "approved_by": "tech lead", "reason": "motivo"}
```

O JSON tem exatamente as quatro chaves, sem repetição, com textos não vazios e `max_lines` inteiro positivo; fora disso, `INDETERMINADO`, qualquer que seja o tamanho. Acima de 400, resulta em `EXCECAO` se HEAD for a branch nomeada e o total não passar de `max_lines`. Arquivo ausente no merge-base não vale. Só `refs/heads/` e `refs/remotes/origin/` têm branch: tag, outro remoto, SHA e HEAD destacado não usam a exceção.

## Limites
- O guard não sabe quem escreveu a exceção nem quando: o revisor confere que foi o tech lead, antes do início, e não o autor.
- Um merge posterior da main pode trazer exceção criada no meio do trabalho.
- Script renomeado sem sufixo reconhecido, classificado como `documentos` (por exemplo, `.md`), passa.
- Mover arquivo conta em dobro, de propósito.
- Repositório cujo caminho contém `:` dá `INDETERMINADO` (separador da lista de objetos alternativos do git).
- A linha de comando e o `git` do `PATH` são confiados.
