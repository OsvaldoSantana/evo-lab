# Diretórios, permissões, isolamento, GitHub e CI (D00, PD-001 §14)
Situação observada em 25/12/2026; seções 4 e 5 refeitas no mesmo dia, depois da mudança de visibilidade. Este documento descreve; nenhuma configuração foi alterada.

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

## 4. Visibilidade, proteção da `main` e rulesets
O repositório é **público desde 25/12/2026 por decisão do titular**, **sem licença de código aberto**: ler o código não dá permissão de reuso. Regras para escrever nele: `docs/development/repositorio-publico.md`.

Consultas de leitura em 25/12/2026, 23:41 UTC (nada foi alterado):

| Consulta | Resposta real |
| --- | --- |
| `GET /repos/{repo}` | `private: false`, `visibility: public`, `default_branch: main`, `allow_auto_merge: false`, `license: null` |
| `GET /repos/{repo}/branches/main/protection` | HTTP 404: `Branch not protected` |
| `GET /repos/{repo}/rulesets` | HTTP 200: `[]` (nenhum ruleset) |
| `GET /repos/{repo}/rules/branches/main` | HTTP 200: `[]` |
| `GET /repos/{repo}/branches/main` | `protected: false`, checks `off` |
| `GET /repos/{repo}/actions/workflows` | `total_count: 1`: `windows-g01`, ativo |
| `GET /repos/{repo}/actions/runs` | `total_count: 1`: `windows-g01`, `push` em `ops/windows-g01` (`d3e445d`), 23:24 UTC, `completed/success` |
| `GET /repos/{repo}/actions/permissions` e `/runners` | HTTP 403 do proxy do ambiente: **N/D** |
| Nome do plano da conta | **N/D**: a API não o expôs a esta sessão |

A `main` **continua sem proteção técnica**: não há proteção de branch nem ruleset. A consulta anterior, às 22:28 UTC com o repositório ainda privado, recebia HTTP 403 (recurso indisponível no plano); agora o recurso responde e não está configurado. Configurá-lo é decisão do titular. O processo substituto é o do PD-001 §10.1: PR, revisão por outra sessão, gates em clone limpo e merge só pelo integrador.

## 5. CI sem gasto
- `main` e as branches de trabalho D00/D01 não têm arquivo de workflow. O único registrado está na branch `ops/windows-g01` e só dispara por push nela. O autor desta seção leu o arquivo e o log da [execução 51863875306](https://github.com/OsvaldoSantana/evo-lab/actions/runs/51863875306): `verify_windows.py` sobre `b6c6b1f` em Windows Server 2025, 164 testes, 0 pulado, 0 falha, ensaios em PASS. Não prova Windows 11, PC físico, Ctrl-C de console nem o perfil release em Windows. Log e artefatos ficam no GitHub, não no repositório.
- A evidência de gate continua local, em clone limpo, com SHA, comandos e códigos de saída.
- Runner padrão hospedado não é cobrado em repositório público, mas **isso não autoriza disparar CI**. Criar, alterar ou disparar workflow exige autorização do gestor na missão (PD-001 §03.4; issue #24).
- Em repositório público o log de execução também é público: a política de `repositorio-publico.md` vale para ele.
- Não usar runner próprio: num repositório público, código de um pull request de terceiro pode acabar executado nele.
- Nenhuma API paga, compra ou recarga sem autorização. A visibilidade do repositório é decisão do titular; o executor não a altera.
