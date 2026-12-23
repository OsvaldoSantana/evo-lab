# Revisão independente e não conformidades D05
- NC-001 (alta): comparação Python permitia bool/int/float equivalentes em snapshot/result. Reproduzido pelo revisor; corrigido com validação de estado e comparação JSON canônica. Reteste independente: score bool, accepted int, coordenada float rejeitados.
- NC-002 (média): replay aceitava NaN em proposta inválida enquanto execução rejeitava NaN. Corrigido com schema JSON estrito e validação canônica. Reteste rejeitou NaN e tuple.
- 150 seeds (-50..99), oito limites, roundtrip JSON e quatro subprocessos demo/replay verificados na revisão. Testes automatizados adicionados ao candidato.
- Revisão D06: bloqueio após conclusão e reinserção física inversa de eventos foram adicionados. Persistência usa ORDER BY seq; queda simulada entre INSERT e UPDATE retorna estado anterior. 12 testes do ledger e 18 subtestes confirmados pelo autor; suíte será repetida pelo integrador.
- Limite: hash de estado não autentica alterações consistentes do histórico; não alegar prova de autenticidade, concorrência multiprocesso ou pausa ao vivo.
