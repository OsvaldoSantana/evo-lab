"""Coletor operacional mínimo do EVO-OPS-EVAL (#25). Só biblioteca padrão, sem rede.

Uso:
  python evo_metrics.py check  eventos.jsonl [--base eventos_publicados.jsonl]
  python evo_metrics.py report eventos.jsonl --out LINHA_DE_BASE.md
Só metadados da operação da equipe. Consumo e custo não passam por este arquivo.
`check` não autentica fontes nem substitui a revisão humana antes de publicar.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HEADER = "# EVO | Visão operacional (gerada por evo_metrics.py; não editar à mão)"
NA = {
    "sem_merge": "não integrado",
    "sem_inicio": "sem evento started",
    "sem_liberacao": "sem evento released",
    "liberacao_apos_inicio": "released posterior ao started",
    "sem_entrega": "sem entrega",
    "sem_revisao": "sem revisão independente",
}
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
REVIEWERS = {"revisor", "qa_externo", "juiz"}  # veredito do gestor não é revisão independente
RESULTS = {"PASS", "READY", "HOLD", "FAIL"}
PRECISION = {"api", "commit", "arquivo_mtime", "registro_gestor"}
SEVERITY = {"critico", "alto", "medio", "baixo", "nao_classificado"}
CONTEXTS = {"autor", "pre_merge", "pos_merge", "independente"}
GATES = {"release", "g01", "schemas", "scan", "windows"}
FAMILIES = {"claude", "gpt"}
EFFORTS = {"low", "medium", "high"}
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
TS = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", re.ASCII)
SHA7 = re.compile(r"[0-9a-f]{7}")  # 7 caracteres: não dispara o detector de segredos
PATTERNS = {
    "id": re.compile(r"E\d+", re.ASCII),
    "item": re.compile(r"PR-[1-9]\d*|PKG-[A-Z]\d{2}|OPS-[A-Z0-9]+", re.ASCII),
    "model": re.compile(r"(claude|gpt)-[a-z0-9.-]{1,40}"),
    "motivo": re.compile(r"[a-z0-9_]{1,80}"),
    "source": re.compile(r"[\w #.,:;()/+-]{1,160}"),
    "sha": SHA7,
    "head": SHA7,
    "inputs": SHA7,
}
# hh:mm:ss não é IPv6 (que exige "::" ou oito grupos).
CLOCK = re.compile(r"(?<![\w:])([01]\d|2[0-3]):[0-5]\d:[0-5]\d(?![\w:])", re.ASCII)
# Barreira preventiva no texto livre. Não reconhece nomes de pessoas nem de máquinas.
FORBIDDEN = re.compile(
    r"session_|cse_|claude\.ai|://|\b\d{1,3}(\.\d{1,3}){3}\b"
    r"|(?<![\w:])[0-9a-fA-F]{0,4}(:[0-9a-fA-F]{0,4}){2,7}(?![\w:])"
    r"|gh[opsur]_|github_pat_|\bsk-[\w-]{8}|AKIA[0-9A-Z]{8}|eyJ[\w-]{10}|xox[abp]-"
    r"|[0-9a-fA-F]{32}|/home/|/Users/|/mnt/|/root/|/tmp/"
)


def when(text: str) -> datetime:
    if not isinstance(text, str) or not TS.fullmatch(text):
        raise ValueError("timestamp deve ser AAAA-MM-DDTHH:MM:SSZ")
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def unique_keys(pairs: list) -> dict:
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError("chave JSON repetida")
    return dict(pairs)


def read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")  # sem tradução de fim de linha


def load(path: Path) -> list[dict]:
    rows = []
    for number, line in enumerate(read(path).split("\n"), 1):
        if line.strip():
            row = json.loads(line, object_pairs_hook=unique_keys)
            if not isinstance(row, dict):
                raise ValueError(f"linha {number}: não é objeto")
            rows.append(row)
    return rows


def schema_errors(e: dict) -> list[str]:
    missing, extra = REQUIRED - e.keys(), e.keys() - REQUIRED - OPTIONAL
    if missing or extra:
        return [f"faltam {sorted(missing)}, sobram {sorted(extra)}"]
    bad = []
    for key, value in e.items():
        if key == "findings":
            if not isinstance(value, dict) or any(
                k not in SEVERITY or type(v) is not int or v < 0 for k, v in value.items()
            ):
                bad.append("findings inválido")
        elif key == "exit_code":
            if type(value) is not int:
                bad.append("exit_code deve ser inteiro")
        elif value is None and key in ("start", "inputs"):
            continue
        elif not isinstance(value, str):
            bad.append(f"{key} deve ser texto")
        elif key in PATTERNS and not PATTERNS[key].fullmatch(value):
            bad.append(f"{key} fora do formato")
    if bad:
        return bad
    for key, allowed in (
        ("type", TYPES),
        ("role", ROLES),
        ("ts_precision", PRECISION),
        ("result", RESULTS),
        ("family", FAMILIES),
        ("effort", EFFORTS),
        ("gate", GATES),
        ("contexto", CONTEXTS),
    ):
        if key in e and e[key] not in allowed:
            bad.append(f"{key} desconhecido")
    for key in ("ts", "start"):
        if e.get(key) is not None:
            try:
                when(e[key])
            except ValueError:
                bad.append(f"{key} inválido")
    for key in ("source", "motivo", "model", "corrects"):
        if key in e and (FORBIDDEN.search(CLOCK.sub("hora", e[key])) or "@" in e[key]):
            bad.append(f"{key} contém dado proibido")
    if bad:
        return bad
    kind = e["type"]
    if kind in ("verdict", "acceptance", "gate_run") and "result" not in e:
        bad.append("result obrigatório")
    if (
        kind in ("delivered", "verdict", "merged")
        and e["item"].startswith("PR-")
        and "sha" not in e
    ):
        bad.append("sha obrigatório")
    if kind == "merged":
        if "head" not in e:
            bad.append("head obrigatório")
        if not e["item"].startswith("PR-"):
            bad.append("merge é de PR")
    if kind == "gate_run":
        if not {"gate", "exit_code", "contexto"} <= e.keys():
            bad.append("gate_run exige gate, exit_code e contexto")
        elif (e["exit_code"] == 0) != (e.get("result") == "PASS"):
            bad.append("exit_code contradiz result")
        if e.get("start") is not None and when(e["start"]) > when(e["ts"]):
            bad.append("início depois do fim")
    return bad


def check_schema(events: list[dict]) -> list[str]:
    return [f"{e.get('id')}: {message}" for e in events for message in schema_errors(e)]


def check_duplicates(events: list[dict]) -> list[str]:
    """Só para eventos com schema válido."""
    errors, ids, corrected = [], set(), set()
    for e in events:
        ident, target = e["id"], e.get("corrects")
        if ident in ids:
            errors.append(f"{ident}: id repetido")
        if target is not None:
            if target not in ids:
                errors.append(f"{ident}: corrige evento inexistente ou posterior")
            if target in corrected:
                errors.append(f"{ident}: {target} já corrigido; corrija a última revisão")
            corrected.add(target)
        ids.add(ident)
    # A unicidade do fato vale para o que entra nas métricas, depois das correções.
    fields = ("type", "item", "sha", "head", "role", "gate", "contexto", "motivo")
    keys = set()
    for e in effective(events):
        key = (when(e["ts"]), *(e.get(k) for k in fields))
        if key in keys:
            errors.append(f"{e['id']}: evento repetido")
        keys.add(key)
    return errors


def effective(events: list[dict]) -> list[dict]:
    replaced = {e["corrects"] for e in events if "corrects" in e}
    return sorted((e for e in events if e["id"] not in replaced), key=lambda e: when(e["ts"]))


def by_item(events: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for e in effective(events):
        grouped[e["item"]].append(e)
    return grouped


def check_transitions(events: list[dict]) -> list[str]:
    errors = []
    for item, rows in by_item(events).items():
        started = merged = accepted = False
        delivered: set = set()
        ready: set = set()
        blocked: list = []
        for e in rows:
            kind, ident, sha = e["type"], e["id"], e.get("sha")
            if merged and kind in ("delivered", "verdict", "merged"):
                errors.append(f"{ident}: {kind} depois do merge")
            if kind == "started":
                started = True
            elif kind == "delivered":
                if not started:
                    errors.append(f"{ident}: entrega sem início")
                delivered.add(sha)
            elif kind == "verdict":
                if sha not in delivered:
                    errors.append(f"{ident}: veredito de SHA não entregue")
                if e["result"] == "READY":
                    ready.add(sha)
                else:
                    ready.discard(sha)
            elif kind == "merged":
                if e["head"] not in ready:
                    errors.append(f"{ident}: merge sem READY do mesmo head")
                merged = True
            elif kind == "blocked":
                blocked.append(e.get("motivo"))
            elif kind == "unblocked":
                if e.get("motivo") in blocked:
                    blocked.remove(e.get("motivo"))
                else:
                    errors.append(f"{ident}: desbloqueio sem bloqueio do mesmo motivo")
            elif kind == "acceptance":
                if not item.startswith("PKG-"):
                    errors.append(f"{ident}: aceite é de pacote")
                accepted = accepted or e["result"] == "PASS"
            elif kind == "reopened":
                if not accepted:
                    errors.append(f"{ident}: reabertura sem aceite")
                accepted = False
            elif kind == "escaped_defect" and not (merged or accepted):
                errors.append(f"{ident}: defeito escapado sem integração")
    return errors


def validate(events: list[dict]) -> list[str]:
    errors = check_schema(events)
    if not errors:
        errors = check_duplicates(events)
    return errors or check_transitions(events)


def check_append_only(old: str, new: str) -> list[str]:
    if not old.endswith("\n"):
        return ["base vazia ou sem quebra de linha final"]
    kept = new.startswith(old)
    return [] if kept else ["o arquivo novo não preserva o antigo (só se acrescenta)"]


def minutes(a: dict, b: dict) -> float:
    return (when(b["ts"]) - when(a["ts"])).total_seconds() / 60


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank: sempre um valor observado."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p * len(ordered)) - 1)] if ordered else None


def blocks_of(rows: list[dict], end: datetime) -> list[tuple[str, float, bool]]:
    """(motivo, minutos, aberto). Aberto é censurado no fim da janela."""
    opened: list[dict] = []
    done = []
    for e in rows:
        if e["type"] == "blocked":
            opened.append(e)
        elif e["type"] == "unblocked":
            start = next(b for b in opened if b.get("motivo") == e.get("motivo"))
            opened.remove(start)
            done.append((start.get("motivo", "sem_motivo"), minutes(start, e), False))
    for b in opened:
        done.append(
            (b.get("motivo", "sem_motivo"), (end - when(b["ts"])).total_seconds() / 60, True)
        )
    return done


def pr_metrics(rows: list[dict]) -> dict:
    first: dict[str, dict] = {}
    for e in rows:
        first.setdefault(e["type"], e)
    merged, started, released = (first.get(k) for k in ("merged", "started", "released"))
    verdicts = [e for e in rows if e["type"] == "verdict"]
    reviews = [e for e in verdicts if e["role"] in REVIEWERS]
    delivered: dict = {}
    for e in rows:
        if e["type"] == "delivered":
            delivered.setdefault(e["sha"], e)
    waits = []  # um por SHA entregue; None quando falta revisão independente
    for sha, delivery in delivered.items():
        answer = next(
            (v for v in reviews if v["sha"] == sha and when(v["ts"]) >= when(delivery["ts"])), None
        )
        waits.append(minutes(delivery, answer) if answer else None)
    ready = [
        v for v in verdicts if merged and v["result"] == "READY" and v["sha"] == merged["head"]
    ]
    clean = None
    if merged and reviews:
        clean = reviews[0]["result"] in ("PASS", "READY") and not any(
            v["result"] in ("HOLD", "FAIL") for v in verdicts
        )
    lead = minutes(started, merged) if merged and started else None
    from_release = None
    if merged and released and started and when(released["ts"]) <= when(started["ts"]):
        from_release = minutes(released, merged)
    no_merge = None if merged else "sem_merge"
    missing = {
        "lead_start_merge": no_merge or (None if started else "sem_inicio"),
        "lead_release_merge": no_merge
        or (None if released else "sem_liberacao")
        or (None if started else "sem_inicio")
        or ("liberacao_apos_inicio" if from_release is None else None),
        "first_pass": no_merge or (None if reviews else "sem_revisao"),
        "review_waits": None if delivered else "sem_entrega",
        "ready_to_merge": no_merge,
    }
    return {
        "missing": missing,
        "merged": bool(merged),
        "lead_start_merge": lead,
        "lead_release_merge": from_release,
        "deliveries": len(delivered),
        "holds": len({v["sha"] for v in verdicts if v["result"] in ("HOLD", "FAIL")}),
        "first_pass": clean,
        "review_waits": [w for w in waits if w is not None],
        "waits_by_sha": waits,
        "ready_to_merge": minutes(ready[-1], merged) if ready else None,
    }


def metrics(events: list[dict]) -> dict:
    rows_all = effective(events)
    if not rows_all:
        raise ValueError("sem eventos")
    grouped = by_item(events)
    start, end = when(rows_all[0]["ts"]), when(rows_all[-1]["ts"])
    prs = {k: pr_metrics(v) for k, v in grouped.items() if k.startswith("PR-")}
    status, ready_to_accept, without_ready = {}, {}, []
    ever, reopened = set(), set()
    for item, rows in grouped.items():
        released = None
        for e in rows:
            if e["type"] == "released":
                released = released or e  # liberar de novo não reinicia a contagem
            elif e["type"] == "acceptance":
                status[item] = e["result"]
                if e["result"] == "PASS" and item not in ever:
                    ever.add(item)
                    if released:
                        ready_to_accept[item] = minutes(released, e)
                    else:
                        without_ready.append(item)
            elif e["type"] == "reopened":
                status[item] = "REOPENED"
                reopened.add(item)
    merged = [v for v in prs.values() if v["merged"]]
    return {
        "prs": prs,
        "window": (rows_all[0]["ts"], rows_all[-1]["ts"], (end - start).total_seconds() / 86400),
        "events": len(rows_all),
        "merged": len(merged),
        "accepted": sorted(k for k, v in status.items() if v == "PASS"),
        "packages_seen": sorted(status),
        "ready_to_accept": ready_to_accept,
        "without_ready": sorted(without_ready),
        "first_pass": (
            sum(v["first_pass"] is True for v in merged),
            sum(v["first_pass"] is not None for v in merged),
        ),
        "reopen": (len(reopened), len(ever)),
        "escaped": sum(e["type"] == "escaped_defect" for e in rows_all),
        "exposure_hours": [
            (end - when(e["ts"])).total_seconds() / 3600 for e in rows_all if e["type"] == "merged"
        ],
        "blocks": {k: b for k, v in sorted(grouped.items()) if (b := blocks_of(v, end))},
    }


def fmt(value: float | None) -> str:
    if value is None:
        return "N/D"
    total = round(value)
    return f"{total // 60}h{total % 60:02d}" if total >= 60 else f"{total} min"


def ratio(pair: tuple[int, int], reason: str) -> str:
    part, whole = pair
    return f"N/D ({reason})" if not whole else f"{part}/{whole} ({100 * part / whole:.0f}%)"


def dist(values: list, reason: str = "nenhum caso") -> str:
    seen = sorted(v for v in values if v is not None)
    if not seen:
        return f"N/D ({reason})"
    warn = " ⚠ n<10" if len(seen) < 10 else ""
    return (
        f"n={len(seen)}: [{', '.join(map(fmt, seen))}]; p50 {fmt(percentile(seen, 0.5))}, "
        f"p90 {fmt(percentile(seen, 0.9))}{warn}"
    )


def render(events: list[dict]) -> str:
    m = metrics(events)
    prs = m["prs"]
    start, end, days = m["window"]
    out = [
        HEADER,
        "",
        f"Janela UTC: {start} a {end} ({days:.2f} dia). Eventos efetivos: {m['events']}.",
        "",
        "**Amostra pequena: p50/p90 com n<10 são só descrição, não previsão.**",
        "",
        "## Por PR",
        "",
        "| PR | Integrado | Início→merge | Liberação→merge | SHAs entregues | SHAs com HOLD | "
        "Aprovado sem retorno | Entrega→revisão | READY→merge |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    used = set()
    for name in sorted(prs, key=lambda n: int(n[3:])):
        v = prs[name]
        cells = {
            "lead_start_merge": fmt(v["lead_start_merge"]),
            "lead_release_merge": fmt(v["lead_release_merge"]),
            "first_pass": "sim" if v["first_pass"] else "não",
            "review_waits": ", ".join(
                "N/D (sem_revisao)" if w is None else fmt(w) for w in v["waits_by_sha"]
            ),
            "ready_to_merge": fmt(v["ready_to_merge"]),
        }
        if None in v["waits_by_sha"]:
            used.add("sem_revisao")
        for column, reason in v["missing"].items():
            if reason:
                cells[column] = f"N/D ({reason})"
                used.add(reason)
        out.append(
            f"| {name} | {'sim' if v['merged'] else 'aberto'} | {cells['lead_start_merge']} | "
            f"{cells['lead_release_merge']} | {v['deliveries']} | {v['holds']} | "
            f"{cells['first_pass']} | {cells['review_waits']} | {cells['ready_to_merge']} |"
        )
    if used:
        out += ["", "N/D: " + "; ".join(f"`{k}` = {NA[k]}" for k in NA if k in used) + "."]
    merged = [v for v in prs.values() if v["merged"]]
    if not m["accepted"] and not m["ready_to_accept"] and not m["without_ready"]:
        lead = "N/D (nenhum pacote aceito)"
    else:
        lead = dist(list(m["ready_to_accept"].values()), "falta o instante Ready dos aceitos")
        if m["without_ready"]:
            lead += f". Sem evento `released` do pacote: {', '.join(m['without_ready'])}"
    count = len(m["accepted"])
    rate = f"{count / days:.2f} por dia" if days >= 1 else "taxa N/D (janela menor que 1 dia)"
    exposure = ", ".join(f"{h:.1f}" for h in m["exposure_hours"])
    out += [
        "",
        "## Indicadores",
        "",
        f"- Início→merge (PRs integrados; substituto, não é o lead time do PD): "
        f"{dist([v['lead_start_merge'] for v in merged])}",
        f"- Lead time Ready→aceite (PD-001 §12, em horas corridas): {lead}",
        f"- Pacotes aceitos ao fim da janela: {count} em {days:.2f} dia; {rate}. "
        f"Com decisão registrada: {', '.join(m['packages_seen']) or 'nenhum'}.",
        f"- PRs integrados: {m['merged']}. Integração não é homologação.",
        "- Aprovados sem retorno (1ª revisão independente PASS/READY e nenhum HOLD/FAIL): "
        + ratio(m["first_pass"], "nenhum PR integrado com revisão"),
        f"- Reabertura de pacote aceito: {ratio(m['reopen'], 'nenhum pacote aceito')}",
        f"- Defeitos escapados após merge: {m['escaped']} registrados; exposição por PR: "
        f"{exposure + ' h' if exposure else 'nenhuma'}. Não é taxa.",
        "- Espera entrega→1ª revisão independente: "
        + dist([w for v in prs.values() for w in v["review_waits"]]),
        "- Espera READY→merge (mesmo head): " + dist([v["ready_to_merge"] for v in merged]),
        "- Duração ativa (trabalho x ociosidade dentro da sessão): N/D (não registrada).",
        "",
        "## Bloqueios",
        "",
    ]
    for item, blocks in m["blocks"].items():
        for motivo, length, still in blocks:
            state = (
                f"aberto há {fmt(length)} (censurado no fim da janela)" if still else fmt(length)
            )
            out.append(f"- {item}, `{motivo}`: {state}")
    if not m["blocks"]:
        out.append("- Nenhum registrado.")
    original = {e["id"]: e for e in events}
    changes = []
    for e in events:
        if "corrects" in e:
            old = original[e["corrects"]]
            fields = sorted(
                k for k in (old.keys() | e.keys()) - {"id", "corrects"} if old.get(k) != e.get(k)
            )
            changes.append(f"- {e['id']} substitui {old['id']}: {', '.join(fields) or 'nada'}")
    if changes:  # correção muda métricas sem mudar bytes antigos: fica visível
        out += ["", "## Correções", "", *changes]
    return "\n".join(out) + "\n"


def write_report(path: Path, text: str) -> None:
    """Só cria arquivo novo ou substitui um relatório anterior. Gravação atômica."""
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("--out deve ser um arquivo comum")
    if path.exists() and not path.read_bytes().startswith(HEADER.encode()):
        raise ValueError("--out existe e não é um relatório anterior; nada foi escrito")
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".relatorio-")
    temporary = Path(name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        temporary.chmod(0o644)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("command", choices=("check", "report"))
    parser.add_argument("events", type=Path)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if bool(args.out) != (args.command == "report"):
        parser.error("report exige --out, e --out só vale com report")
    try:
        events = load(args.events)
        errors = validate(events)
        if args.base:
            if args.base.samefile(args.events):
                raise ValueError("--base é o próprio arquivo de eventos")
            errors += check_append_only(read(args.base), read(args.events))
        if errors:
            print("\n".join(errors), file=sys.stderr)
            return 2
        if args.command == "check":
            print(f"OK: {len(events)} eventos")
        else:
            write_report(args.out, render(events))
    except (OSError, ValueError, RecursionError) as error:
        print(f"EVO-OPS: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
