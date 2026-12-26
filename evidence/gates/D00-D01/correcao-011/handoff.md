# Handoff — EVO-PROMPT-011, fechamento documental de D00 e D01, 26/12/2026
Autor: um único executor de IA. **Nada aqui está aprovado**: os status são declarações do autor, a revisar por outra sessão. Esta missão não aceita D00 nem D01.

## SHAs
| O quê | SHA |
| --- | --- |
| Base (`main` no início e na publicação; não avançou) | `ba3c6bfee2cb2727e68be0d7241511eae2e0c0ee` |
| Conteúdo verificado | `36b5cd2926383bf68b68c4f4023210ad6e2cc960` |
| SHA final | o HEAD da branch `claude/d00-fechamento` (acrescenta só este handoff e `commands.txt`); o resultado dos gates nele está no corpo do PR |

O PR #29 não foi tocado: nenhum arquivo dele está nesta branch.

## Itens
| Item | Entrega | Status | Ressalva |
| --- | --- | --- | --- |
| 1 | `docs/development/modelos.md` | **BLOQUEADO** (identificador de modelo) | versão e local do Claude Code registrados; identificador "a registrar pelo gestor na issue #3". Codex, OpenCode e Ollama: N/D com motivo |
| 2 | Licenças em `docs/development/dependencias.md` §4 | PASS | não é revisão jurídica; componentes embutidos e pacotes de distribuição não levantados |
| 3a | `inventario.md` §2.1, contêiner do executor | PASS | coleta de 25/12 preservada |
| 3b | `inventario.md` §3, runner Windows | PASS | CPU, RAM e SSD só declarados pela documentação; a visibilidade na hora da execução é inferida (abaixo) |
| 3c | `inventario.md` §4, auditor externo | PASS (N/D) | nenhum arquivo versionado descreve o ambiente |
| 4 | `inventario.md` §1 | PASS | campos N/D mantidos; nenhum caso escolhido. O parágrafo "Consequência", abaixo da tabela, não foi alterado |
| 5 | Linha "Estado" do ADR-003 | PASS | o fato está nos corpos e comentários das issues #3 e #4; o PR #28 não tem review nem comentário registrado no GitHub |
| 6 | `STATUS.md`, `PLANS.md`, `README.md` | PASS | entradas antigas mantidas e marcadas como históricas; o README ganhou a seção "Estado" |
| 7 | Lista "adiado" | PASS | abaixo |

## Comandos e exit codes
Ver `commands.txt`. No SHA de conteúdo, em clone limpo só desta branch: `uv sync --locked`, release (171 testes, 31.016 subtestes, cobertura de ramos 100%), G01, `check_schemas.py` (0 falhas) e `scan_g01.py` (dependências e segredos PASS), todos exit 0. `git diff --name-only ba3c6bf...HEAD`: os sete documentos do escopo e a pasta `correcao-011/`. As saídas completas ficaram fora do repositório.

## Para o revisor conferir
- **Visibilidade no runner.** O log não a registra. A documentação oficial dá 4 CPU e 16 GB para repositório público e 2 CPU e 8 GB para privado; o texto mostra as duas linhas e diz por que aplica a primeira.
- **Data de abertura do repositório.** A API de eventos mostra um `PublicEvent` em 23/12/2026 21:33 UTC, e os documentos dizem "público desde 25/12/2026", com o repositório privado às 22:28 de 25/12. Isso pode ser uma abertura anterior seguida de fechamento; não foi apurado. `repositorio-publico.md` e `ambientes.md` estão fora do escopo.
- **Registro "GPT/Codex".** Vem do corpo da issue #3, que não é arquivo versionado e pode ser editado.
- **Extrato do log.** `runner-windows.txt` guarda só linhas de versão e plataforma; o log no GitHub expira conforme a retenção do repositório.

## Adiado
- `CHANGELOG.md`: frases velhas e entrada desta missão (depois do merge do PR #29).
- `docs/traceability.csv`: MD-11 (JZ-05) e as observações "revisão independente pendente" (hoje LIM-01, LIM-11 e MD-28), depois do merge do PR #29.
- `docs/development/decisao-d00-d01.md`: ainda diz que falta revisão independente. Fora do escopo desta missão.
- Data de abertura do repositório, se o gestor quiser apurar.

## Textos para o computador pessoal (não aplicados)
O gestor libera um deles por adendo.

**Caso A, só nuvem.** Seção 1: "**Computador pessoal: fora do equipamento do projeto**, por decisão do titular registrada em [data] na issue #3 (PD-001 §03.4: cloud de desenvolvimento separada). O equipamento do projeto é o das seções seguintes. Se uma máquina local for designada, por exemplo para o D08, o inventário dela é pré-requisito para instalar ou executar nela."

**Caso B, há um computador.** Seção 1: "**Computador pessoal: parte do equipamento do projeto**, por decisão do titular registrada em [data] na issue #3. Capacidade: **PENDENTE**. D00 permanece em HOLD até o inventário." A tabela de campos fica. A coleta usa só comandos de leitura, sem nome de máquina, usuário, número de série ou rede.

## Limites
- Nada foi executado em computador pessoal, em Windows ou em CI hospedada nesta missão; o log do runner é de 25/12.
- Licenças: lidas as declarações dos projetos nas tags indicadas; o binário instalado pela distribuição ou pela imagem pode trazer alterações e componentes próprios.
- Sem mutação ampla nem benchmark: nenhum código mudou.
