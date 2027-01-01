import { describe, expect, it } from "vitest";
import recusas from "../fixtures/recusas.json";
import seed42 from "../fixtures/seed42.json";
import { parseFixtures } from "./data";
import {
  clampFrame,
  eventAt,
  frameAt,
  heldBy,
  lastEventOf,
  reasonText,
  rejectedShare,
  stopText,
  verdict,
} from "./model";
import type { Fixture } from "./types";

const [ok, refused] = parseFixtures(JSON.stringify([seed42, recusas])) as [Fixture, Fixture];

describe("frames", () => {
  it("clamps the timeline position", () => {
    expect([-3, 0, 2.9, 999, Number.NaN].map((n) => clampFrame(ok, n))).toEqual([0, 0, 2, 19, 0]);
  });

  it("returns the recorded state after each event", () => {
    expect(frameAt(ok, 0)).toBe(ok.initial);
    expect(eventAt(ok, 0)).toBeNull();
    expect(frameAt(ok, 19).metrics).toEqual({ score: 1, events: 19, rejected: 0 });
    expect(eventAt(ok, 19)?.seq).toBe(19);
  });

  it("finds the last action of one agent up to the position", () => {
    const first = ok.events[0];
    if (!first) throw new Error("empty fixture");
    expect(lastEventOf(ok, first.actor_id, 0)).toBeNull();
    expect(lastEventOf(ok, first.actor_id, 1)).toBe(first);
  });

  it("lists carried items", () => {
    expect(heldBy(ok.initial.state, "A01")).toEqual([]);
    const carried = ok.events.flatMap((_, i) => heldBy(frameAt(ok, i + 1).state, "A01"));
    expect(new Set(carried).size).toBeGreaterThan(0);
  });
});

describe("text", () => {
  it("names every refusal recorded in the fixtures", () => {
    const codes = refused.events.filter((e) => !e.result.accepted).map((e) => e.result.reason);
    expect(codes.length).toBeGreaterThan(0);
    for (const code of codes) expect(reasonText(code)).not.toBe("motivo sem descrição");
    expect(reasonText("NEW_CODE")).toBe("motivo sem descrição");
  });

  it("marks a refusal with words and a symbol", () => {
    expect(verdict(false, "CAPACITY")).toContain("✕ RECUSADA");
    expect(verdict(true, "OK")).toBe("✓ Aceita");
  });

  it("shows the denominator, or N/D without one", () => {
    expect(rejectedShare(0, 0)).toBe("N/D (nenhum evento ainda)");
    expect(rejectedShare(1, 3)).toBe("1 de 3 eventos (33,3%)");
    expect(stopText("limit")).toContain("limite");
    expect(stopText("other")).toContain("sem descrição");
  });
});

describe("embedded data", () => {
  it("rejects missing or unknown formats", () => {
    expect(() => parseFixtures(null)).toThrow();
    expect(() => parseFixtures("[]")).toThrow();
    expect(() => parseFixtures('[{"format":"x"}]')).toThrow(/desconhecido/);
  });
});
