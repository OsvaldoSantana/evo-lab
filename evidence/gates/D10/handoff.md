# Handoff D10 | Protótipo do observatório (#15) | EVO-PROMPT-005, SPRINT-002

**ESPECULATIVO, NÃO INTEGRAR antes da homologação do G01.** O autor não aprova o próprio trabalho: falta revisão independente. AT-11 **não** é alegado.

- Prompt: SHA256 `5bdea445ae5502fdccc1f20fecb0325ad531198ca96546540c78ffb49f470f97` (conferido), não alterado.
- Base: `main` `17a2fa43292562ecb925967e9691609735f27844` (conferida, sem divergência).
- Branch: `claude/lucid-hopper-f881pm` (designada pela sessão). PR #2 e sua branch não foram usados.
- SHA do código testado abaixo: `706d5c4f944af5aaa0376a072dd78db5669d94ff`. Os commits seguintes acrescentam só evidência; o gate release do SHA final está registrado na descrição do PR (um arquivo não pode conter o próprio SHA).

## Itens de trabalho

| # | Item | Estado | Nota |
| --- | --- | --- | --- |
| 1 | `export_viewer_fixture.py` | PASS | `run_scripted` + `step`, confere cada hash, `final_hash` e `replay` |
| 2 | Dois fixtures | PASS | `seed42`: 19 eventos, 0 recusas, `complete`, hash `f154d45b…`. `recusas` (seed 7, cenário e planos novos): 24 eventos, 6 recusas, `limit` |
| 3 | Interface | PASS em Chromium | TypeScript 6.0.3 estrito, React, Vite, Canvas 2D |
| 4 | Aviso fixo | PASS | também no HTML sem JavaScript e na tela de erro (estes dois sem teste de navegador) |
| 5 | HTML único determinístico | PASS | 273375 bytes, sha256 `a437d803cddbae1f1af7e0ed98a71b376da07bbf5a5a8e63808efde4e220ecae`; idêntico ao recompilar em clone limpo, em outro caminho |
| 6 | `observatory.py` e `.cmd` | PARCIAL | servidor testado no Linux; o `.cmd` e a abertura automática do navegador não foram executados |
| 7 | Versões e licenças | PASS | `package-lock.json`, `ui/DEPENDENCIES.md`; aviso MIT do React dentro do HTML |

## Critérios de aceite

| Critério | Estado | Evidência |
| --- | --- | --- |
| Playwright igual ao arquivo em todos os eventos, nos dois fixtures; teste Python contra o motor | PASS | `ui/e2e/viewer.spec.ts`, `tests/test_viewer_fixture.py` |
| Recusa distinta sem depender de cor; aviso em todas as telas | PASS | palavra RECUSADA, ✕, borda e anel tracejados |
| `file://` sem rede; capturas celular e desktop | PASS | única requisição é o próprio arquivo; CSP `default-src 'none'`; `capturas/` |
| Servidor só em 127.0.0.1, sem outros arquivos | PASS (Linux) | `tests/test_observatory.py` |
| ESLint, tsc, Vitest (12), Playwright (8), sem falha nem pulado | PASS | `logs/` |
| `npm audit` | PASS | 0 vulnerabilidades |
| `detect-secrets` 1.5.0 classificado | PASS | abaixo |
| Release em clone limpo | PASS | `release/verification.json`: 46 testes, 30126 subtestes, ramos 98,9%, mutantes 12/12 |
| Diff só no escopo permitido | PASS | `.gitignore` é a única edição; o resto são arquivos novos autorizados |
| Windows nativo | NAO_EXECUTADO | |
| Abertura em celular Android real | NAO_EXECUTADO | só emulação (412 px e 360 px) no Chromium |
| AT-11 | NÃO ALEGADO | |

## Comandos e exit codes (clone limpo em `706d5c4`, Linux, Node 22.22.0)

| Comando | Exit |
| --- | --- |
| `uv sync --locked` | 0 |
| `uv run --locked python scripts/verify.py --profile release --output <scratch>/release` | 0 |
| `uv run --locked python scripts/export_viewer_fixture.py --check` | 0 |
| `npm ci` | 0 |
| `npm run build` | 0 |
| `python3 ../scripts/build_preview.py --check` | 0 |
| `npm run lint` | 0 |
| `npm run typecheck` | 0 |
| `npm run test` | 0 |
| `npm run e2e` | 0 |
| `npm audit` | 0 |
| `uvx detect-secrets==1.5.0 scan --no-verify` | 0 |

`--output` foi usado para o gate não escrever fora de `evidence/gates/D10/`. Nos logs copiados, o caminho temporário foi trocado por `<scratch>`.

Controle negativo: com uma posição adulterada no fixture, o Playwright falhou (`Expected "(2, 1)"`, `Received "(1, 0)"`); o arquivo foi restaurado e conferido.

## detect-secrets: 104 ocorrências, nenhum segredo

| Onde | Qtde | Classificação |
| --- | --- | --- |
| `evidence/gates/` anteriores (já na main) | 69 | hashes de evidência; não alterados |
| `ui/fixtures/seed42.json`, `recusas.json` | 31 | SHA-256 de estado |
| `tests/test_viewer_fixture.py` | 1 | prefixo do `final_hash` esperado |
| `ui/preview/evo-demo.html`, linha 19 | 2 | hashes da CSP |
| `ui/preview/evo-demo.html`, linha 35 | 1 | falso positivo: tabela de tipos de `input` do React (`password:!0`) |

O `package-lock.json` é ignorado pelo filtro de lockfile da ferramenta. A varredura rodou antes de existir esta pasta de evidência.

## Capturas
`capturas/`: `celular-inicio`, `celular-recusa`, `celular-pagina`, `celular-estreito-recusa`, `desktop-inicio`, `desktop-recusa`.

## Limites
- Prova apenas que a tela reproduz duas execuções roteirizadas; nada sobre agentes com modelo, emergência ou controle ao vivo.
- O gate Python não compila JavaScript: mudança em `ui/src` sem recompilar só é vista por `build_preview.py --check`.
- Testado só em Chromium (o pré-instalado no ambiente). Firefox e Safari não.
- Acessibilidade: textos equivalentes ao mapa e alvos de 44 px; sem teste com leitor de tela.
- Alguns visualizadores de arquivo do Android não executam JavaScript; abrir pelo Chrome. Não testado em aparelho.
- O layout do mapa foi desenhado para o P0; células com muitos agentes ou itens ficariam ilegíveis.
- Sem CI, deploy ou publicação.
