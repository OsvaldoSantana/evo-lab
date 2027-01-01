import { mkdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { devices, expect, test, type Page } from "@playwright/test";

const ui = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const demo = pathToFileURL(path.join(ui, "preview/evo-demo.html")).href;
const BANNER = "DEMONSTRAÇÃO: execução roteirizada, dados de fixture, sem LLM";
const captures = process.env.EVO_CAPTURE_DIR ?? path.join(ui, "test-results/capturas");

// Expected values are read from the fixture files here, without the app's own helpers.
interface Item {
  category: string;
  position: [number, number] | null;
  holder: string | null;
  inspected: boolean;
  delivered: boolean;
}
interface State {
  actors: Record<string, [number, number]>;
  items: Record<string, Item>;
  tasks: Record<string, { delivered_ids: string[] }>;
  score: number;
}
interface Event {
  seq: number;
  actor_id: string;
  action: unknown;
  result: { accepted: boolean; reason: string };
  state: State;
}
interface Fixture {
  name: string;
  stop_reason: string;
  final_hash: string;
  initial: { state: State };
  events: Event[];
}
const load = (name: string) =>
  JSON.parse(readFileSync(path.join(ui, `fixtures/${name}.json`), "utf-8")) as Fixture;

async function open(page: Page) {
  const requests: string[] = [];
  const errors: string[] = [];
  page.context().on("request", (request) => requests.push(request.url()));
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  await page.goto(demo);
  await expect(page.getByTestId("banner")).toHaveText(BANNER);
  return { requests, errors };
}

/** Everything the screen says about the world, read from visible text. */
function screen(page: Page) {
  return page.evaluate(() => {
    const one = (root: ParentNode, id: string) =>
      root.querySelector<HTMLElement>(`[data-testid="${id}"]`)?.innerText ?? null;
    const many = (prefix: string) =>
      [...document.querySelectorAll<HTMLElement>(`[data-testid^="${prefix}"]`)].map(
        (element) => [element.dataset.testid?.slice(prefix.length) ?? "", element] as const,
      );
    const facts = (root: ParentNode) => ({
      position: one(root, "position"),
      items: one(root, "items"),
      action: one(root, "action"),
      outcome: one(root, "outcome"),
    });
    const current = document.querySelector('[data-testid="current"]');
    if (!current) throw new Error("no current event panel");
    return {
      label: one(document, "frame-label"),
      current: {
        actor: one(current, "actor"),
        action: one(current, "action"),
        outcome: one(current, "outcome"),
      },
      agents: Object.fromEntries(many("agent-").map(([id, card]) => [id, facts(card)])),
      items: Object.fromEntries(many("item-").map(([id, row]) => [id, one(row, "where")])),
      inspected: Object.fromEntries(
        many("item-").map(([id, row]) => [id, !row.innerText.includes("não inspecionado")]),
      ),
      tasks: Object.fromEntries(many("task-").map(([id, row]) => [id, one(row, "delivered")])),
      score: one(document, "score"),
      events: one(document, "events"),
      rejected: one(document, "rejected"),
      marks: JSON.parse(
        document.querySelector<HTMLCanvasElement>('[data-testid="map"]')?.dataset.marks ?? "[]",
      ) as { kind: string; id: string; cell: [number, number]; x: number; y: number; r: number }[],
    };
  });
}

/** Color painted on the canvas inside each agent circle, away from its label. */
function paintedAgents(page: Page, points: { x: number; y: number }[]) {
  return page.getByTestId("map").evaluate((element, at) => {
    const canvas = element as HTMLCanvasElement;
    const ctx = canvas.getContext("2d");
    const ratio = canvas.width / canvas.clientWidth;
    return at.map(({ x, y }) =>
      [...(ctx?.getImageData(Math.round(x * ratio), Math.round(y * ratio), 1, 1).data ?? [])]
        .slice(0, 3)
        .join(","),
    );
  }, points);
}

const parsed = (text: string | null) =>
  text?.startsWith("{") ? (JSON.parse(text) as unknown) : text;
const place = ([x, y]: [number, number]) => `(${x}, ${y})`;

for (const name of ["seed42", "recusas"]) {
  test(`${name}: every event shows exactly what the fixture records`, async ({ page }) => {
    const fixture = load(name);
    const seen = await open(page);
    await page.getByTestId("fixture").selectOption(name);
    await expect(page.getByTestId("final-hash")).toHaveText(fixture.final_hash);
    const total = fixture.events.length;

    for (let frame = 0; frame <= total; frame += 1) {
      if (frame > 0) await page.getByRole("button", { name: "Avançar ▶" }).click();
      const event = fixture.events[frame - 1];
      const state = event?.state ?? fixture.initial.state;
      const shown = await screen(page);

      expect(shown.label).toContain(`Evento ${frame} de ${total}`);
      await expect(page.getByTestId("banner")).toBeInViewport();
      if (event) {
        expect(shown.current.actor).toBe(event.actor_id);
        expect(parsed(shown.current.action)).toEqual(event.action);
        expect(shown.current.outcome).toContain(
          event.result.accepted ? "Aceita" : `RECUSADA: ${event.result.reason}`,
        );
      }

      const history = fixture.events.slice(0, frame);
      expect(Object.keys(shown.agents).sort()).toEqual(Object.keys(state.actors).sort());
      for (const [id, at] of Object.entries(state.actors)) {
        const last = history.filter((e) => e.actor_id === id).at(-1);
        const held = Object.keys(state.items)
          .filter((item) => state.items[item]?.holder === id)
          .sort();
        const expected = {
          position: place(at),
          items: held.join(", ") || "nenhum",
          action: last ? last.action : "nenhuma",
          outcome: !last
            ? "sem resultado"
            : last.result.accepted
              ? "Aceita"
              : `RECUSADA: ${last.result.reason}`,
        };
        const card = shown.agents[id];
        expect(card?.position).toBe(expected.position);
        expect(card?.items).toBe(expected.items);
        expect(parsed(card?.action ?? null)).toEqual(expected.action);
        expect(card?.outcome).toContain(expected.outcome);

        await page.getByRole("button", { name: new RegExp(`^[●○] ${id}$`) }).click();
        const panel = page.getByTestId("selected");
        await expect(panel.getByRole("heading")).toHaveText(`Agente selecionado: ${id}`);
        await expect(panel.getByTestId("position")).toHaveText(expected.position);
        await expect(panel.getByTestId("items")).toHaveText(expected.items);
        await expect(panel.getByTestId("action")).toHaveText(card?.action ?? "");
        await expect(panel.getByTestId("outcome")).toContainText(expected.outcome);
      }

      for (const [id, item] of Object.entries(state.items)) {
        expect(shown.items[id]).toBe(
          item.delivered
            ? "entregue"
            : item.position
              ? `no chão ${place(item.position)}`
              : `com ${item.holder ?? ""}`,
        );
        expect(shown.inspected[id]).toBe(item.inspected);
      }
      for (const [id, task] of Object.entries(state.tasks)) {
        expect(shown.tasks[id]).toBe(task.delivered_ids.join(", ") || "nenhum");
      }

      const rejected = history.filter((e) => !e.result.accepted).length;
      expect(shown.score).toBe(`${state.score} de ${Object.keys(state.tasks).length}`);
      expect(shown.events).toBe(String(frame));
      if (frame === 0) expect(shown.rejected).toContain("N/D");
      else expect(shown.rejected).toContain(`${rejected} de ${frame} eventos`);

      const drawn = (kind: string) =>
        Object.fromEntries(shown.marks.filter((m) => m.kind === kind).map((m) => [m.id, m.cell]));
      expect(drawn("agent")).toEqual(state.actors);
      expect(drawn("item")).toEqual(
        Object.fromEntries(
          Object.entries(state.items).flatMap(([id, i]) => (i.position ? [[id, i.position]] : [])),
        ),
      );
      // Sample left of the label: that pixel must have the agent fill color.
      const circles = shown.marks
        .filter((m) => m.kind === "agent")
        .map((m) => ({ x: m.x, y: m.y - m.r * 0.65 }));
      expect(await paintedAgents(page, circles)).toEqual(circles.map(() => "31,78,153"));
    }

    await expect(page.getByTestId("status")).toHaveText("Fim da gravação.");
    await expect(page.getByTestId("stop-reason")).toContainText(fixture.stop_reason);
    expect(seen.errors).toEqual([]);
    expect(seen.requests).toEqual([demo]);
  });
}

test("a refusal is told apart without color", async ({ page }) => {
  const fixture = load("recusas");
  const refused = fixture.events.find((e) => !e.result.accepted);
  const accepted = fixture.events.find((e) => e.result.accepted);
  if (!refused || !accepted) throw new Error("fixture lacks both outcomes");
  await open(page);
  await page.getByTestId("fixture").selectOption("recusas");
  const outcome = page.getByTestId("current").getByTestId("outcome");

  await page.getByTestId("goto").fill(String(refused.seq));
  await expect(outcome).toContainText("✕ RECUSADA");
  await expect(outcome).toHaveCSS("border-top-style", "dashed");

  await page.getByTestId("goto").fill(String(accepted.seq));
  await expect(outcome).toHaveText("✓ Aceita");
  await expect(outcome).toHaveCSS("border-top-style", "solid");
});

test("timeline: back, slider, event list, play, pause and speed", async ({ page }) => {
  await page.clock.install();
  await open(page);
  const label = page.getByTestId("frame-label");
  const button = (name: string) => page.getByRole("button", { name, exact: true });

  await button("Fim ⏭").click();
  await expect(label).toContainText("Evento 19 de 19");
  await button("◀ Voltar").click();
  await expect(label).toContainText("Evento 18 de 19");
  await button("⏮ Início").click();
  await expect(button("◀ Voltar")).toBeDisabled();
  await page.getByRole("slider").fill("7");
  await expect(label).toContainText("Evento 7 de 19");
  await page.getByText("Todos os eventos").click();
  await page.getByRole("button", { name: /^12\. / }).click();
  await expect(label).toContainText("Evento 12 de 19");

  await button("⏮ Início").click();
  await button("▶ Tocar").click();
  await page.clock.runFor(1000);
  await expect(label).toContainText("Evento 1 de 19");
  await button("⏸ Pausar").click();
  await page.clock.runFor(5000);
  await expect(label).toContainText("Evento 1 de 19");

  await page.getByTestId("speed").selectOption("4");
  await button("▶ Tocar").click();
  await page.clock.runFor(250);
  await expect(label).toContainText("Evento 2 de 19");
  // Each step schedules the next one only after the screen updates.
  for (let frame = 3; frame <= 19; frame += 1) {
    await page.clock.runFor(250);
    await expect(label).toContainText(`Evento ${frame} de 19`);
  }
  await expect(button("▶ Tocar")).toBeVisible();
});

test("simulation controls are visible and disabled", async ({ page }) => {
  await open(page);
  for (const name of ["Iniciar simulação", "Pausar simulação", "Parar simulação"]) {
    await expect(page.getByRole("button", { name })).toBeVisible();
    await expect(page.getByRole("button", { name })).toBeDisabled();
  }
  await expect(page.getByText("chega em uma fase posterior")).toBeVisible();
});

const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } = devices["Pixel 7"];
const layouts = [
  { id: "celular", use: { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } },
  {
    id: "celular-estreito",
    use: { viewport: { width: 360, height: 740 }, deviceScaleFactor: 2, isMobile, hasTouch },
  },
  { id: "desktop", use: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 } },
];

for (const layout of layouts) {
  test.describe(layout.id, () => {
    test.use(layout.use);
    test("fits the screen and selects on the map", async ({ page }) => {
      const seen = await open(page);
      mkdirSync(captures, { recursive: true });
      await page.screenshot({ path: path.join(captures, `${layout.id}-inicio.png`) });

      await page.getByTestId("fixture").selectOption("recusas");
      await page.getByTestId("goto").fill("9");
      const { marks } = await screen(page);
      const target = marks.find((m) => m.kind === "agent" && m.id === "A03");
      if (!target) throw new Error("A03 is not on the map");
      const map = page.getByTestId("map");
      const at = { position: { x: target.x, y: target.y } };
      if ("hasTouch" in layout.use) await map.tap(at);
      else await map.click(at);
      await expect(page.getByTestId("selected").getByRole("heading")).toHaveText(
        "Agente selecionado: A03",
      );

      const sizes = await page.evaluate(() => ({
        overflow: document.documentElement.scrollWidth - window.innerWidth,
        smallest: Math.min(
          ...[...document.querySelectorAll("button, select, input")]
            .map((e) => e.getBoundingClientRect().height)
            .filter((h) => h > 0),
        ),
      }));
      expect(sizes.overflow).toBeLessThanOrEqual(0);
      // The range slider and buttons must stay usable with a finger.
      expect(sizes.smallest).toBeGreaterThanOrEqual(44);
      await page.evaluate(() => {
        window.scrollTo(0, 0);
      });
      await page.screenshot({ path: path.join(captures, `${layout.id}-recusa.png`) });
      await page.screenshot({
        path: path.join(captures, `${layout.id}-pagina.png`),
        fullPage: true,
        scale: "css",
      });
      await page.evaluate(() => {
        window.scrollTo(0, document.body.scrollHeight);
      });
      await expect(page.getByTestId("banner")).toBeInViewport();
      expect(seen.errors).toEqual([]);
      expect(seen.requests).toEqual([demo]);
    });
  });
}
