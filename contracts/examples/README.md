# Exemplos dos schemas v1

Verificados por `scripts/check_schemas.py`. A pasta diz o que se espera de cada arquivo:

| Pasta | Schema | Motor | Significado |
| --- | --- | --- | --- |
| `valid/<tipo>/` | aceita | aceita | documento correto |
| `invalid_schema/<tipo>/` | **rejeita** | rejeita | defeito de forma, visível sem executar nada |
| `invalid_engine/<tipo>/` | aceita | **rejeita** | forma correta, conteúdo que só o motor recusa |
| `engine/actions.json` | — | — | ações sobre um estado dado, com o resultado esperado do motor |

`<tipo>` é `action`, `scenario`, `state`, `result`, `event`, `run` ou `control-export`.

Ressalvas:
- `event` e `result` são saída do motor e não têm verificador isolado; neles só o schema é conferido.
- Em `action`, "o motor aceita" significa não responder `INVALID_SCHEMA`. A ação ainda pode ser recusada por regra do jogo.
- `engine/actions.json` tem pelo menos um caso aceito por tipo de ação e um caso por código de rejeição. O campo `action_schema` diz se o schema de ação aceita a proposta. `invalid-schema-float-coordinate` é o caso em que o schema aceita (`1.0`) e o motor responde `INVALID_SCHEMA`.
- `valid/run/complete-with-unused-stop-after.json` mostra que o documento v1 pode ter `stop_after` inteiro com `stop_reason: complete`. No export vinculado isso é rejeitado.

Os documentos válidos foram gerados pelo motor no SHA `b6c6b1f`, com `fixtures/p0.json`, `fixtures/p0_plans.json` e um cenário mínimo de uma célula. Os inválidos são alterações pontuais deles. Os hashes são reais e não autenticam nada.

```sh
uv run --locked --with jsonschema==4.26.0 python scripts/check_schemas.py
# para conferir uma cópia dos exemplos:
uv run --locked --with jsonschema==4.26.0 python scripts/check_schemas.py --examples <pasta>
```
