# H1 — revisão independente do contrato
Objeto: `28a2f42`. Revisor: subagente em contexto separado, somente leitura no repositório, da mesma família de modelo do autor (não é provedor distinto). Veredito: **APROVADO COM CONDIÇÕES**. Resumo do autor a partir do parecer.

| ID | Sev. | Achado | Tratamento |
| --- | --- | --- | --- |
| H1-01 | alta, bloqueia | `COMMIT` também recebe BUSY; com timeout zero, `status` ou `pause` derruba o runner (6/6 no protótipo do revisor) | §3: prazo único em abertura, leitura e COMMIT; ensaio de `status` em laço |
| H1-02 | alta, bloqueia | `status` e `epoch` sem testemunha: um campo editado reabre terminal | §1: `control_hash` sobre o registro inteiro |
| H1-03 | alta, bloqueia | `start` em duas transações deixaria execução órfã | §2: transação única; SIGKILL no meio |
| H1-04 | média | `1 == True` em Python esconde adulteração | §5: comparação canônica |
| H1-05 | média | comando recusado criaria arquivo ou alteraria banco v1 | §5: só `start` faz DDL |
| H1-06 | média | pausa contra runner livre com corrida no teste | matriz C01: schedule longo |
| H1-07 | média | SIGKILL sem spill não exercita hot journal | matriz C04: variante com spill |
| H1-08 | média | linha de evento impressa após confirmação | §3: `position` é a autoridade |
| H1-09 | média | formatos e códigos de saída indefinidos | §7 |
| H1-10 | baixa | `IS NOT` no trigger, NOT NULL, tipo da exceção | §1, §3 |
| H1-11 | baixa | afinidade INTEGER mascara teste de tipos | matriz C06 |
| H1-12 | baixa | igualdade é estrutural, não em bytes | §6 |
| H1-13 | baixa | ensaios ausentes | matriz |
| H1-14 | baixa | `state_hash` no controle é redundante | removido |

H1-02 foi dedução a partir do texto; os demais achados altos e os de lock, trigger, tipos e SIGKILL foram reproduzidos em protótipo do revisor.

## Reconferência (`42d11b4`)
Veredito: **LIBERA A IMPLEMENTAÇÃO** (vale para o contrato, não para o código). H1-01…14 fechados. Protocolo emendado no protótipo do revisor: 12/12 pausas confirmadas com runner livre e leitor em laço, espera máxima 57 ms naquela máquina (não é garantia).

| ID | Sev. | Ressalva | Tratamento |
| --- | --- | --- | --- |
| N1 | baixa | `control_hash`: objetos ou texto? | §1: objetos decodificados |
| N2 | baixa | `stopped` e `superseded` simultâneos | §7: `epoch` prevalece |
| N3 | baixa | teste longo caro se a pausa falhar | prazo e encerramento do processo no teste |
| N4 | baixa | apagar a linha de `controls` desprotege a execução | §5: limite declarado |

Não verificado pelo revisor: suíte e gate release, WAL, outras plataformas, disco cheio, vários operadores simultâneos, históricos acima de 1.000 eventos, textos de MD-001 e PIT-001, implementação (inexistente à época).
