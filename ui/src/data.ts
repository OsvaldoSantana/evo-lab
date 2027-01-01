import type { Fixture } from "./types";

/** Reads the fixtures that build_preview.py embedded in the page. */
export function parseFixtures(text: string | null | undefined): [Fixture, ...Fixture[]] {
  const data: unknown = JSON.parse(text ?? "null");
  if (!Array.isArray(data) || data.length === 0) throw new Error("nenhum fixture embutido");
  for (const entry of data) {
    const format = (entry as { format?: unknown } | null)?.format;
    if (format !== "evo-viewer-fixture/1") throw new Error("formato de fixture desconhecido");
  }
  return data as [Fixture, ...Fixture[]];
}
