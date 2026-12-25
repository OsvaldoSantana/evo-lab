/** Presentation only: selects and formats recorded values. No game rule lives here. */
import type { Fixture, Frame, RunEvent, WorldState } from "./types";

export const BANNER = "DEMONSTRAÇÃO: execução roteirizada, dados de fixture, sem LLM";

export function clampFrame(fixture: Fixture, index: number): number {
  if (!Number.isFinite(index)) return 0;
  return Math.min(Math.max(Math.trunc(index), 0), fixture.events.length);
}

/** Frame 0 is the initial state; frame n is the state recorded after event n. */
export function frameAt(fixture: Fixture, index: number): Frame {
  return fixture.events[clampFrame(fixture, index) - 1] ?? fixture.initial;
}

export function eventAt(fixture: Fixture, index: number): RunEvent | null {
  return fixture.events[clampFrame(fixture, index) - 1] ?? null;
}

export function lastEventOf(fixture: Fixture, actorId: string, index: number): RunEvent | null {
  for (let i = clampFrame(fixture, index) - 1; i >= 0; i -= 1) {
    const event = fixture.events[i];
    if (event?.actor_id === actorId) return event;
  }
  return null;
}

export function heldBy(state: WorldState, actorId: string): string[] {
  return Object.keys(state.items)
    .filter((id) => state.items[id]?.holder === actorId)
    .sort();
}

const REASONS: Record<string, string> = {
  OK: "executada",
  ALREADY_DELIVERED: "já entregue",
  CAPACITY: "capacidade de carga esgotada",
  INVALID_SCHEMA: "formato de ação inválido",
  NOT_ADJACENT: "destino não é vizinho",
  NOT_AVAILABLE: "objeto ou destinatário indisponível",
  NOT_HELD: "o agente não carrega o item",
  OUT_OF_BOUNDS: "fora do mapa",
  UNKNOWN_ACTOR: "agente desconhecido",
  UNKNOWN_ITEM: "item desconhecido",
  UNKNOWN_RECIPIENT: "destinatário desconhecido",
  UNKNOWN_TASK: "tarefa desconhecida",
  WRONG_DESTINATION: "local de entrega errado",
  WRONG_RECIPE: "receita errada",
};

export function reasonText(code: string): string {
  return REASONS[code] ?? "motivo sem descrição";
}

export function verdict(accepted: boolean, reason: string): string {
  return accepted ? "✓ Aceita" : `✕ RECUSADA: ${reason} (${reasonText(reason)})`;
}

const STOP_REASONS: Record<string, string> = {
  complete: "todas as tarefas concluídas",
  limit: "limite de rodadas atingido",
  cancelled: "parada programada",
};

export function stopText(code: string): string {
  return `${code} (${STOP_REASONS[code] ?? "sem descrição"})`;
}

export function rejectedShare(rejected: number, events: number): string {
  if (events === 0) return "N/D (nenhum evento ainda)";
  const percent = ((100 * rejected) / events).toFixed(1).replace(".", ",");
  return `${rejected} de ${events} eventos (${percent}%)`;
}

export function position(value: readonly [number, number]): string {
  return `(${value[0]}, ${value[1]})`;
}
