# ADR-003 — Baseline de contratos: prosa, JSON Schema e o que só o motor valida
Estado: proposto; revisado por sessão distinta da autora e julgado no PR #28; aceite do gestor pendente junto com D01. Base: `b6c6b1f`. Cartão: D01 (#4). Requisitos: PD-001 §05 e §14; PIT-001 §03.1.

## Contexto
`contracts/P0.md`, `RUNNER.md` e `CONTROL_G01.md` descrevem ações, estado, eventos e exports em prosa. Não havia forma legível por máquina nem exemplos válidos e inválidos. O produto não tem dependências em tempo de execução, e o motor já valida tudo o que precisa.

## Decisão
1. Os contratos em prosa e o motor continuam sendo a autoridade. Os schemas **descrevem o comportamento atual**; não criam regra nem mudam comportamento. Divergência entre os três é achado a registrar, não a acomodar.
2. JSON Schema draft 2020-12 em `contracts/schemas/v1/`, com `$id` no formato `urn:evo:schema:v1:<nome>`. As referências usam o URN; o verificador monta o registro a partir da pasta, sem rede.
3. Versão: aceitar ou recusar documentos diferentes de antes exige pasta `v2/`, novos `$id` e ADR. Correção em que o schema estava errado sobre o motor fica em `v1/`, com o caso adicionado aos exemplos.
4. `scripts/check_schemas.py` confere schemas, exemplos, export real da CLI e uma varredura determinística do motor. `jsonschema==4.26.0` entra só por `--with`; não vai para `pyproject.toml`, `uv.lock` nem `tests/`.

## Cobertura

| Schema | O schema valida | Só o motor valida |
| --- | --- | --- |
| `action` | 7 tipos, chaves exatas, tipos dos argumentos, `item_ids` sem repetição | `int` contra `1.0`; existência de item, tarefa e ator; regras do jogo |
| `scenario` | chaves, limites de tamanho, receita não vazia | posições dentro de `width` x `height` |
| `state` | chaves, tipos, coerência de `delivered`, `holder` e `position` | limites do mapa; holder existente; capacidade; `delivered_ids` ordenado e coerente; `score` |
| `result` | 14 códigos (`OK` e 13 rejeições), coerência com `accepted` e com o tipo | qual código cabe em cada situação |
| `event` | chaves, hashes em formato, tipo do resultado igual ao da ação, ação malformada nunca aceita | schedule, encadeamento, resultado recalculado |
| `run` | chaves, limites, motivo de parada | tudo o que `replay` recalcula: eventos, hashes, estado final, número de eventos |
| `control-export` | envelope, manifesto, `stop_after` nulo fora de `cancelled` | `manifest_hash`, coerência entre blocos, eventos contra os planos, atores dos planos |

Em todos: só o motor recusa `NaN`, chave JSON repetida (`check-export`), texto não codificável em UTF-8 e `1.0` onde se exige `int`. Um parser JSON comum pode apagar a chave repetida antes de o schema ver o documento.

## Diferenças registradas entre fontes
- **`1.0`:** JSON Schema trata `1.0` como `integer`; o motor exige `int`. Não há forma portátil de expressar a diferença.
- **Códigos:** `P0.md` aceita "qualquer código estável não vazio". O schema fixa o conjunto emitido hoje; um código novo quebra o verificador de propósito.
- **Formato da ação:** o MD-001 §04 ilustra um envelope com `schema_version`, `actor_id`, `turn_id` e `args`. O contrato P0 usa a ação plana `{type, ...}`, e ator e turno vêm do scheduler. Os schemas seguem o P0.
- **Catálogo:** o MD-001 §04 lista 13 ações; o P0 implementa 7. `MESSAGE`, `READ_NOTE`, `WRITE_NOTE`, `REVISE_NOTE`, `PROPOSE_ROLE` e `ACK_ROLE` são de fases futuras.
- **`stop_after`:** no v1 pode ser inteiro em execução `complete` ou `limit`; no export vinculado, não.

## Fora dos schemas
Linhas JSON de `evo control` (status, evento confirmado, resposta de `check-export`), saídas de `demo`, `replay` e `ledger-check`, tabelas SQLite e relatórios dos gates. Erros operacionais não são JSON: mensagem em stderr e código 2.

## Alternativas rejeitadas
- **Pydantic ou `jsonschema` no produto:** acrescentaria dependência e um segundo validador em tempo de execução.
- **Gerar schemas do código:** o domínio valida por funções, sem tipos declarados de onde gerar.
- **Validar dentro de `tests/`:** exigiria a dependência no projeto e está fora do escopo de D01.

## Consequências
- `check_schemas.py` **não faz parte** de `verify.py` nem de `verify_g01.py`; precisa ser rodado à parte, ou os schemas envelhecem sem aviso. Incluí-lo num gate é decisão de outra missão.
- As dependências transitivas de `jsonschema` não ficam fixadas por `--with` (ver `docs/development/dependencias.md`).
- Rollback: reverter os commits. Nenhum comportamento, banco ou export muda.
