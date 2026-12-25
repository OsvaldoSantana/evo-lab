# ADR-001 — Controle do operador por estado transacional no ledger
Estado: proposto; revisado no H1 (aprovado com condições, emendas incorporadas); homologação do integrador pendente. Base: `17a2fa4`. Contrato: `contracts/CONTROL_G01.md`.

## Contexto
`run_scripted` executa em memória e só depois a CLI persiste; `stop_after` é cancelamento programado. O ledger não guarda seed, plano nem limite. Não há como outro processo pausar, nem como retomar sem repetir ou inventar oportunidades.

## Decisão
1. O prefixo validado no ledger é a fonte de verdade; não há arquivo de checkpoint nem estado de RNG salvo (o schedule é recalculado da seed).
2. Uma tabela aditiva `controls`, no mesmo SQLite, guarda manifesto imutável, estado, `epoch`, posição e um hash do registro inteiro.
3. Pausa em uma fase: o comando grava `paused` diretamente, e cada oportunidade relê o estado na própria transação. O lock de escrita do SQLite é a fronteira estável.
4. `epoch` impede que runner antigo continue após uma retomada.

## Alternativas rejeitadas
- **Pedido + confirmação pelo runner:** dois estados a mais, e a pausa nunca seria confirmada se o runner tivesse morrido.
- **Sinais, sockets ou flag em memória:** dependem de plataforma e não são atômicos com o evento.
- **Checkpoint em JSON separado:** duas fontes de verdade sem atomicidade comum.
- **Campos novos no evento P0 ou em `runs`:** violaria o contrato aceito.
- **Lease/PID/heartbeat:** traria relógio de parede para a decisão; o fencing por `epoch` basta.

## Consequências
- Em `ledger.py` e `scheduler.py`, apenas extração de helpers internos, sem mudança de comportamento; testes existentes intactos. `domain.py`, oráculo, fixtures e contratos v1 não mudam.
- Cada oportunidade revalida o histórico (custo quadrático já existente) e o lock fica retido nesse tempo; a pausa espera no máximo a oportunidade em andamento mais a disputa pelo lock.
- Rollback: reverter os commits. Bancos continuam legíveis pelo código v1 (ensaiado em `evidence/gates/G01/51a4a90/cli-and-rollback.log`); `DROP TRIGGER controls_guard` é necessário apenas para anexar, com o código v1, eventos a uma execução controlada.
