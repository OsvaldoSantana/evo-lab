# Inventário de equipamentos e versões (D00, PD-001 §14)
Coletas: 25/12/2026 e 26/12/2026. Sem nome de computador, usuário, número de série ou rede. Nada foi estimado.

## 1. PC do operador
**PENDENTE.** Falta a decisão do titular sobre se algum computador pessoal faz parte do equipamento do projeto. D00 permanece em HOLD.

| Campo | Valor |
| --- | --- |
| Sistema operacional, versão e arquitetura | N/D |
| Processador, núcleos e threads | N/D |
| Memória RAM | N/D |
| GPU, driver e memória de vídeo | N/D |
| Disco livre | N/D |
| Git, Python, launcher `py`, uv | N/D |
| Node, npm | N/D |
| Ollama, Claude Code, Codex, OpenCode | N/D |

Consequência: o PD-001 §14 pede a capacidade do equipamento; este requisito de D00 não está atendido para o PC do operador. No PC do operador nada foi executado. Windows nativo rodou só em runner hospedado: Windows Server 2025, SHA `b6c6b1f` ([execução 51863875306](https://github.com/OsvaldoSantana/evo-lab/actions/runs/51863875306)).

## 2. Ambiente onde o executor roda
Contêiner Linux efêmero de sessão em nuvem. Descreve só esta execução; não representa o PC do operador nem garante que outra sessão seja igual.

| Campo | Valor | Fonte |
| --- | --- | --- |
| Sistema | Ubuntu 24.04.5 LTS | `/etc/os-release` |
| Kernel e arquitetura | Linux 6.18.44-fc-v5705, x86_64 | `uname -srm` |
| Processador | Intel Xeon @ 2.10GHz (nome exposto pela virtualização) | `/proc/cpuinfo` |
| Núcleos | 4, um thread por núcleo | `lscpu` |
| Memória RAM | 15,7 GiB | `/proc/meminfo` |
| GPU | nenhuma exposta (`nvidia-smi` ausente, sem `/dev/nvidia*` e `/dev/dri`) | verificação local |
| Disco do repositório | 252 GB totais, 60 GB livres na coleta; a sessão tem cota própria | `df -h` |
| Git | 2.43.0 | `git --version` |
| Python do sistema | 3.13.18 | `python3 --version` |
| Python do projeto | 3.12.3 | `uv run --locked python --version` |
| SQLite usado pelo Python do projeto | 3.45.1 | `sqlite3.sqlite_version` |
| uv | 0.11.32 | `uv --version` |
| Node / npm | 22.24.0 / 10.9.9 (o projeto não os usa) | `--version` |
| GitHub CLI | 2.89.0 | `gh --version` |
| Claude Code | 2.1.358 | `claude --version` |
| Codex, OpenCode, Ollama | não encontrados | `command -v` |

### 2.1 Nova coleta no contêiner do executor, 26/12/2026 00:47 UTC
Outra sessão, só comandos de leitura. A tabela acima, de 25/12, não foi alterada.

| Campo | Valor | Fonte |
| --- | --- | --- |
| Sistema | Ubuntu 24.04.5 LTS | `/etc/os-release` |
| Kernel e arquitetura | Linux 6.18.44-fc-v5705, x86_64 | `uname -srm` |
| Processador | Intel Xeon Processor @ 2.10GHz (nome exposto pela virtualização KVM) | `/proc/cpuinfo`, `lscpu` |
| Núcleos | 4, um thread por núcleo | `lscpu` |
| Memória RAM | 16473148 kB (15,7 GiB); sem swap | `/proc/meminfo` |
| GPU | nenhuma exposta (`nvidia-smi` ausente, sem `/dev/nvidia*` e `/dev/dri`) | `command -v`, `ls` |
| Disco do repositório | 252 GB totais, 9,0 GB usados, 60 GB livres; a sessão tem cota própria | `df -h` |
| Git | 2.43.0 | `git --version` |
| Python do sistema | 3.13.18 | `python3 --version` |
| Python do projeto | 3.12.3 | `uv run --locked python --version` |
| SQLite usado pelo Python do projeto | 3.45.1 | `sqlite3.sqlite_version` |
| uv | 0.11.32 | `uv --version` |
| Node / npm | 22.24.0 / 10.9.9 (o projeto não os usa) | `--version` |
| GitHub CLI | 2.89.0 | `gh --version` |
| Claude Code | 2.1.358 | `claude --version` |
| Codex, OpenCode, Ollama | não encontrados | `command -v` |

## 3. Runner Windows hospedado, execução 51863875306
[Execução](https://github.com/OsvaldoSantana/evo-lab/actions/runs/51863875306) de 25/12/2026, 23:24 a 23:27 UTC, sobre `b6c6b1f`. Log lido em 26/12/2026; as linhas usadas estão em `evidence/gates/D00-D01/correcao-011/runner-windows.txt`.

| Campo | Valor registrado no log |
| --- | --- |
| Sistema | Microsoft Windows Server 2025 Datacenter, 10.0.26100 |
| Arquitetura | X64 |
| Rótulo pedido / imagem | `windows-2025` / `windows-2025-vs2026`, versão 20261213.340.1 |
| Versão do runner | 2.338.2 |
| Python | 3.12.13 (64 bits) |
| SQLite | 3.53.1 |
| Git | 2.56.1.windows.2 |
| uv | 0.11.32 |
| CPU, RAM, disco, GPU | **o log não registra** |

CPU e RAM, **declarado pela documentação oficial, não medido** ([GitHub-hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners), consulta em 26/12/2026), para o runner padrão `windows-2025` x64:

| Visibilidade do repositório | CPU | RAM | SSD |
| --- | --- | --- | --- |
| público | 4 | 16 GB | 14 GB |
| privado | 2 | 8 GB | 14 GB |

O log não registra a visibilidade na hora da execução. O repositório estava privado às 22:28 UTC e público às 23:41 UTC (`ambientes.md`, seção 4), e o comentário do workflow enviado às 23:24 UTC diz que o log é público. Por essa inferência vale a linha "público". GPU: N/D.

## 4. Ambiente do auditor externo
**N/D** para sistema, CPU, RAM, GPU, disco e versões. Motivo: nenhum arquivo versionado descreve o ambiente; a issue #3 registra a revisão "GPT/Codex" sem ambiente. Quem pode informar: o gestor ou quem operou o auditor.
