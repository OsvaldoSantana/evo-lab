# EVO — Observatório de Sociedades Artificiais
R01-pre: fundação P0 executável. Mundo determinístico de logística, quatro agentes roteirizados, ações tipadas, testes independentes, replay de JSON e ledger SQLite. **Sem LLM**, sem publicação, rede ou ferramentas externas para agentes.

## Estado
Em 26/12/2026: o PR #28 (documentos e contratos de D00/D01) está integrado em `ba3c6bf`, com revisão independente feita. **D00, D01 e G01 em HOLD** (issues #3, #4 e #10); integrar não homologa. Detalhes em `STATUS.md`.

## Executar
Python 3.12 e uv. No diretório do projeto:

```sh
uv sync --locked
uv run --locked python scripts/verify.py --profile release
```
Para executar o cenário de exemplo (escolha arquivos e identificador novos):

```sh
# Linux/macOS:
PYTHONPATH=src uv run --locked python -m evo demo --seed 42 --output exemplo.json --database exemplo.db --run-id exemplo01
PYTHONPATH=src uv run --locked python -m evo ledger-check exemplo.db exemplo01 exemplo.json
```
PowerShell: `$env:PYTHONPATH='src'` antes dos comandos `uv run --locked python -m evo ...` (mesmos argumentos, omitir prefixo PYTHONPATH). O CLI impede sobrescrever export e reutilizar run_id. O arquivo de export registra seed, decisões e razão de parada. Banco armazena transações, seq e estado; a verificação do manifesto completo usa o JSON junto do banco.

## Pausar e retomar (candidato G01)
Uma execução controlada fica no SQLite e pode ser pausada por outro terminal. A resposta de `pause` só sai depois de a pausa estar gravada; a partir daí nada avança até `resume`.

```sh
# Terminal A: cria e executa; --step espera um Enter antes de cada oportunidade
PYTHONPATH=src uv run --locked python -m evo control start lab.db exp01 --seed 42 --step
# Terminal B:
PYTHONPATH=src uv run --locked python -m evo control pause lab.db exp01
PYTHONPATH=src uv run --locked python -m evo control status lab.db exp01
PYTHONPATH=src uv run --locked python -m evo control resume lab.db exp01
PYTHONPATH=src uv run --locked python -m evo control export lab.db exp01 exp01.json
```
`cancel` encerra em definitivo. Só uma execução final (`complete`, `limit`, `cancelled`) pode ser exportada. Se o processo do runner morrer, a execução continua `running`: use `pause` e depois `resume`. Regras completas: `contracts/CONTROL_G01.md`; gate complementar: `uv run --locked python scripts/verify_g01.py`.

### Export vinculado ao plano e ao limite
O export simples (v1) não carrega os planos nem o limite de rodadas: sozinho, **não prova nenhum dos dois**. Para evidência, use o formato vinculado e guarde o `manifest_hash` fora do banco, por exemplo anotando a saída de `status` logo após o `start`.

```sh
PYTHONPATH=src uv run --locked python -m evo control export lab.db exp01 exp01-vinculado.json --with-manifest
PYTHONPATH=src uv run --locked python -m evo control check-export exp01-vinculado.json --expect-manifest <manifest_hash guardado>
```
`check-export` só lê o arquivo. Sem `--expect-manifest` ele confere a coerência interna, que um arquivo alterado e recalculado por inteiro também satisfaz. O hash não cobre o ponto de parada: um prefixo cancelado mais curto, ou uma continuação dos mesmos planos, passa mesmo com o hash correto. Detalhes: `contracts/CONTROL_G01.md` §6.1 e §6.2, `docs/adr/ADR-002-export-vinculado.md`.

### Windows nativo
`scripts/verify_windows.py` roda a suíte e os ensaios de processo em Windows nativo com Python 3.12, e recusa qualquer outro ambiente. Passou em `b6c6b1f` num runner Windows Server 2025 ([execução 51863875306](https://github.com/OsvaldoSantana/evo-lab/actions/runs/51863875306): 164 testes, 0 pulado, 0 falha, ensaios em PASS). Isso **não** prova Windows 11, PC físico, Ctrl-C de console nem o perfil release, que não roda em Windows:

```powershell
uv run --locked python scripts/verify_windows.py --output evidence/windows
```

### Medições complementares
```sh
# Linux: mutation score em cópia descartável (mutmut não entra no uv.lock)
# Execução longa: ao sair com código 3, repita o mesmo comando para continuar
uv run --locked --with mutmut==3.10.0 python scripts/measure_mutation.py --output <pasta> --work <pasta-descartável>
# Dependências (consulta base externa com nomes e versões) e segredos (árvore e histórico)
uv run --locked python scripts/scan_g01.py --output <pasta>
# Desempenho contra a base, na mesma máquina
uv run --locked python scripts/bench_g01.py --output <pasta>
```

## Contratos, matriz e documentos de desenvolvimento
- Contratos em prosa: `contracts/P0.md`, `contracts/RUNNER.md`, `contracts/CONTROL_G01.md`. O motor e a prosa são a autoridade.
- JSON Schema v1 em `contracts/schemas/v1/`, com exemplos válidos e inválidos em `contracts/examples/`; o que cada um cobre está em `docs/adr/ADR-003-baseline-contratos.md`.
- Matriz requisito, teste e evidência: `docs/traceability.csv`.
- Inventário, ambientes, dependências, ferramentas e decisões: `docs/development/`.
- O repositório é público, sem licença de código aberto. Antes de publicar algo nele: `docs/development/repositorio-publico.md`.
- Descrição do modelo no protocolo ODD (versão 0, só o P0): `docs/odd.md`. Pacotes entregues: `CHANGELOG.md`.

Os schemas não entram em `verify.py`; confira-os à parte (`jsonschema` não é dependência do projeto):

```sh
uv run --locked --with jsonschema==4.26.0 python scripts/check_schemas.py
```

## Qualidade
`contracts/P0.md`, `contracts/RUNNER.md`, `AGENTS.md`, `docs/sources.md`. O QA independente usa oráculo separado, 200 sequências × 30 passos no perfil integration, 1.000 × 30 no release, Hypothesis stateful, testes transacionais e 12 mutações críticas manuais descartáveis. Os gates não calculam mutation score; a medição ampla é feita à parte por `scripts/measure_mutation.py` e registrada por SHA em `evidence/gates/G01/`. A comparação em processos com PYTHONHASHSEED diferente deve gerar export idêntico. A última evidência ficará em `evidence/`.

## Limites
O P0 não demonstra emergência, inteligência coletiva ou transferência. Não há LLM, memória, comunicação, interface gráfica ou experimentos com populações reais. `demo` oferece parada por limite/cancelamento programado; pausa, retomada e cancelamento pelo operador existem em `control`, com homologação de G01 pendente. SQLite local verifica integridade por replay; hashes não autenticam alterações coerentes de todo o histórico. Em Windows há só a execução citada acima (Windows Server 2025). A concorrência entre processos foi ensaiada em Linux, pelo gate G01, e os ensaios de processo também rodaram naquela execução. G01 em HOLD (issue #10). O ledger revalida histórico em cada append; adequado ao pequeno P0, custo acumulado quadrático ainda não otimizado.
