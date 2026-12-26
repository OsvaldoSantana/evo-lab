import { useEffect, useRef, useState } from "react";
import { agentAt, computeLayout, type Layout, type Mark } from "./layout";
import { heldBy } from "./model";
import type { RunEvent, WorldState } from "./types";

interface Props {
  state: WorldState;
  event: RunEvent | null;
  selected: string;
  onSelect: (id: string) => void;
}

function label(ctx: CanvasRenderingContext2D, text: string, mark: Mark, color: string) {
  if (mark.r < 7) return;
  ctx.fillStyle = color;
  ctx.font = `bold ${Math.round(mark.r * 0.85)}px system-ui, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(text, mark.x, mark.y, mark.r * 1.9);
}

function drawAgent(ctx: CanvasRenderingContext2D, mark: Mark, props: Props) {
  const { event, selected, state } = props;
  const { x, y, r } = mark;
  ctx.fillStyle = "#1f4e99";
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
  label(ctx, mark.id, mark, "#ffffff");

  if (mark.id === selected) {
    ctx.strokeStyle = "#111111";
    ctx.lineWidth = 2;
    ctx.strokeRect(x - r - 3, y - r - 3, 2 * r + 6, 2 * r + 6);
  }
  const held = heldBy(state, mark.id).length;
  if (held > 0) {
    const badge: Mark = { ...mark, x: x - r * 0.85, y: y + r * 0.95, r: r * 0.5 };
    ctx.fillStyle = "#ffd166";
    ctx.fillRect(badge.x - badge.r, badge.y - badge.r, 2 * badge.r, 2 * badge.r);
    label(ctx, `+${held}`, badge, "#111111");
  }
  // Refusal differs by shape (dashed ring and cross), not only by color.
  if (event?.actor_id === mark.id && !event.result.accepted) {
    ctx.strokeStyle = "#b00020";
    ctx.lineWidth = 3;
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    ctx.arc(x, y, r + 4, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);
    const badge: Mark = { ...mark, x: x + r * 0.85, y: y - r * 0.85, r: r * 0.6 };
    ctx.fillStyle = "#b00020";
    ctx.beginPath();
    ctx.arc(badge.x, badge.y, badge.r, 0, Math.PI * 2);
    ctx.fill();
    label(ctx, "✕", { ...badge, r: badge.r * 1.3 }, "#ffffff");
  } else if (event?.actor_id === mark.id) {
    ctx.strokeStyle = "#0a7d32";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(x, y, r + 4, 0, Math.PI * 2);
    ctx.stroke();
  }
}

function draw(ctx: CanvasRenderingContext2D, layout: Layout, props: Props) {
  const { cell, width, height, marks } = layout;
  ctx.fillStyle = "#f7f5ef";
  ctx.fillRect(0, 0, width, height);
  ctx.strokeStyle = "#b8b2a3";
  ctx.lineWidth = 1;
  for (let cx = 0; cx < props.state.width; cx += 1) {
    for (let cy = 0; cy < props.state.height; cy += 1) {
      ctx.strokeRect(cx * cell + 0.5, cy * cell + 0.5, cell - 1, cell - 1);
      if (cell >= 48) {
        ctx.fillStyle = "#6b665a";
        ctx.font = "10px system-ui, sans-serif";
        ctx.textAlign = "left";
        ctx.textBaseline = "top";
        ctx.fillText(`${cx},${cy}`, cx * cell + 4, cy * cell + 3);
      }
    }
  }
  for (const mark of marks) {
    if (mark.kind === "task") {
      ctx.strokeStyle = "#7a3e9d";
      ctx.lineWidth = 2;
      ctx.setLineDash([8, 4]);
      ctx.strokeRect(mark.x - mark.r, mark.y - mark.r, 2 * mark.r, 2 * mark.r);
      ctx.setLineDash([]);
      ctx.fillStyle = "#7a3e9d";
      ctx.font = `bold ${Math.max(9, Math.round(cell * 0.09))}px system-ui, sans-serif`;
      ctx.textAlign = "right";
      ctx.textBaseline = "top";
      ctx.fillText(`⚑${mark.id}`, mark.x + mark.r - 2, mark.y - mark.r + 2);
    } else if (mark.kind === "item") {
      ctx.fillStyle = "#ffd166";
      ctx.fillRect(mark.x - mark.r, mark.y - mark.r, 2 * mark.r, 2 * mark.r);
      label(ctx, mark.id, mark, "#111111");
    }
  }
  for (const mark of marks) {
    if (mark.kind === "agent") drawAgent(ctx, mark, props);
  }
}

export function MapCanvas(props: Props) {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [available, setAvailable] = useState(360);
  const layout = computeLayout(props.state, available);

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const observer = new ResizeObserver(() => {
      setAvailable(element.clientWidth);
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, []);

  useEffect(() => {
    const element = canvas.current;
    const ctx = element?.getContext("2d");
    if (!element || !ctx) return;
    const ratio = window.devicePixelRatio || 1;
    element.width = Math.round(layout.width * ratio);
    element.height = Math.round(layout.height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    draw(ctx, layout, props);
  });

  return (
    <div className="map" ref={box}>
      <canvas
        ref={canvas}
        data-testid="map"
        data-marks={JSON.stringify(layout.marks)}
        role="img"
        aria-label="Mapa da grade. Posições e itens também estão listados em texto abaixo."
        style={{ width: layout.width, height: layout.height }}
        onClick={(click) => {
          const rect = click.currentTarget.getBoundingClientRect();
          const id = agentAt(layout, click.clientX - rect.left, click.clientY - rect.top);
          if (id) props.onSelect(id);
        }}
      />
    </div>
  );
}
