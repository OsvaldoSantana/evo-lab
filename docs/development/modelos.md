# Ferramentas e modelos disponíveis para comparação (D00, PD-001 §14 e §03.3)
Levantamentos de 25/12/2026 e 26/12/2026. Nada foi comprado, recarregado ou baixado. Nenhum benchmark foi executado. O computador pessoal está PENDENTE de decisão (`inventario.md`, seção 1); nada foi observado nele.

## Ferramentas de IA do projeto
| Ferramenta | Versão | Identificador de modelo | Onde roda | Fonte e data | O que falta e quem informa |
| --- | --- | --- | --- | --- | --- |
| Claude Code (executor) | 2.1.358 | a registrar pelo gestor na issue #3 (nota 1) | contêiner Linux de sessão em nuvem | `claude --version` no contêiner, 25/12 e 26/12/2026 | identificador: gestor |
| Codex (auditor externo) | N/D: nenhum arquivo versionado a registra e não há `codex` no contêiner do executor | N/D, mesmo motivo | N/D | a issue #3 (corpo, consultada em 26/12/2026) registra uma revisão "GPT/Codex" no PR #28 em 25/12, sem versão, modelo ou ambiente | gestor ou quem operou o auditor |
| OpenCode | N/D: não encontrado; nenhum uso registrado | N/D | não encontrado no contêiner do executor | `command -v`, 25/12 e 26/12/2026; `evidence/gates/ACCEPTANCE_R01_PRE.md` (23/12: não disponível) | gestor, se for usado em outro ambiente |
| Ollama e modelos locais | N/D: não encontrado; nenhum modelo local | N/D | não encontrado no contêiner do executor; nenhuma GPU exposta | `command -v`, 25/12 e 26/12/2026 | gestor, se for usado em outro ambiente |

Os modelos hospedados do Claude Code são acessados pela assinatura existente. Modelos de participante da simulação: nenhum (o P0 não usa modelo).

1. **BLOQUEADO.** A plataforma de execução não permite gravar identificador de modelo em arquivo publicado no repositório. A regra não foi contornada. O executor informa o identificador ao gestor na conversa da missão.

PIT-001 e PD-001 pedem revisão cruzada. Há o registro de revisão "GPT/Codex" citado acima; o repositório não permite verificar qual modelo a fez.

## Antes de comparar
O PD-001 §03.3 pede três tarefas equivalentes sobre o mesmo commit limpo, com aceitação independente. Isso não foi feito. Modelo de participante (EVO-02) exige benchmark próprio de 20 chamadas e não se escolhe pelo desempenho como programador.
