/** Pure geometry for the map: (0, 0) is the top-left cell. */
import type { WorldState } from "./types";

export interface Mark {
  kind: "agent" | "item" | "task";
  id: string;
  cell: [number, number];
  x: number;
  y: number;
  r: number;
}

export interface Layout {
  cell: number;
  width: number;
  height: number;
  marks: Mark[];
}

export const MIN_CELL = 8;
export const MAX_CELL = 160;

function grid(
  ids: string[],
  kind: "agent" | "item",
  cell: [number, number],
  size: number,
  top: number,
  bandHeight: number,
): Mark[] {
  // Never more columns than marks, so a lone mark sits in the middle of its cell.
  const columns = Math.min(ids.length, Math.ceil(Math.sqrt(ids.length * (size / bandHeight))));
  const rows = Math.ceil(ids.length / columns);
  const w = size / columns;
  const h = bandHeight / rows;
  return ids.map((id, i) => ({
    kind,
    id,
    cell,
    x: cell[0] * size + w * ((i % columns) + 0.5),
    y: cell[1] * size + top + h * (Math.floor(i / columns) + 0.5),
    r: Math.min(w, h) * 0.4,
  }));
}

export function computeLayout(state: WorldState, available: number): Layout {
  const cell = Math.max(MIN_CELL, Math.min(MAX_CELL, Math.floor(available / state.width)));
  const marks: Mark[] = [];
  for (const [id, task] of Object.entries(state.tasks)) {
    const [cx, cy] = task.destination;
    marks.push({
      kind: "task",
      id,
      cell: [cx, cy],
      x: (cx + 0.5) * cell,
      y: (cy + 0.5) * cell,
      r: cell * 0.46,
    });
  }
  const cells = new Map<string, { at: [number, number]; agents: string[]; items: string[] }>();
  const at = (p: [number, number]) => {
    const key = `${p[0]},${p[1]}`;
    let entry = cells.get(key);
    if (!entry) {
      entry = { at: [p[0], p[1]], agents: [], items: [] };
      cells.set(key, entry);
    }
    return entry;
  };
  for (const [id, p] of Object.entries(state.actors)) at(p).agents.push(id);
  for (const [id, item] of Object.entries(state.items)) {
    if (item.position) at(item.position).items.push(id);
  }
  for (const entry of cells.values()) {
    marks.push(...grid(entry.agents.sort(), "agent", entry.at, cell, cell * 0.14, cell * 0.54));
    marks.push(...grid(entry.items.sort(), "item", entry.at, cell, cell * 0.68, cell * 0.3));
  }
  return { cell, width: cell * state.width, height: cell * state.height, marks };
}

export function agentAt(layout: Layout, x: number, y: number): string | null {
  let best: { id: string; distance: number } | null = null;
  for (const mark of layout.marks) {
    if (mark.kind !== "agent") continue;
    const distance = Math.hypot(mark.x - x, mark.y - y);
    // A finger needs a larger target than the drawn circle.
    if (distance <= Math.max(mark.r * 1.3, 22) && (!best || distance < best.distance)) {
      best = { id: mark.id, distance };
    }
  }
  return best?.id ?? null;
}
