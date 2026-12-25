# Diretórios, permissões, isolamento, GitHub e CI (D00, PD-001 §14)
Situação observada em 25/12/2026. Este documento descreve; nenhuma configuração foi alterada.

## 1. Diretórios
| Caminho | Conteúdo | Quem escreve |
| --- | --- | --- |
| `src/evo/` | motor, scheduler, ledger, controle do operador | implementador, com revisão |
| `contracts/` | contratos em prosa, `schemas/`, `examples/` | dono do contrato; mudança exige ADR |
| `fixtures/`, `tests/` | cenário P0, oráculo e suítes | QA; oráculo independente do motor |
| `scripts/` | gates e medições | implementador de ferramentas |
| `docs/`, `.github/` | ADRs, desenvolvimento, matriz, templates | autor da tarefa |
| `evidence/` | saídas de gates por SHA | quem executou; evidência gravada não é editada |
| fora do Git (`.gitignore`) | `.venv/`, `runs/`, `work/`, `*.db`, caches | execução local |

Cada tarefa declara no cartão os arquivos que pode escrever. Uma branch tem um responsável.

## 2. Permissões
| Papel | Pode | Não pode |
| --- | --- | --- |
| Executor (IA) | ler o repositório, escrever no escopo do cartão, commitar, publicar a branch designada, abrir PR em rascunho | integrar, push na `main`, force push, mudar proteção, acesso, visibilidade ou segredos, gastar |
| Revisor (outra sessão) | ler, executar gates em clone limpo, registrar achados | aprovar o próprio trabalho |
| Gestor / operador | prioridades, liberação de missão, merge, homologação | — |

As restrições de papel são **regra de processo**. A plataforma GitHub deste repositório não as impõe (seção 4).

## 3. Isolamento entre engenharia e população simulada
São dois sistemas (PD-001 §01).

- **Equipe de engenharia:** ferramentas de IA com acesso ao repositório, a shell no ambiente de execução e à rede permitida pelo ambiente.
- **População simulada:** hoje são planos JSON fixos. Não há processo, modelo, prompt, ferramenta, rede ou credencial do lado dos participantes; eles só propõem ações de um conjunto fechado, validadas por `domain.step`.

O isolamento atual é **de arquitetura**, não de sistema operacional: o processo do simulador tem os direitos do usuário que o executa, e o ledger grava arquivos no caminho escolhido pelo operador. `tests/test_control.py::Boundaries::test_imports_stay_local` limita os imports de `src/evo/` a uma lista da biblioteca padrão e impede o domínio de importar o resto do pacote. Isso não é sandbox. Um decisor com modelo (EVO-02) exigirá controles próprios e os ensaios AT-07, AT-08 e AT-15, não executados.

## 4. Plano do GitHub e proteção da `main`
Consultas de 25/12/2026, 22:28 UTC:

| Consulta | Resposta real |
| --- | --- |
| `GET /repos/{repo}` | `private: true`, `default_branch: main`, `allow_auto_merge: false` |
| `GET /repos/{repo}/branches/main/protection` | HTTP 403: `Upgrade to GitHub Pro or make this repository public to enable this feature.` |
| `GET /repos/{repo}/rulesets` | HTTP 403, mesma mensagem |
| `GET /repos/{repo}/branches/main` | `protected: false`, checks `off` |
| `GET /repos/{repo}/actions/workflows` | `total_count: 0` |
| `GET /repos/{repo}/actions/permissions` e `/runners` | HTTP 403 do proxy do ambiente: **N/D** |
| Nome do plano da conta | **N/D**: a API não o expôs a esta sessão |

A `main` **não tem proteção técnica**. A mensagem do GitHub indica que o plano atual não a oferece a repositório privado. O processo substituto é o do PD-001 §10.1: PR, revisão por outra sessão, gates em clone limpo e merge só pelo integrador.

## 5. CI sem gasto
- Não há workflow no repositório. A evidência de gate é local, em clone limpo, com SHA, comandos e códigos de saída.
- CI hospedada só depois de conferir cota e travas de custo (PD-001 §03.4); o trabalho está na issue #24.
- Não tornar o repositório público para obter CI ou proteção.
- Não usar runner próprio com acesso a contas pessoais, corporativas ou serviços reais.
- Nenhuma API paga, compra ou recarga sem autorização.
