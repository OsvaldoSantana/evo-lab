# Métricas de operação da equipe (EVO-OPS-EVAL, issue #25)

Coletor mínimo sobre o trabalho da equipe que constrói o EVO. **Não faz parte do produto:** não lê nem altera o ledger ou a simulação, usa só a biblioteca padrão e não acessa a rede.

| Arquivo | Conteúdo |
| --- | --- |
| `eventos.jsonl` | Um fato por linha. Só cresce. |
| `evo_metrics.py` | Valida os eventos e gera a visão. |
| `test_evo_metrics.py` | Testes, inclusive os casos que devem ser recusados. |
| `LINHA_DE_BASE.md` | Visão gerada a partir dos eventos. Não editar à mão. |

## Como validar e gerar

Na raiz do repositório:

```sh
python ops/metrics/evo_metrics.py check ops/metrics/eventos.jsonl
python ops/metrics/evo_metrics.py report ops/metrics/eventos.jsonl --out ops/metrics/LINHA_DE_BASE.md
uv run --locked python -m pytest -q ops/metrics
```

`check` e `report` saem com 0 quando os dados passam e com 2 quando são recusados. O perfil `release` de `scripts/verify.py` **não** executa estes testes (`testpaths = ["tests"]`): rode o terceiro comando à parte. Um dos testes exige que `LINHA_DE_BASE.md` seja igual, byte a byte, à gerada dos eventos, então regenere-a sempre que acrescentar evento.

Para conferir que nada antigo foi alterado, compare com a versão da `main`:

```sh
git show origin/main:ops/metrics/eventos.jsonl > ../eventos_antigos.jsonl
python ops/metrics/evo_metrics.py check ops/metrics/eventos.jsonl --base ../eventos_antigos.jsonl
```

Essa comparação só acontece quando `--base` é passado.

## Campos do evento

| Campo | Obrigatório | Significado |
| --- | --- | --- |
| `id` | sim | Identificador único do evento. |
| `ts` | sim | Momento do fato, UTC, terminado em `Z`. |
| `ts_precision` | sim | Origem do horário: `api`, `commit`, `arquivo_mtime` ou `registro_gestor`. |
| `type` | sim | `released`, `started`, `delivered`, `verdict`, `blocked`, `unblocked`, `gate_run`, `merged`, `acceptance`, `reopened` ou `escaped_defect`. |
| `item` | sim | `PR-n`, `PKG-Xnn` (pacote) ou `OPS-X` (operação sem PR). |
| `role` | sim | `gestor`, `executor`, `revisor`, `qa_externo`, `juiz`, `ci` ou `titular`. |
| `source` | sim | De onde o fato veio. Ver abaixo. |
| `sha` | em `delivered`, `verdict` e `merged` (exceto `OPS-`) | Commit, com 7 hexadecimais. Em `merged`, o commit de merge. |
| `head` | não | Head integrado. Um `merged` sem `READY` para o mesmo head é recusado. |
| `result` | em `verdict`, `acceptance` e `gate_run` | `PASS`, `READY`, `HOLD` ou `FAIL`. |
| `findings` | não | Contagem por severidade: `critico`, `alto`, `medio`, `baixo`, `nao_classificado`. |
| `gate`, `exit_code`, `contexto` | em `gate_run` | Gate executado, código de saída e onde rodou (`autor`, `pre_merge`, `pos_merge`, `independente`). `exit_code` 0 equivale a `PASS`. |
| `start`, `inputs` | não | Início da execução e resumo curto das entradas do gate (só o formato é validado). |
| `family`, `model`, `effort` | não | Ferramenta de IA registrada no fato. |
| `motivo` | não | Razão curta. |
| `corrects` | não | `id` do evento que este substitui. |

E-mail, link ou ID de sessão e endereço IPv4 são recusados.

## Correção: nunca reescrever

Um evento errado fica onde está. Acrescente no fim um evento completo, com `id` novo e `corrects` apontando para o antigo. O novo substitui o antigo inteiro nas métricas, inclusive o horário: `ts` é o momento **do fato** (o valor corrigido), não o momento em que a correção foi escrita. Um `corrects` para evento inexistente ou posterior é recusado.

## Como ler os números

- **Horários são aproximados.** `api` e `commit` podem ser conferidos no GitHub. `arquivo_mtime` é a data de um arquivo e pode ser posterior ao fato. `registro_gestor` é anotação manual. Durações curtas calculadas com essas duas fontes não devem ser lidas ao minuto.
- **Merge não é aceite.** `merged` diz que o código entrou na `main`. Aceite é um evento `acceptance` de um pacote (`PKG-`), e hoje nenhum pacote foi aceito.
- **Os dados do PR #29 são relato do autor, sem aceite.** As execuções de gate registradas com `contexto: autor` não foram reproduzidas de forma independente; a QA independente e o julgamento estão pendentes. Nada aqui é linha de base de qualidade ou de desempenho.
- **A amostra é pequena.** p50 e p90 são o valor observado mais próximo da posição (nearest-rank) e, com n<10, só descrevem.
- "Primeira aprovação" conta só PRs integrados: o primeiro veredito foi `PASS` ou `READY` e nenhum veredito foi `HOLD` ou `FAIL`.
- "Liberação→merge" é N/D quando a liberação registrada é posterior ao início.

## Sobre `source`

`source` cita commits, PRs e issues deste repositório e também **registros privados do projeto** (pareceres, decisões, prompts e memória do projeto). O leitor público não consegue conferir os registros privados; trate esses fatos como declarados.

Na entrega inicial, os 18 eventos com precisão `api` ou `commit` foram comparados com o GitHub em 26/12/2026 (horários, SHAs e resultados dos comentários citados), sem divergência. Os demais não foram conferidos.

## Consumo: fora do repositório

`--uso` aceita leituras de tokens e custo estimado. Esses dados **não entram no repositório**: nem o arquivo de entrada, nem uma visão gerada com `--uso`. Guarde os dois fora da árvore e sempre gere `LINHA_DE_BASE.md` sem `--uso`. Se existir um `ops/metrics/uso.jsonl`, o teste da linha de base o carrega e falha.

## Limites conhecidos do coletor

- O filtro de identificadores não reconhece nome de pessoa, caminho pessoal, nome de máquina nem IPv6. Quem publica confere o texto.
- `findings` que não seja objeto, ou `type`, `role` ou `result` em forma de lista ou objeto, encerra com traceback em vez de mensagem e exit 2.
- `report --uso` falha com divisão por zero se nenhuma leitura tiver custo, e o tipo de `cost_usd_platform` não é validado.
- Bloqueio sem desbloqueio não aparece na duração de bloqueio.
