# ADR-002 — Export vinculado ao plano e ao limite
Estado: proposto. Desenho aprovado pelo gestor na missão de fechamento do G01; revisão independente e homologação pendentes. Base: `04c781d`. Contrato: `contracts/CONTROL_G01.md` revisão 3. Achado: IR-03.

## Contexto
O documento v1 (`RUNNER.md`) não contém os planos, e `replay` não os conhece. Numa execução concluída, trocar `max_rounds` de 12 para 11 passa em `replay`. Fora do banco, plano e limite não ficam comprovados. O contrato v1 é congelado, e o banco não deve migrar.

## Decisão
1. `control export` sem opção continua produzindo o mesmo documento v1.
2. `control export --with-manifest` produz um envelope com exatamente `format` (`"evo-control-export/1"`), `run_id`, `contract` (`"evo-control/1"`), `manifest` (`seed`, `max_rounds`, `plans`), `manifest_hash` e `run` (o documento v1 completo).
3. `manifest_hash` é o SHA-256 do JSON canônico de `{contract, run_id, scenario, manifest}`. É derivado sob demanda, não é gravado e não exige migração. `status` e as respostas que o reaproveitam passam a informá-lo, para o operador poder anotá-lo fora do banco.
4. `control check-export ARQUIVO [--expect-manifest HASH]` lê só o arquivo e não abre nem cria banco.
5. A regra "cada evento é o que schedule e plano determinam" passa a existir uma vez, em `src/evo/manifest.py`, usada pelo controlador e pelo verificador de arquivo. O módulo não abre banco.

Além das exigências aprovadas, o verificador aplica ao `run` a regra de `stop_after` que o contrato §6 já fixa (nulo em `complete`/`limit`; número de eventos em `cancelled`) e recusa chave JSON repetida no arquivo. As duas só rejeitam documentos que o export nunca produz.

## Alternativas rejeitadas
- **Campo novo no v1:** quebraria o contrato aceito e o `replay` estrito.
- **Gravar `manifest_hash` no banco:** seria reescrito junto com o resto por quem altera o banco, e exigiria migração.
- **Arquivo lateral com o plano:** dois arquivos sem vínculo entre si.
- **Assinatura com chave:** traria gestão de segredo, fora do escopo de G01.

## Limites
- Um documento v1 isolado continua sem provar plano e limite. Para evidência, usar o envelope.
- **IR-04:** quem altera o banco, ou o arquivo, pode recalcular todos os hashes. Sem `--expect-manifest`, passa qualquer alteração coerente e resselada, inclusive de `run_id`, seed (42 e −42 geram o mesmo schedule), limite e eventos passados. A conferência externa só vale se o operador tiver guardado o `manifest_hash` fora do banco **antes** da adulteração.
- `manifest_hash` vincula cenário, `run_id`, seed, limite e planos, **não o ponto de parada**: prova o que foi pedido, não o que foi executado. Como a execução é função do manifesto, passa mesmo com o hash correto um envelope com prefixo menor (reescrito como `cancelled`) ou maior, inclusive de uma execução nunca realizada. Para provar o término, guardar também `status`, `position` e `state_hash` finais e compará-los com a saída de `check-export` (`stop_reason`, `events`, `final_hash`).
- O envelope não registra `epoch`: pausas e retomadas não aparecem no arquivo.
- Não há importação para banco (G06); AT-10 continua parcial.

## Consequências
- `status` ganha a chave `manifest_hash`; quem exige o conjunto exato de chaves precisa atualizar.
- `src/evo/manifest.py` entra no escopo crítico da medição de mutação.
- Rollback: reverter os commits. O banco não muda; envelopes já gravados deixam de ter verificador, e o `run` dentro deles continua sendo um v1 válido.
