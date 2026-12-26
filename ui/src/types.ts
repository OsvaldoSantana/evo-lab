/** Shape of an `evo-viewer-fixture/1` file, written by scripts/export_viewer_fixture.py. */
export type Position = [number, number];

export interface Item {
  category: string;
  position: Position | null;
  holder: string | null;
  inspected: boolean;
  delivered: boolean;
}

export interface Task {
  destination: Position;
  recipe: Record<string, number>;
  delivered_ids: string[];
}

export interface WorldState {
  width: number;
  height: number;
  capacity: number;
  actors: Record<string, Position>;
  items: Record<string, Item>;
  tasks: Record<string, Task>;
  score: number;
}

export type Action = Record<string, unknown>;

export interface Result {
  accepted: boolean;
  reason: string;
  type: string;
}

export interface Metrics {
  score: number;
  events: number;
  rejected: number;
}

export interface Frame {
  state: WorldState;
  metrics: Metrics;
}

export interface RunEvent extends Frame {
  seq: number;
  round: number;
  actor_id: string;
  action: Action;
  result: Result;
  previous_hash: string;
  state_hash: string;
}

export interface Fixture {
  format: "evo-viewer-fixture/1";
  name: string;
  title: string;
  source: { scenario: string; plans: string };
  seed: number;
  max_rounds: number;
  stop_reason: string;
  final_hash: string;
  api_cost: number;
  initial: Frame;
  events: RunEvent[];
}
