# Etapa 1 — resultados no SHA 40294089d00da3f637d8e13e270870109036c2ec
Clone limpo, Linux, Python 3.12, 26/12/2026 (UTC). Execução do autor; não é verificação independente.

| Gate | Resultado |
| --- | --- |
| `verify.py --profile release` | exit 0: 170 testes, 30.858 subtestes, cobertura de ramos do kernel 100%, mutações selecionadas detectadas |
| `verify_g01.py` | exit 0: árvore limpa, protegidos intactos, 59 testes e 484 subtestes, 30/30 mutações de controle, 14 casos de estresse com 10 processos mortos |
| `scan_g01.py` | exit 0: 16 pacotes travados sem achado; árvore 163 arquivos e histórico 198, 0 ocorrências sem regra |

Comandos e códigos: `commands.txt`. Defeitos antes e depois: `antes-depois.txt`. Testes na base: `vermelho-na-base.txt`. Prova de JZ-01: `mutation_proof.txt` (script em `mutation_proof.sh.txt`). Os JUnit e logs completos não foram versionados (contêm nome de máquina e caminhos do ambiente); os comandos os regeneram.
