import { describe, expect, it } from "vitest";
import recusas from "../fixtures/recusas.json";
import seed42 from "../fixtures/seed42.json";
import { agentAt, computeLayout, MAX_CELL } from "./layout";
import type { Fixture } from "./types";

const fixtures = [seed42, recusas] as unknown as Fixture[];

describe("map layout", () => {
  it("draws every agent and ground item inside its recorded cell", () => {
    for (const fixture of fixtures) {
      for (const { state } of [fixture.initial, ...fixture.events]) {
        const layout = computeLayout(state, 360);
        const drawn = layout.marks.filter((m) => m.kind !== "task");
        const expected = [
          ...Object.entries(state.actors),
          ...Object.entries(state.items).flatMap(([id, i]) =>
            i.position ? [[id, i.position] as const] : [],
          ),
        ];
        expect(drawn.map((m) => m.id).sort()).toEqual(expected.map(([id]) => id).sort());
        for (const [id, at] of expected) {
          const mark = drawn.find((m) => m.id === id);
          expect(mark?.cell).toEqual(at);
          expect(Math.floor((mark?.x ?? -1) / layout.cell)).toBe(at[0]);
          expect(Math.floor((mark?.y ?? -1) / layout.cell)).toBe(at[1]);
        }
      }
    }
  });

  it("centres a mark that is alone in its cell", () => {
    const state = fixtures[1]?.initial.state;
    if (!state) throw new Error("missing fixture");
    const layout = computeLayout(state, 400);
    const alone = layout.marks.find((m) => m.kind === "agent" && m.id === "A03");
    expect(alone?.x).toBe(((alone?.cell[0] ?? 0) + 0.5) * layout.cell);
  });

  it("fits the available width and caps the cell size", () => {
    const state = fixtures[1]?.initial.state;
    if (!state) throw new Error("missing fixture");
    expect(computeLayout(state, 330).width).toBeLessThanOrEqual(330);
    expect(computeLayout(state, 5000).cell).toBe(MAX_CELL);
  });

  it("selects the agent under the pointer and nothing elsewhere", () => {
    const state = fixtures[0]?.initial.state;
    if (!state) throw new Error("missing fixture");
    const layout = computeLayout(state, 390);
    for (const mark of layout.marks.filter((m) => m.kind === "agent")) {
      expect(agentAt(layout, mark.x, mark.y)).toBe(mark.id);
    }
    expect(agentAt(layout, layout.width - 1, layout.height - 1)).toBeNull();
  });
});
