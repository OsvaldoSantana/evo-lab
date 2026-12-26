# ADR-006 — Limite único de aninhamento
Estado: **proposto**; sem revisão independente. Contrato: `contracts/CONTROL_G01.md` revisão 6, §10. Responde ao achado QA009-01 do parecer independente do 009-A.

## Contexto
O limite era o da pilha do Python, gasto de forma diferente por cada comando. Profundidade máxima aceita em `9af46a2` (listas aninhadas dentro de `v`; a ação tem um contêiner a mais), Linux, Python 3.12.3:

| Comando | Ação executada | Ação do plano nunca usada |
| --- | --- | --- |
| `demo`, `--output`, `--database` | 496 | 990 |
| `control start` | 493 | 982 |
| `control pause`, `resume`, `cancel`, `export` | 493 | — |
| `control status`, `check-export` | 494 | — |
| `replay`, `ledger-check` | 990 | — |

Entre 494 e 496, `demo --database` gravava uma execução que os comandos de operação depois recusavam. `control start` acima do que conseguia executar deixava a execução em `running`. Reprodução: `evidence/gates/correcao-015/compare_depths.py`.

## Decisão
1. Uma ação proposta tem no máximo 1.000 contêineres aninhados, contando ela mesma. A regra é do contrato e é conferida antes de gravar.
2. Para o limite não depender da pilha, nada que percorre o conteúdo de uma ação recorre em Python: validação, cópia da proposta e texto indentado são iterativos (`src/evo/jsontree.py`). O JSON compacto e a leitura continuam com o módulo `json`, cujo limite em C é próprio e maior que 1.004 em todo Python 3.12 (1.500 em 3.12.0 e 3.12.1, 3.000 no Windows, 10.000 no Linux nas versões atuais; aqui só foi exercitado o 3.12.3 no Linux).
3. O mesmo limite vale em cada documento que carrega uma ação, somada a sua margem: evento +1, planos +2, documento v1 +3, registro selado e export vinculado +4.

Por que 1.000: é maior que tudo o que alguma versão aceitou (990 listas, 991 contêineres), porque cada nível gastava ao menos um dos 1.000 frames do Python; e cabe no limite em C de todo Python 3.12.

## Alternativas rejeitadas
- Aumentar a recursão só no `demo`: os comandos de operação continuariam recusando o que ele grava.
- Aumentar a recursão em toda a CLI: não protege quem usa a biblioteca, e o limite continuaria a depender do chamador.
- Reduzir o limite para 493: passaria a recusar entradas que `replay`, `ledger-check` e planos não usados aceitam hoje.

## Consequências
- Nada que `9af46a2` aceitava passa a ser recusado; a saída e os arquivos são os mesmos.
- Execuções paradas em `running` por `start` acima do executável voltam a ser operáveis (§10).
- Um documento com mais de 1.000 níveis fora de uma ação é recusado com a mesma mensagem, onde antes era `invalid canonical JSON`; já era recusado.
- Uma ação no limite ocupa cerca de 2 MB num export indentado, como já ocorreria com `json.dumps` se ele chegasse até lá.
- O número 004 de ADR está reservado por outra frente.

## Rollback
Reverter o código devolve o limite anterior. O código antigo recusa operar execuções com ação acima de cerca de 490 níveis: antes, concluir ou cancelar e exportar. Não há migração de dados.
