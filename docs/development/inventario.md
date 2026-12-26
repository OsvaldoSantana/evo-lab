# Inventário de equipamentos e versões (D00, PD-001 §14)
Coleta: 25/12/2026. Sem nome de computador, usuário, número de série ou rede. Nada foi estimado.

## 1. PC do operador
Todos os campos ficam **N/D**. Motivo: titular sem PC Windows disponível em 25/12/2026.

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
