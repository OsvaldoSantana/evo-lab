# Observatório (protótipo D10, especulativo)

Visualizador somente leitura de duas execuções roteirizadas gravadas. Sem LLM. Não altera nem comanda a simulação.

## Ver a demonstração
- **Qualquer PC ou Android:** abra `ui/preview/evo-demo.html` (duplo clique ou "abrir com" o navegador). Não usa rede.
- **Windows:** duplo clique em `iniciar-observatorio.cmd` (precisa de Python 3, não de Node). Abre `http://127.0.0.1:8765/`.
- **Linha de comando:** `python scripts/observatory.py` (`--port`, `--no-browser`). Só a própria máquina acessa.

No Android, alguns apps de arquivos mostram o HTML sem executar JavaScript; a página então exibe o aviso "precisa de JavaScript". Nesse caso, abra pelo Chrome. A abertura em aparelho real e no Windows nativo ainda **não foi testada**.

## Como ler a tela
Mapa: (0,0) é o canto superior esquerdo. Círculo: agente. Quadrado amarelo: item no chão. `+n`: itens carregados. Contorno roxo tracejado: destino de tarefa. Ação recusada: anel tracejado com ✕ no mapa, e a palavra RECUSADA com borda tracejada no texto.

## Desenvolver (Node 22.12 ou superior)
```sh
uv run --locked python scripts/export_viewer_fixture.py        # regrava ui/fixtures
cd ui
npm ci
npm run preview:html      # compila e gera preview/evo-demo.html
npm run lint && npm run typecheck && npm run test && npm run e2e
```
No Windows, `preview:html` chama `python3`; se não existir, rode `npm run build` e depois `python ..\scripts\build_preview.py`.

`npm run e2e` testa o HTML versionado, então gere-o antes. Se não houver Chromium do Playwright, `npx playwright install chromium` ou aponte `PLAYWRIGHT_CHROMIUM_PATH`. Capturas saem em `ui/test-results/capturas/`.

Conferências sem regravar: `scripts/export_viewer_fixture.py --check` e `scripts/build_preview.py --check`.
