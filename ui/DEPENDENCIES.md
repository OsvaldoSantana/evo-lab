# Dependências da interface (D10)

Versões exatas em `package.json`; árvore completa, com hashes, em `package-lock.json`.
Instalar sempre com `npm ci`. Fonte: registro público do npm. Nada é carregado de CDN.

## Distribuídas dentro do HTML

| Pacote | Versão | Licença |
| --- | --- | --- |
| react | 19.3.1 | MIT |
| react-dom | 19.3.1 | MIT |
| scheduler (transitiva do react-dom) | 0.28.0 | MIT |

O aviso MIT vai dentro de `preview/evo-demo.html` (inserido por `scripts/build_preview.py`).

## Só para compilar e testar (diretas)

| Pacote | Versão | Licença |
| --- | --- | --- |
| @eslint/js | 10.0.1 | MIT |
| @playwright/test | 1.63.0 | Apache-2.0 |
| @types/node | 22.20.8 | MIT |
| @types/react | 19.3.4 | MIT |
| @types/react-dom | 19.3.0 | MIT |
| @vitejs/plugin-react | 6.4.0 | MIT |
| eslint | 10.17.0 | MIT |
| eslint-plugin-react-hooks | 7.1.1 | MIT |
| globals | 17.15.1 | MIT |
| typescript | 6.0.3 | Apache-2.0 |
| typescript-eslint | 8.77.0 | MIT |
| vite | 8.4.6 | MIT |
| vitest | 5.1.2 | MIT |

## Árvore completa

205 entradas no lock (inclui binários opcionais de outras plataformas), por licença:
Apache-2.0: 19, BSD-2-Clause: 5, BSD-3-Clause: 2, BlueOak-1.0.0: 2, CC-BY-4.0: 1, ISC: 10, MIT: 154, MPL-2.0: 12.

Fora de MIT/Apache/ISC/BSD (todas apenas de desenvolvimento, não vão no HTML):
- @isaacs/nonrecursive-glob-match 1.1.13 (BlueOak-1.0.0)
- caniuse-lite 1.0.30001835 (CC-BY-4.0)
- lightningcss 1.33.0 (MPL-2.0)
- minimatch 11.0.26 (BlueOak-1.0.0)
- binários por plataforma do lightningcss (MPL-2.0)

O Chromium usado pelo Playwright não vem do npm; não é distribuído com o projeto.
