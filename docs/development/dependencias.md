# Dependências e licenças (D00, PD-001 §14; PIT-001 §03.1)
Levantamento de 25/12/2026, SHA `b6c6b1f`. A licença é a **declarada nos metadados do pacote**; não houve revisão jurídica nem leitura dos textos de licença. O produto não tem dependência em tempo de execução (`dependencies = []`).

## 1. Pacotes do `uv.lock` (desenvolvimento e teste)
| Pacote | Versão | Licença | Fonte | Instalado neste Linux/3.12 |
| --- | --- | --- | --- | --- |
| colorama | 0.4.6 | BSD License | PyPI JSON (classifier) | não |
| coverage | 7.18.0 | Apache-2.0 | METADATA (License) | sim |
| hypothesis | 6.177.3 | MPL-2.0 | METADATA (License-Expression) | sim |
| iniconfig | 2.3.1 | MIT | METADATA (License-Expression) | sim |
| librt | 0.17.0 | MIT | METADATA (License-Expression) | sim |
| mypy | 1.20.2 | MIT | METADATA (License-Expression) | sim |
| mypy-extensions | 1.2.0 | MIT | PyPI JSON (License-Expression) | não |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | METADATA (License-Expression) | sim |
| pathspec | 1.1.1 | Mozilla Public License 2.0 (MPL 2.0) | METADATA (classifier) | sim |
| pluggy | 1.7.0 | MIT | METADATA (License) | sim |
| pygments | 2.21.1 | BSD-2-Clause | METADATA (License-Expression) | sim |
| pytest | 9.2.0 | MIT | METADATA (License-Expression) | sim |
| ruff | 0.17.8 | MIT | METADATA (License-Expression) | sim |
| sortedcontainers | 2.4.0 | Apache 2.0 | METADATA (License) | sim |
| typing-extensions | 4.16.0 | PSF-2.0 | PyPI JSON (License-Expression) | não |

"Não instalado" vale para este ambiente (marcador de plataforma ou de versão do Python no lock). A versão é a do lock.

## 2. Ferramentas chamadas por `--with` ou `uvx`
Só a ferramenta principal tem versão fixada. **As transitivas são as resolvidas em 25/12/2026 para Python 3.12 e podem mudar** (`uv pip compile`).

| Ferramenta | Onde é chamada | Licença |
| --- | --- | --- |
| jsonschema 4.26.0 | `scripts/check_schemas.py`, via `--with` | MIT |
| mutmut 3.10.0 | `scripts/measure_mutation.py`, via `--with` | BSD-3-Clause |
| detect-secrets 1.5.0 | `scripts/scan_g01.py`, via `uvx` | Apache Software License |

`uv audit`, usado por `scan_g01.py`, é parte do próprio `uv` e está em modo de pré-visualização.

### Transitivas resolvidas
Fonte: PyPI JSON da versão indicada, ou METADATA instalada para as que coincidem com o lock.

| De | Pacotes (versão, licença) |
| --- | --- |
| jsonschema | attrs 26.1.0 MIT; jsonschema-specifications 2025.9.1 MIT; referencing 0.37.0 MIT; rpds-py 2026.12.2 MIT; typing-extensions 4.16.0 PSF-2.0 |
| mutmut | click 8.5.1 BSD-3-Clause; coverage 7.18.0 Apache-2.0; iniconfig 2.3.1 MIT; libcst 1.10.0 MIT License; linkify-it-py 2.2.3 MIT; markdown-it-py 4.4.0 MIT License; mdit-py-plugins 0.8.0 MIT License; mdurl 0.1.2 MIT License; packaging 26.4 Apache-2.0 OR BSD-2-Clause; platformdirs 4.16.0 MIT; pluggy 1.7.0 MIT; pygments 2.21.1 BSD-2-Clause; pytest 9.2.0 MIT; pyyaml 6.0.5 MIT; rich 15.0.0 MIT; setproctitle 1.3.8 BSD-3-Clause; textual 8.2.8 MIT; typing-extensions 4.16.0 PSF-2.0 |
| detect-secrets | certifi 2026.11.20 MPL-2.0; charset-normalizer 3.5.3 MIT; idna 3.22 BSD-3-Clause; pyyaml 6.0.5 MIT; requests 2.34.2 Apache-2.0; urllib3 2.8.1 MIT |

## 3. Observações
- MPL-2.0 (hypothesis, pathspec, certifi) é copyleft por arquivo. Hoje todas são ferramentas de desenvolvimento, não distribuídas com o produto; reavaliar antes de empacotar (G06).
- CPython, SQLite, uv, Git e GitHub CLI: ver a seção 4.
- Dependência nova exige justificativa e atualização deste registro.

## 4. Runtimes e ferramentas de base
Consulta em 26/12/2026, nas versões de `inventario.md`. **Não é revisão jurídica**: registra o que o próprio projeto declara. Componentes de terceiros embutidos nos binários e empacotamentos de distribuição (Ubuntu, imagem do runner) não foram levantados.

| Item | Versões inventariadas | Licença declarada | Fonte oficial |
| --- | --- | --- | --- |
| CPython | 3.12.3 (projeto), 3.13.18 (sistema), 3.12.13 (runner Windows) | Python Software Foundation License Version 2; o mesmo arquivo reúne as licenças históricas (BeOpen, CNRI, CWI) e a Zero-Clause BSD para código da documentação | `LICENSE` nas tags [v3.12.3](https://raw.githubusercontent.com/python/cpython/v3.12.3/LICENSE), [v3.12.13](https://raw.githubusercontent.com/python/cpython/v3.12.13/LICENSE) e [v3.13.18](https://raw.githubusercontent.com/python/cpython/v3.13.18/LICENSE); [página de licença](https://docs.python.org/3.12/license.html) |
| SQLite | 3.45.1 (Linux), 3.53.1 (runner Windows) | domínio público | [sqlite.org/copyright.html](https://sqlite.org/copyright.html); versões: [3.45.1](https://sqlite.org/releaselog/3_45_1.html), [3.53.1](https://sqlite.org/releaselog/3_53_1.html) |
| uv | 0.11.32 | Apache-2.0 ou MIT, à escolha de quem usa | [LICENSE-APACHE](https://raw.githubusercontent.com/astral-sh/uv/0.11.32/LICENSE-APACHE) e [LICENSE-MIT](https://raw.githubusercontent.com/astral-sh/uv/0.11.32/LICENSE-MIT) na tag 0.11.32; [política de licença](https://docs.astral.sh/uv/reference/policies/license/) |
| Git | 2.43.0 (Linux) | GPL versão 2 | [COPYING na tag v2.43.0](https://raw.githubusercontent.com/git/git/v2.43.0/COPYING); [git-scm.com/about](https://git-scm.com/about) |
| Git for Windows | 2.56.1.windows.2 (runner Windows) | GPL versão 2 (arquivo do Git; os demais programas do pacote não foram levantados) | [COPYING na tag v2.56.1.windows.2](https://raw.githubusercontent.com/git-for-windows/git/v2.56.1.windows.2/COPYING) |
| GitHub CLI | 2.89.0 | MIT | [LICENSE na tag v2.89.0](https://raw.githubusercontent.com/cli/cli/v2.89.0/LICENSE) |

Nenhum desses itens é distribuído com o produto. Reavaliar antes de empacotar (G06).
