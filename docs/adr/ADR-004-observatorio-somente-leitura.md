# ADR-004: protótipo do observatório como replay somente leitura, em um único HTML

- Estado: **proposto**, especulativo. Não integrar antes da homologação do G01. O autor não aprova a própria mudança.
- Data: 25/12/2026. Pacote D10, SPRINT-002.

## Contexto
É preciso mostrar uma execução roteirizada no celular e no PC, sem criar um segundo lugar onde as regras do mundo sejam calculadas e sem abrir a simulação a rede.

## Decisão
1. `scripts/export_viewer_fixture.py` é a única ponte com o domínio: usa `run_scripted` e `step`, grava o estado após cada evento (`evo-viewer-fixture/1`) e confere os hashes e `replay`.
2. A interface (TypeScript estrito, React, Vite, Canvas 2D, conforme PD-001 §03.1) só lê esses estados. Ela filtra e formata (itens de um agente, última ação, percentual), mas não decide se uma ação vale.
3. A entrega é um HTML único e determinístico, com CSP `default-src 'none'` e hashes dos blocos embutidos; abre por `file://`.
4. O servidor opcional usa só a biblioteca padrão, escuta em `127.0.0.1` e entrega apenas essa página. Sem FastAPI.
5. O HTML gerado e os fixtures são versionados, para o PC não precisar de Node. Os testes Python acusam fixtures ou dados embutidos desatualizados.

## Formato `evo-viewer-fixture/1`
Chaves: `format`, `name`, `title`, `source{scenario,plans}`, `seed`, `max_rounds`, `stop_reason`, `final_hash`, `api_cost`, `initial{state,metrics}`, `events[]`. Cada evento repete o evento do run (`seq`, `round`, `actor_id`, `action`, `result`, `previous_hash`, `state_hash`) e acrescenta `state` e `metrics{score,events,rejected}`. Mudança incompatível troca o número do formato.

## Consequências e limites
- O arquivo cresce com eventos × tamanho do estado. Serve ao P0, não a execuções longas.
- Mudar o código da interface exige recompilar e versionar o HTML; `build_preview.py --check` compara com um build local, mas o gate Python não compila JavaScript.
- Controle ao vivo (pausar ou parar a simulação) fica para fase posterior e precisa de outra decisão.

## Alternativas descartadas
Servidor com API consultando o motor (exige processo vivo e não abre no celular); regras reimplementadas em TypeScript (duas fontes de verdade).
