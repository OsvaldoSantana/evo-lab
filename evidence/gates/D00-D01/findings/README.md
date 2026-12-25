# Achados de EVO-PROMPT-003 (SHA b6c6b1f)
Registrados, **não corrigidos**: o código e os testes estão fora do escopo da missão. Reprodução: `repro.sh`, saída em `repro.txt`. Classificação pelo PIT-001 §09, proposta pelo autor; cabe ao revisor confirmar.

## A — `ledger-check` aceita arquivo que difere do ledger (média)
- **Passos:** criar execução com uma ação recusada que carrega o número `1`; trocar no export `1` por `true`; rodar `ledger-check`.
- **Esperado:** recusa, `ledger differs from saved run`, exit 2.
- **Obtido:** `verified_ledger: true`, `verified_replay: true`, exit 0. Com `1.0` no lugar de `1`, o mesmo resultado indevido. Com `2`, recusa correta (exit 2). Saída em `repro.txt`.
- **Causa provável:** `src/evo/__main__.py`, comando `ledger-check`, compara com `!=` do Python, para o qual `1 == True`.
- **Alcance:** só o conteúdo de propostas em `action`, que não muda estado, hashes de estado nem escore. O ledger não é alterado; o que falha é a conferência de um arquivo contra ele.
- **Requisitos tocados:** INV-08, AT-10.

## B — `replay` com JSON muito aninhado termina em traceback (baixa)
- **Passos:** arquivo com 100.000 listas aninhadas; `python -m evo replay <arquivo>`.
- **Esperado:** mensagem `EVO: ...` e exit 2, como em `control check-export`.
- **Obtido:** `RecursionError` sem tratamento, exit 1.
- **Alcance:** mensagem e código de saída; nenhum estado é alterado.

## Diferenças entre documentos e código (sem classificação de defeito)
- `contracts/P0.md` aceita qualquer código de rejeição estável; o motor emite um conjunto fechado.
- MD-001 §04 ilustra envelope de ação com `actor_id` e `turn_id`; o P0 usa ação plana.
- MD-001 §06 pede `run_id`, `turn_id`, `rule_id`, `payload` e `status` no evento; o documento v1 não os traz.
- MD-001 §05.2 pede checkpoint por rodada; o ADR-001 (proposto) usa replay.
- MD-001 §05.2 pede evento de timeout; hoje o timeout é simulado como ação de tipo desconhecido.
- MD-001 §12 cita protocolo ODD e changelog por pacote; não há nenhum dos dois.
- PIT-001 §10 lista nomes de arquivos do pacote de evidências (`manifest.json`, `review.md`, `acceptance.md`, entre outros); os pacotes atuais usam outros nomes e não têm revisão independente.
- O README dizia que a concorrência multiprocesso não fora exercitada; o gate G01 a exercita em Linux. Texto corrigido nesta entrega.
