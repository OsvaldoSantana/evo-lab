"""Coletor operacional mínimo do EVO-OPS-EVAL (#25). Só biblioteca padrão, sem rede.

Uso:
  python evo_metrics.py check  eventos.jsonl [--uso uso.jsonl] [--base eventos_antigos.jsonl]
  python evo_metrics.py report eventos.jsonl [--uso uso.jsonl] --out LINHA_DE_BASE.md
Operação da equipe apenas; não toca no ledger nem na simulação.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

TYPES = {
    "released",
    "started",
    "delivered",
    "verdict",
    "blocked",
    "unblocked",
    "gate_run",
    "merged",
    "acceptance",
    "reopened",
    "escaped_defect",
}
ROLES = {"gestor", "executor", "revisor", "qa_externo", "juiz", "ci", "titular"}
RESULTS = {"PASS", "READY", "HOLD", "FAIL"}
PRECISION = {"api", "commit", "arquivo_mtime", "registro_gestor"}
SEVERITY = ("critico", "alto", "medio", "baixo", "nao_classificado")
REQUIRED = {"id", "ts", "ts_precision", "type", "item", "role", "source"}
OPTIONAL = {
    "sha",
    "head",
    "family",
    "model",
    "effort",
    "result",
    "findings",
    "motivo",
    "corrects",
    "gate",
    "start",
    "exit_code",
    "inputs",
    "contexto",
}
CONTEXTS = {"autor", "pre_merge", "pos_merge", "independente"}
SHA7 = re.compile(r"^[0-9a-f]{7}$")  # 7 caracteres: não dispara o detector de segredos
ITEM = re.compile(r"^(PR-\d+|PKG-[A-Z]\d{2}|OPS-[A-Z0-9]+)$")  # OPS: operação sem PR
FORBIDDEN = re.compile(r"@|session_|cse_|claude\.ai/|\b\d{1,3}(\.\d{1,3}){3}\b")
TOKEN_KEYS = ("input", "output", "cache_read", "cache_write")
USAGE_KEYS = {
    "alias",
    "observed_at",
    "category",
    "family",
    "model",
    "effort",
    "item",
    "note",
    "cost_usd_platform",
    "source",
    *TOKEN_KEYS,
}
CATEGORIES = {"execucao", "revisao", "gestao"}


def when(text: str) -> datetime:
    if not text.endswith("Z"):
        raise ValueError("timestamp deve ser UTC com Z")
    return datetime.fromisoformat(text[:-1]).replace(tzinfo=timezone.utc)


def load(path: Path) -> list[dict]:
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"linha {number}: não é objeto")
            rows.append(row)
    return rows


def check_schema(events: list[dict]) -> list[str]:
    errors = []
    for e in events:
        ident = e.get("id", "?")
        missing = REQUIRED - e.keys()
        extra = e.keys() - REQUIRED - OPTIONAL
        if missing or extra:
            errors.append(f"{ident}: faltam {sorted(missing)}, sobram {sorted(extra)}")
            continue
        try:
            when(e["ts"])
        except (ValueError, AttributeError, TypeError):
            errors.append(f"{ident}: ts inválido")
        if e["type"] not in TYPES:
            errors.append(f"{ident}: tipo desconhecido")
        if e["role"] not in ROLES:
            errors.append(f"{ident}: papel desconhecido")
        if e["ts_precision"] not in PRECISION:
            errors.append(f"{ident}: precisão desconhecida")
        if not ITEM.match(str(e["item"])):
            errors.append(f"{ident}: item inválido")
        for key in ("sha", "head"):
            if e.get(key) is not None and not SHA7.match(str(e[key])):
                errors.append(f"{ident}: {key} deve ter 7 hexadecimais")
        if e["type"] in ("verdict", "acceptance", "gate_run") and e.get("result") not in RESULTS:
            errors.append(f"{ident}: result obrigatório")
        needs_sha = not str(e["item"]).startswith("OPS-")
        if e["type"] in ("delivered", "verdict", "merged") and needs_sha and not e.get("sha"):
            errors.append(f"{ident}: sha obrigatório")
        if e["type"] == "gate_run":
            if not e.get("gate") or type(e.get("exit_code")) is not int:
                errors.append(f"{ident}: gate_run exige gate e exit_code inteiro")
            elif (e["exit_code"] == 0) != (e.get("result") == "PASS"):
                errors.append(f"{ident}: exit_code contradiz result")
            if e.get("contexto") not in CONTEXTS:
                errors.append(f"{ident}: contexto inválido")
            if e.get("inputs") is not None and not SHA7.match(str(e["inputs"])):
                errors.append(f"{ident}: inputs deve ter 7 hexadecimais")
            if e.get("start") is not None:
                try:
                    if when(e["start"]) > when(e["ts"]):
                        errors.append(f"{ident}: início depois do fim")
                except (ValueError, AttributeError, TypeError, KeyError):
                    errors.append(f"{ident}: start inválido")
        findings = e.get("findings")
        if findings is not None and any(
            k not in SEVERITY or type(v) is not int or v < 0 for k, v in findings.items()
        ):
            errors.append(f"{ident}: findings inválido")
        if FORBIDDEN.search(json.dumps(e, ensure_ascii=False)):
            errors.append(f"{ident}: contém e-mail, link/ID de sessão ou IP")
    return errors


def check_duplicates(events: list[dict]) -> list[str]:
    errors, ids, keys = [], set(), set()
    for e in events:
        if e.get("id") in ids:
            errors.append(f"{e.get('id')}: id repetido")
        ids.add(e.get("id"))
        key = tuple(e.get(k) for k in ("type", "item", "sha", "role", "ts", "gate"))
        if key in keys and not e.get("corrects"):
            errors.append(f"{e.get('id')}: evento repetido {key}")
        keys.add(key)
    seen = set()
    for e in events:
        if e.get("corrects") and e["corrects"] not in seen:
            errors.append(f"{e.get('id')}: corrige evento inexistente ou posterior")
        seen.add(e.get("id"))
    return errors


def effective(events: list[dict]) -> list[dict]:
    replaced = {e["corrects"] for e in events if e.get("corrects")}
    return sorted((e for e in events if e["id"] not in replaced), key=lambda e: when(e["ts"]))


def check_transitions(events: list[dict]) -> list[str]:
    errors = []
    by_item: dict[str, list[dict]] = defaultdict(list)
    for e in effective(events):
        by_item[e["item"]].append(e)
    for item, rows in by_item.items():
        started = merged = accepted = False
        delivered: set[str] = set()
        ready: set[str] = set()
        blocked = 0
        for e in rows:
            kind, ident = e["type"], e["id"]
            if merged and kind in ("delivered", "verdict", "merged"):
                errors.append(f"{ident}: {kind} depois do merge")
            if kind == "started":
                started = True
            elif kind == "delivered":
                if not started:
                    errors.append(f"{ident}: entrega sem início")
                delivered.add(e.get("sha"))
            elif kind == "verdict":
                if e.get("sha") not in delivered:
                    errors.append(f"{ident}: veredito de SHA não entregue")
                if e["result"] == "READY":
                    ready.add(e.get("sha"))
                else:
                    ready.discard(e.get("sha"))
            elif kind == "merged":
                if e.get("head") not in ready:
                    errors.append(f"{ident}: merge sem READY do mesmo head")
                merged = True
            elif kind == "blocked":
                blocked += 1
            elif kind == "unblocked":
                if not blocked:
                    errors.append(f"{ident}: desbloqueio sem bloqueio")
                blocked -= 1
            elif kind == "acceptance":
                if not item.startswith("PKG-"):
                    errors.append(f"{ident}: aceite é de pacote, não de PR")
                accepted = accepted or e["result"] == "PASS"
            elif kind == "reopened":
                if not accepted:
                    errors.append(f"{ident}: reabertura sem aceite")
                accepted = False
            elif kind == "escaped_defect" and not (merged or accepted):
                errors.append(f"{ident}: defeito escapado sem integração")
    return errors


def check_usage(rows: list[dict]) -> list[str]:
    errors, last = [], {}
    for r in rows:
        alias = r.get("alias", "?")
        if r.keys() != USAGE_KEYS:
            errors.append(f"uso {alias}: campos {sorted(r.keys() ^ USAGE_KEYS)}")
            continue
        if r["category"] not in CATEGORIES:
            errors.append(f"uso {alias}: categoria inválida")
        if any(r[k] is not None and (type(r[k]) is not int or r[k] < 0) for k in TOKEN_KEYS):
            errors.append(f"uso {alias}: tokens inválidos")
        if FORBIDDEN.search(json.dumps(r, ensure_ascii=False)):
            errors.append(f"uso {alias}: contém identificador proibido")
        previous = last.get(alias)
        if previous:
            if when(r["observed_at"]) <= when(previous["observed_at"]):
                errors.append(f"uso {alias}: leitura repetida ou fora de ordem")
            if any((r[k] or 0) < (previous[k] or 0) for k in TOKEN_KEYS):
                errors.append(f"uso {alias}: contador acumulado diminuiu")
        last[alias] = r
    return errors


def check_append_only(old: str, new: str) -> list[str]:
    return (
        [] if new.startswith(old) else ["o arquivo novo não preserva o antigo (só se acrescenta)"]
    )


def minutes(a: dict, b: dict) -> float:
    return (when(b["ts"]) - when(a["ts"])).total_seconds() / 60


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank: sempre um valor observado."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p * len(ordered)) - 1)]


def metrics(events: list[dict]) -> dict:
    by_item: dict[str, list[dict]] = defaultdict(list)
    rows_all = effective(events)
    for e in rows_all:
        by_item[e["item"]].append(e)
    prs = {}
    for item, rows in by_item.items():
        if not item.startswith("PR-"):
            continue
        first = {
            k: next((e for e in rows if e["type"] == k), None)
            for k in ("released", "started", "verdict", "merged")
        }
        waits, pending = [], None
        for e in rows:
            if e["type"] == "delivered":
                pending = e
            elif e["type"] == "verdict" and pending is not None and e["sha"] == pending["sha"]:
                waits.append(minutes(pending, e))
                pending = None
        ready = [e for e in rows if e["type"] == "verdict" and e["result"] == "READY"]
        blocks, opened = [], None
        for e in rows:
            if e["type"] == "blocked":
                opened = e
            elif e["type"] == "unblocked" and opened:
                blocks.append(minutes(opened, e))
                opened = None
        verdicts = [e for e in rows if e["type"] == "verdict"]
        merged, started, released = first["merged"], first["started"], first["released"]
        prs[item] = {
            "merged": bool(merged),
            "lead_start_merge": minutes(started, merged) if merged and started else None,
            "lead_release_merge": (
                minutes(released, merged)
                if merged and released and started and when(released["ts"]) <= when(started["ts"])
                else None
            ),
            "deliveries": len({e["sha"] for e in rows if e["type"] == "delivered"}),
            "holds": len({e["sha"] for e in verdicts if e["result"] in ("HOLD", "FAIL")}),
            "first_pass": (
                first["verdict"]["result"] in ("PASS", "READY")
                and not any(e["result"] in ("HOLD", "FAIL") for e in verdicts)
                if merged and first["verdict"]
                else None
            ),
            "review_waits": waits,
            "ready_to_merge": minutes(ready[-1], merged) if merged and ready else None,
            "blocked": blocks,
        }
    merged_prs = [v for v in prs.values() if v["merged"]]
    status: dict[str, str] = {}
    for e in rows_all:
        if e["type"] == "acceptance":
            status[e["item"]] = e["result"]
        elif e["type"] == "reopened":
            status[e["item"]] = "REOPENED"
    ever = {e["item"] for e in rows_all if e["type"] == "acceptance" and e["result"] == "PASS"}
    reopened = {e["item"] for e in rows_all if e["type"] == "reopened"}
    last = when(rows_all[-1]["ts"]) if rows_all else None
    days = (last - when(rows_all[0]["ts"])).total_seconds() / 86400 if rows_all else 0
    exposure = [
        (last - when(e["ts"])).total_seconds() / 3600 for e in rows_all if e["type"] == "merged"
    ]
    return {
        "prs": prs,
        "window": (rows_all[0]["ts"], rows_all[-1]["ts"], days) if rows_all else None,
        "merged": len(merged_prs),
        "accepted": sorted(k for k, v in status.items() if v == "PASS"),
        "packages_seen": sorted(status),
        "first_pass": (
            sum(v["first_pass"] is True for v in merged_prs),
            sum(v["first_pass"] is not None for v in merged_prs),
        ),
        "reopen": (len(reopened), len(ever)),
        "escaped": sum(e["type"] == "escaped_defect" for e in rows_all),
        "exposure_hours": exposure,
    }


def usage_totals(rows: list[dict], key: str) -> dict[str, dict]:
    latest = {r["alias"]: r for r in rows}
    totals: dict[str, dict] = defaultdict(
        lambda: {"sessions": 0, "tokens": 0, "output": 0, "usd": 0.0}
    )
    for r in latest.values():
        t = totals[str(r[key])]
        t["sessions"] += 1
        t["tokens"] += sum(r[k] or 0 for k in TOKEN_KEYS)
        t["output"] += r["output"] or 0
        t["usd"] += r["cost_usd_platform"] or 0.0
    return dict(totals)


def fmt(value: float | None) -> str:
    if value is None:
        return "N/D"
    total = round(value)
    return f"{total // 60}h{total % 60:02d}" if total >= 60 else f"{total} min"


def ratio(pair: tuple[int, int]) -> str:
    part, whole = pair
    return "N/D (denominador 0)" if not whole else f"{part}/{whole} ({100 * part / whole:.0f}%)"


def dist(values: list) -> str:
    seen = [v for v in values if v is not None]
    if not seen:
        return "N/D (n=0)"
    warn = " ⚠ n<10" if len(seen) < 10 else ""
    listed = ", ".join(fmt(v) for v in sorted(seen))
    return (
        f"n={len(seen)}: [{listed}]; p50 {fmt(percentile(seen, 0.5))}, "
        f"p90 {fmt(percentile(seen, 0.9))}{warn}"
    )


def render(events: list[dict], usage: list[dict]) -> str:
    m = metrics(events)
    prs = m["prs"]
    out = ["# EVO | Visão operacional (gerada por evo_metrics.py; não editar à mão)", ""]
    if m["window"]:
        out.append(
            f"Janela UTC: {m['window'][0]} a {m['window'][1]} ({m['window'][2]:.2f} dia). "
            f"Eventos efetivos: {len(effective(events))}."
        )
    out += [
        "",
        "**Amostra pequena: p50/p90 com n<10 são só descrição, não previsão.**",
        "",
        "## Por PR",
        "",
        "| PR | Integrado | Início→merge | Liberação→merge | SHAs entregues | SHAs com HOLD | "
        "1ª revisão aprovou | Entrega→veredito | READY→merge | Bloqueio externo |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name in sorted(prs, key=lambda n: int(n[3:])):
        v = prs[name]
        first = "N/D" if v["first_pass"] is None else ("sim" if v["first_pass"] else "não")
        out.append(
            f"| {name} | {'sim' if v['merged'] else 'aberto'} | {fmt(v['lead_start_merge'])} | "
            f"{fmt(v['lead_release_merge'])} | {v['deliveries']} | {v['holds']} | {first} | "
            f"{', '.join(map(fmt, v['review_waits'])) or 'N/D'} | {fmt(v['ready_to_merge'])} | "
            f"{', '.join(map(fmt, v['blocked'])) or 'nenhum registrado'} |"
        )
    merged = [v for v in prs.values() if v["merged"]]
    days = m["window"][2] if m["window"] else 0
    out += [
        "",
        "## Indicadores",
        "",
        f"- Lead time início→merge (PRs integrados): {dist([v['lead_start_merge'] for v in merged])}",
        "- Lead time Ready→aceite (definição do PD-001 §12): N/D, nenhum pacote aceito.",
        f"- Pacotes aceitos por dia: {len(m['accepted'])} em {days:.2f} dia. "
        f"Pacotes com decisão registrada: {', '.join(m['packages_seen']) or 'nenhum'} "
        f"(aceitos: {', '.join(m['accepted']) or 'nenhum'}).",
        f"- PRs integrados: {m['merged']}. Integração não é homologação.",
        f"- Primeira aprovação (PRs integrados): {ratio(m['first_pass'])}",
        f"- Reabertura de pacote aceito: {ratio(m['reopen'])}",
        f"- Defeitos escapados após merge: {m['escaped']} registrados; exposição por PR de "
        f"{', '.join(f'{h:.1f}' for h in m['exposure_hours'])} h. Não é taxa.",
        "- Espera entrega→veredito: " + dist([w for v in prs.values() for w in v["review_waits"]]),
        "- Espera READY→merge: " + dist([v["ready_to_merge"] for v in merged]),
        "- Duração ativa (trabalho x ociosidade dentro da sessão): N/D.",
    ]
    if usage:
        out += [
            "",
            "## Consumo observado (privado: não vai para o repositório)",
            "",
            "USD é a estimativa da plataforma por sessão, **não é cobrança**. "
            "Auditor externo (GPT/Codex) não observado: N/D.",
            "",
        ]
        grand = sum(t["usd"] for t in usage_totals(usage, "category").values())
        for key, label in (("category", "Categoria"), ("model", "Modelo"), ("item", "PR/item")):
            out += [
                f"| {label} | Sessões | Tokens (com cache) | Tokens de saída | USD estimado | % USD |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
            for name, t in sorted(usage_totals(usage, key).items(), key=lambda kv: -kv[1]["usd"]):
                name = "não atribuído" if name == "None" else name
                out.append(
                    f"| {name} | {t['sessions']} | {t['tokens']:,} | {t['output']:,} | "
                    f"{t['usd']:.2f} | {100 * t['usd'] / grand:.0f}% |"
                )
            out.append("")
        out.append(
            f"Total: USD {grand:.2f} estimado. Por pacote aceito: "
            + ("N/D (0 aceitos)." if not m["accepted"] else f"{grand / len(m['accepted']):.2f}.")
        )
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("check", "report"))
    parser.add_argument("events", type=Path)
    parser.add_argument("--uso", type=Path)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        events = load(args.events)
        usage = load(args.uso) if args.uso else []
        errors = check_schema(events) + check_duplicates(events)
        if not errors:
            errors += check_transitions(events)
        errors += check_usage(usage)
        if args.base:
            errors += check_append_only(
                args.base.read_text(encoding="utf-8"), args.events.read_text(encoding="utf-8")
            )
    except (OSError, ValueError) as error:
        print(f"EVO-OPS: {error}", file=sys.stderr)
        return 2
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 2
    if args.command == "report":
        text = render(events, usage)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        else:
            print(text, end="")
    else:
        print(f"OK: {len(events)} eventos, {len(usage)} leituras de uso")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
