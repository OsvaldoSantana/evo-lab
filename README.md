# EVO — Observatório de Sociedades Artificiais
R01-pre: fundação P0 executável. Mundo determinístico de logística, quatro agentes roteirizados, ações tipadas, testes independentes, replay de JSON e ledger SQLite. **Sem LLM**, sem publicação, rede ou ferramentas externas para agentes.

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

## Qualidade
`contracts/P0.md`, `contracts/RUNNER.md`, `AGENTS.md`, `docs/sources.md`. O QA independente usa oráculo separado, 200 sequências × 30 passos no perfil integration, 1.000 × 30 no release, Hypothesis stateful, testes transacionais e 12 mutações críticas manuais descartáveis. Não é uma avaliação abrangente de mutation score. A comparação em processos com PYTHONHASHSEED diferente deve gerar export idêntico. A última evidência ficará em `evidence/`.

## Limites
O P0 não demonstra emergência, inteligência coletiva ou transferência. Não há LLM, memória, comunicação, interface gráfica ou experimentos com populações reais. O scheduler oferece parada por limite/cancelamento programado; pausa/retomada ao vivo não está implementada. SQLite local verifica integridade por replay; hashes não autenticam alterações coerentes de todo o histórico. Validação em Windows real e concorrência multiprocesso não realizadas. O ledger revalida histórico em cada append; adequado ao pequeno P0, custo acumulado quadrático ainda não otimizado.
