# Guard local de tamanho de PR (REC-001, issue #25)

Mede o tamanho revisável antes de abrir o PR. Só biblioteca padrão e git; não é gate, hook nem CI, e não faz parte do produto.

```sh
python ops/pr-size/pr_size.py BASE [HEAD] [--exception CAMINHO]
pytest -q ops/pr-size
```

## Regra
- Soma adições e exclusões de `git diff --numstat` entre o merge-base único e HEAD (padrão `HEAD`). Só commits contam.
- **À parte** (lista fechada): `contracts/*.md|json` (`contratos`); `.md` e `docs/*.csv` (`documentos`); `uv.lock`, `eventos.jsonl` e `.json .jsonl .log .txt .csv` em `evidence/` (`gerados`).
- **Conta** todo o resto, inclusive o que não for reconhecido. Qualquer sufixo `.py .sh .ps1 .js .ts` conta, mesmo `.py.txt` em `evidence/`.
- Classes, nesta ordem: `evidencia` (`evidence/`), `testes` (`test_*.py` ou `tests/`), `src`, `scripts` (`scripts/`, `ops/`), `outros`.
- Até 200 `ALVO`; 201 a 400 `NORMAL`; acima de 400 `BLOQUEADO`.
- `INDETERMINADO`: binário, referência inexistente, merge-base ausente ou ambíguo, clone raso, erro do git ou exceção malformada.

Saída: um JSON em uma linha. Exit 0 (`ALVO`, `NORMAL`, `EXCECAO`), 1 (`BLOQUEADO`), 2 (`INDETERMINADO`; argumento inválido também sai com 2, sem JSON).

## Exceção
`--exception` recebe um caminho relativo à raiz, lido **no merge-base**, nunca da branch:

```json
{"branch": "claude/x", "max_lines": 600, "approved_by": "tech lead", "reason": "motivo"}
```

Acima de 400, resulta em `EXCECAO` se HEAD for a branch nomeada e o total não passar de `max_lines`. Arquivo ausente no merge-base não vale. Se HEAD for dado como SHA ou estiver destacado, não há branch e a exceção não vale.

## Limites
- O guard não sabe quem escreveu a exceção nem quando: o revisor confere que foi o tech lead, antes do início, e não o autor.
- Um merge posterior da main pode trazer exceção criada no meio do trabalho.
- Script renomeado sem sufixo reconhecido, classificado como `documentos` (por exemplo, `.md`), passa.
- Mover arquivo conta em dobro, de propósito.
