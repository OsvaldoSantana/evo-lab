import { useEffect, useState } from "react";
import { MapCanvas } from "./MapCanvas";
import {
  BANNER,
  clampFrame,
  eventAt,
  frameAt,
  heldBy,
  lastEventOf,
  position,
  rejectedShare,
  stopText,
  verdict,
} from "./model";
import type { Fixture, RunEvent, WorldState } from "./types";

const SPEEDS = [0.5, 1, 2, 4];
const BASE_MS = 1000;

export function Banner() {
  return (
    <p className="banner" data-testid="banner">
      {BANNER}
    </p>
  );
}

function Action({ event }: { event: RunEvent | null }) {
  if (!event) return <span data-testid="action">nenhuma</span>;
  return <code data-testid="action">{JSON.stringify(event.action)}</code>;
}

function Outcome({ event }: { event: RunEvent | null }) {
  if (!event) {
    return (
      <span data-testid="outcome" className="outcome">
        sem resultado
      </span>
    );
  }
  const { accepted, reason } = event.result;
  return (
    <span data-testid="outcome" className={accepted ? "outcome ok" : "outcome refused"}>
      {verdict(accepted, reason)}
    </span>
  );
}

function AgentFacts({ fixture, frame, id }: { fixture: Fixture; frame: number; id: string }) {
  const { state } = frameAt(fixture, frame);
  const where = state.actors[id];
  const last = lastEventOf(fixture, id, frame);
  const items = heldBy(state, id);
  return (
    <dl>
      <dt>Posição</dt>
      <dd data-testid="position">{where ? position(where) : "N/D"}</dd>
      <dt>Itens</dt>
      <dd data-testid="items">{items.length ? items.join(", ") : "nenhum"}</dd>
      <dt>Última ação{last ? ` (evento ${last.seq})` : ""}</dt>
      <dd>
        <Action event={last} />
      </dd>
      <dt>Resultado</dt>
      <dd>
        <Outcome event={last} />
      </dd>
    </dl>
  );
}

function ItemList({ state }: { state: WorldState }) {
  return (
    <ul className="plain">
      {Object.entries(state.items).map(([id, item]) => (
        <li key={id} data-testid={`item-${id}`}>
          <b>{id}</b> categoria {item.category}:{" "}
          <span data-testid="where">
            {item.delivered
              ? "entregue"
              : item.position
                ? `no chão ${position(item.position)}`
                : `com ${item.holder ?? "N/D"}`}
          </span>
          {item.inspected ? ", inspecionado" : ", não inspecionado"}
        </li>
      ))}
    </ul>
  );
}

function TaskList({ state }: { state: WorldState }) {
  return (
    <ul className="plain">
      {Object.entries(state.tasks).map(([id, task]) => (
        <li key={id} data-testid={`task-${id}`}>
          <b>⚑ {id}</b> destino {position(task.destination)}, receita{" "}
          {Object.entries(task.recipe)
            .map(([category, count]) => `${count}×${category}`)
            .join(" + ")}
          ; entregues:{" "}
          <span data-testid="delivered">
            {task.delivered_ids.length ? task.delivered_ids.join(", ") : "nenhum"}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function App({ fixtures }: { fixtures: [Fixture, ...Fixture[]] }) {
  const [name, setName] = useState(fixtures[0].name);
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [chosen, setChosen] = useState("");

  const fixture = fixtures.find((f) => f.name === name) ?? fixtures[0];
  const total = fixture.events.length;
  const { state, metrics } = frameAt(fixture, frame);
  const event = eventAt(fixture, frame);
  const actors = Object.keys(state.actors).sort();
  const selected = actors.includes(chosen) ? chosen : (actors[0] ?? "");
  const running = playing && frame < total;

  useEffect(() => {
    if (!running) return;
    const timer = window.setTimeout(() => {
      setFrame(frame + 1);
      if (frame + 1 >= total) setPlaying(false);
    }, BASE_MS / speed);
    return () => {
      window.clearTimeout(timer);
    };
  }, [running, frame, speed, total]);

  const goTo = (index: number) => {
    setPlaying(false);
    setFrame(clampFrame(fixture, index));
  };

  const togglePlay = () => {
    if (running) {
      setPlaying(false);
    } else {
      if (frame >= total) setFrame(0);
      setPlaying(true);
    }
  };

  return (
    <>
      <Banner />
      <header>
        <h1>EVO · Observatório (protótipo)</h1>
        <label>
          Gravação{" "}
          <select
            data-testid="fixture"
            value={fixture.name}
            onChange={(change) => {
              setName(change.target.value);
              setPlaying(false);
              setFrame(0);
              setChosen("");
            }}
          >
            {fixtures.map((f) => (
              <option key={f.name} value={f.name}>
                {f.title}
              </option>
            ))}
          </select>
        </label>
      </header>

      <main>
        <div className="column stage">
          <section aria-label="Mapa">
            <MapCanvas state={state} event={event} selected={selected} onSelect={setChosen} />
            <p className="legend">
              Círculo: agente (toque para selecionar). Quadrado amarelo: item no chão. +n: itens
              carregados. ⚑ tracejado: destino de tarefa. Anel contínuo: ação aceita. Anel
              tracejado com ✕: ação recusada.
            </p>
          </section>

          <section aria-label="Linha do tempo" className="timeline">
            <p data-testid="frame-label" aria-live="polite">
              Evento {frame} de {total}
              {event ? ` · rodada ${event.round}` : " · estado inicial"}
            </p>
            <div className="buttons">
              <button type="button" onClick={() => { goTo(0); }} disabled={frame === 0}>
                ⏮ Início
              </button>
              <button type="button" onClick={() => { goTo(frame - 1); }} disabled={frame === 0}>
                ◀ Voltar
              </button>
              <button type="button" onClick={togglePlay}>
                {running ? "⏸ Pausar" : "▶ Tocar"}
              </button>
              <button type="button" onClick={() => { goTo(frame + 1); }} disabled={frame === total}>
                Avançar ▶
              </button>
              <button type="button" onClick={() => { goTo(total); }} disabled={frame === total}>
                Fim ⏭
              </button>
            </div>
            <input
              type="range"
              aria-label="Posição na linha do tempo"
              min={0}
              max={total}
              value={frame}
              onChange={(change) => { goTo(Number(change.target.value)); }}
            />
            <div className="fields">
              <label>
                Ir ao evento{" "}
                <input
                  type="number"
                  data-testid="goto"
                  inputMode="numeric"
                  min={0}
                  max={total}
                  value={frame}
                  onChange={(change) => { goTo(Number(change.target.value)); }}
                />
              </label>
              <label>
                Velocidade do replay{" "}
                <select
                  data-testid="speed"
                  value={speed}
                  onChange={(change) => { setSpeed(Number(change.target.value)); }}
                >
                  {SPEEDS.map((value) => (
                    <option key={value} value={value}>
                      {String(value).replace(".", ",")}×
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </section>

          <section aria-label="Evento atual" data-testid="current">
            <h2>Evento atual</h2>
            {event ? (
              <>
                <p>
                  Agente <b data-testid="actor">{event.actor_id}</b>
                </p>
                <p>
                  <Action event={event} />
                </p>
                <p>
                  <Outcome event={event} />
                </p>
              </>
            ) : (
              <p>Nenhum evento executado ainda.</p>
            )}
          </section>
        </div>

        <div className="column">
          <section aria-label="Agente selecionado" data-testid="selected">
            <h2>Agente selecionado: {selected}</h2>
            <AgentFacts fixture={fixture} frame={frame} id={selected} />
          </section>

          <section aria-label="Métricas">
            <h2>Métricas até este evento</h2>
            <dl>
              <dt>Escore (tarefas concluídas)</dt>
              <dd data-testid="score">
                {metrics.score} de {Object.keys(state.tasks).length}
              </dd>
              <dt>Eventos</dt>
              <dd data-testid="events">{metrics.events}</dd>
              <dt>Proporção de recusadas</dt>
              <dd data-testid="rejected">{rejectedShare(metrics.rejected, metrics.events)}</dd>
              <dt>Custo de API</dt>
              <dd data-testid="cost">US$ {fixture.api_cost} (nenhum modelo é chamado)</dd>
              <dt>Tokens e latência de modelo</dt>
              <dd>N/D</dd>
              <dt>Comunicação e memória</dt>
              <dd>N/D</dd>
            </dl>
          </section>

          <section aria-label="Status">
            <h2>Status</h2>
            <p data-testid="status">
              {frame === total
                ? "Fim da gravação."
                : running
                  ? "Reproduzindo a gravação."
                  : "Replay pausado."}
            </p>
            <p data-testid="stop-reason">
              Razão de parada da execução gravada (após o evento {total}):{" "}
              {stopText(fixture.stop_reason)}.
            </p>
          </section>

          <section aria-label="Agentes">
            <h2>Agentes</h2>
            <div className="agents">
              {actors.map((id) => (
                <article key={id} data-testid={`agent-${id}`} data-selected={id === selected}>
                  <button type="button" aria-pressed={id === selected} onClick={() => { setChosen(id); }}>
                    {id === selected ? "● " : "○ "}
                    {id}
                  </button>
                  <AgentFacts fixture={fixture} frame={frame} id={id} />
                </article>
              ))}
            </div>
          </section>

          <section aria-label="Itens e tarefas">
            <h2>Itens</h2>
            <ItemList state={state} />
            <h2>Tarefas</h2>
            <TaskList state={state} />
          </section>

          <section aria-label="Controle da simulação">
            <h2>Controle da simulação</h2>
            <fieldset disabled>
              <button type="button">Iniciar simulação</button>
              <button type="button">Pausar simulação</button>
              <button type="button">Parar simulação</button>
            </fieldset>
            <p>
              Desativado: o controle da simulação chega em uma fase posterior. Esta tela apenas
              reproduz uma gravação.
            </p>
          </section>

          <details>
            <summary>Todos os eventos</summary>
            <ol className="events">
              {fixture.events.map((e) => (
                <li key={e.seq}>
                  <button
                    type="button"
                    aria-current={e.seq === frame ? "step" : undefined}
                    onClick={() => { goTo(e.seq); }}
                  >
                    {e.seq}. {e.actor_id} {e.result.type} {e.result.accepted ? "✓" : "✕ recusada"}
                  </button>
                </li>
              ))}
            </ol>
          </details>

          <footer>
            Seed {fixture.seed}, limite de {fixture.max_rounds} rodadas, cenário{" "}
            {fixture.source.scenario}, planos {fixture.source.plans}. Hash final gravado:{" "}
            <code data-testid="final-hash">{fixture.final_hash}</code>
          </footer>
        </div>
      </main>
    </>
  );
}
