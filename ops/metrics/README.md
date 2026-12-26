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

## Antes de publicar

Use sempre `check --base` com o `eventos.jsonl` do último commit publicado. Hoje é o de `c7e9bb1`; depois do merge, o da `main`.

```sh
git show c7e9bb1:ops/metrics/eventos.jsonl > ../eventos_publicados.jsonl
python ops/metrics/evo_metrics.py check ops/metrics/eventos.jsonl --base ../eventos_publicados.jsonl
```

`check` não autentica fontes, não reconhece nomes de pessoas nem de máquinas e só detecta reescrita com `--base`. Há revisão humana antes de publicar.

## Campos do evento

Cada linha é um objeto JSON, sem chave repetida.

| Campo | Obrigatório | Significado |
| --- | --- | --- |
| `id` | sim | Identificador único do evento: `E` seguido de dígitos. |
| `ts` | sim | Momento do fato, UTC, terminado em `Z`. |
| `ts_precision` | sim | Origem do horário: `api`, `commit`, `arquivo_mtime` ou `registro_gestor`. |
| `type` | sim | `released`, `started`, `delivered`, `verdict`, `blocked`, `unblocked`, `gate_run`, `merged`, `acceptance`, `reopened` ou `escaped_defect`. |
| `item` | sim | `PR-n`, `PKG-Xnn` (pacote) ou `OPS-X` (operação sem PR). |
| `role` | sim | `gestor`, `executor`, `revisor`, `qa_externo`, `juiz`, `ci` ou `titular`. |
| `source` | sim | De onde o fato veio, até 160 caracteres, com pontuação restrita. Ver abaixo. |
| `sha` | em `delivered`, `verdict` e `merged` de item `PR-` | Commit, com 7 hexadecimais. Em `merged`, o commit de merge. |
| `head` | em `merged` | Head integrado. Um `merged` sem `READY` para o mesmo head é recusado. |
| `result` | em `verdict`, `acceptance` e `gate_run` | `PASS`, `READY`, `HOLD` ou `FAIL`. |
| `findings` | não | Contagem por severidade: `critico`, `alto`, `medio`, `baixo`, `nao_classificado`. |
| `gate`, `exit_code`, `contexto` | em `gate_run` | Gate executado (`release`, `g01`, `schemas`, `scan`, `windows`), código de saída e onde rodou (`autor`, `pre_merge`, `pos_merge`, `independente`). `exit_code` 0 equivale a `PASS`. |
| `start`, `inputs` | não | Início da execução e resumo curto das entradas do gate (só o formato é validado). |
| `family`, `model`, `effort` | não | Ferramenta de IA registrada no fato. `family`: `claude` ou `gpt`; `effort`: `low`, `medium` ou `high`. |
| `motivo` | não | Razão curta: minúsculas, dígitos e `_`. Liga `unblocked` ao `blocked`. |
| `corrects` | não | `id` do evento que este substitui. |

Em `source`, `motivo`, `model` e `corrects`, uma barreira preventiva recusa e-mail, link, ID de sessão, endereço IP, prefixos comuns de token, sequência hexadecimal longa e caminhos pessoais comuns.

## Correção: nunca reescrever

Um evento errado fica onde está. Acrescente no fim um evento completo, com `id` novo e `corrects` apontando para o antigo. O novo substitui o antigo inteiro nas métricas, inclusive o horário: `ts` é o momento **do fato** (o valor corrigido), não o momento em que a correção foi escrita. Um `corrects` para evento inexistente ou posterior é recusado, assim como um segundo `corrects` para o mesmo evento: corrija a última revisão.

## Como ler os números

- **Horários são aproximados.** `api` e `commit` podem ser conferidos no GitHub. `arquivo_mtime` é a data de um arquivo e pode ser posterior ao fato. `registro_gestor` é anotação manual. Durações curtas calculadas com essas duas fontes não devem ser lidas ao minuto.
- **Merge não é aceite.** `merged` diz que o código entrou na `main`. Aceite é um evento `acceptance` de um pacote (`PKG-`), e hoje nenhum pacote foi aceito.
- **Os dados do PR #29 são relato do autor, sem aceite.** As execuções de gate registradas com `contexto: autor` não foram reproduzidas de forma independente; a QA independente e o julgamento estão pendentes. Nada aqui é linha de base de qualidade ou de desempenho.
- **A amostra é pequena.** p50 e p90 são o valor observado mais próximo da posição (nearest-rank) e, com n<10, só descrevem.
- "Liberação→merge" é N/D quando a liberação registrada é posterior ao início.

## Semântica das métricas

- **Aprovado sem retorno** (só PR integrado): a primeira revisão independente (revisor, QA externa ou juiz) deu PASS ou READY e não há HOLD nem FAIL de nenhum papel. Veredito do gestor não conta como revisão. Sem revisão independente ou sem merge: N/D.
- **Entrega→revisão**: uma espera por SHA entregue, até a primeira revisão independente daquele SHA. SHA sem revisão não entra.
- **READY→merge**: último READY do mesmo head antes do merge, de qualquer papel. **Não é medida de revisão independente.**
- **Bloqueio aberto**: `blocked` sem `unblocked` de mesmo `motivo`. Aparece como aberto, com duração censurada no fim da janela.
- **Throughput**: pacotes aceitos ao fim da janela dividido pelos dias da janela. Janela menor que 1 dia: mostra a contagem e "taxa N/D".
- **Lead time (PD-001 §12)**: do primeiro `released` do pacote (Ready) ao primeiro aceite PASS, em horas corridas. Liberar de novo antes do aceite não reinicia a contagem. Sem aceite: "N/D (nenhum pacote aceito)". Aceito sem `released` do pacote: N/D, dizendo qual falta. Início→merge e liberação→merge do PR são substitutos e não são lead time.
- Ligação ausente gera N/D com o motivo, nunca zero. Na tabela por PR o motivo é um código curto, com legenda. SHA entregue sem revisão independente aparece como `N/D (sem_revisao)`.
- **Um fato por linha** vale entre os eventos efetivos, depois das correções. O relatório lista cada correção e os campos que mudaram. Uma correção substitui o evento inteiro, inclusive tipo e item: confira essa lista na revisão.

## Linha de comando

`check eventos.jsonl [--base publicado.jsonl]` e `report eventos.jsonl --out LINHA_DE_BASE.md`. `report` exige `--out`; `--out` só cria arquivo novo ou substitui um relatório anterior; `--base` é outro arquivo, não vazio.

**Nunca redirecione saída do shell (`>`, `>>`) para o `eventos.jsonl`**: o shell altera o arquivo antes de o programa poder impedir.

## Sobre `source`

`source` cita commits, PRs e issues deste repositório e também **registros privados do projeto** (pareceres, decisões, prompts e memória do projeto). O leitor público não consegue conferir os registros privados; trate esses fatos como declarados.

Na entrega inicial, os 18 eventos com precisão `api` ou `commit` foram comparados com o GitHub em 26/12/2026 (horários, SHAs e resultados dos comentários citados), sem divergência. Os demais não foram conferidos.
