# EVO — regras do projeto
- Escopo: simulação local benigno, determinista; população sem shell, rede, credenciais, executor de conteúdo nem capacidade de alterar regras.
- Leia contrato, cartão e aceites relevantes. Nunca altere contrato, oráculo, gates ou requisitos para obter testes verdes. Mudança de contrato exige ADR e revisão independente.
- Domínio não depende de persistência, IO, relógio, modelo ou UI. Ações do jogo são dados, validadas por regra externa.
- Use branch/worktree isolado quando disponível; preserve edições alheias e não publique, force push ou altere faturamento. Nenhuma compra/API paga.
- Teste positivo, negativo, propriedades e referência independente; rode `python scripts/verify.py`; registre comandos, evidência, SHA e o que não verificou. Não homologar a própria mudança. Sem resultado inventado.
- Edição pequena, tipada, rastreável. Escale bloqueio material; prossiga com trabalho independente autorizado.
- O repositório é público: antes de commit, PR, issue ou log, cumpra `docs/development/repositorio-publico.md`.
