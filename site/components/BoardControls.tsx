import { useState } from "react";
import type { BoardState } from "./simulation";

type Props = {
  board: BoardState;
  locked: boolean;
  estimatedPickup: string | null;
  send: (command: string) => Promise<void>;
  tr: (pt: string, en: string) => string;
  translate: (value: string) => string;
};

export function BoardControls({ board, locked, estimatedPickup, send, tr, translate }: Props) {
  const [start, setStart] = useState("B2"), [heading, setHeading] = useState("E");
  const [pickup, setPickup] = useState(""), [dropoff, setDropoff] = useState("");
  const columns = "ABCDEFGH".slice(0, board.divisoes).split("");
  const lastColumn = columns[columns.length - 1];
  const rows = Array.from({ length: board.divisoes }, (_, i) => board.divisoes - i);
  const cells = rows.flatMap((row) => columns.map((column) => column + row));
  const available = cells.filter((cell) => !board.bloqueadas.includes(cell));
  const options = available.map((cell) => <option key={cell} value={cell}>{cell}</option>);
  const placeholder = <option value="">{tr("Selecione", "Select")}</option>;
  const disabled = locked || !board.pronto;

  return (
    <section className="boardControl" aria-label={tr("Missão por casas", "Board mission")}>
      <div className="boardGrid" style={{ gridTemplateColumns: `repeat(${board.divisoes}, minmax(0, 1fr))` }}>
        {cells.map((cell) => {
          const blocked = board.bloqueadas.includes(cell);
          const robot = cell === board.celula;
          const source = cell === (locked ? board.origem ?? pickup : pickup || board.origem);
          const target = cell === (locked ? board.destino ?? dropoff : dropoff || board.destino);
          const classes = [blocked && "blocked", source && "pickup", target && "dropoff", robot && "robot"].filter(Boolean).join(" ");
          const label = [cell, blocked && tr("bloqueada", "blocked"), robot && "AGV",
            source && tr("coleta", "pickup"), target && tr("entrega", "drop-off")].filter(Boolean).join(" · ");
          return <span key={cell} className={classes} aria-label={label} title={label}>{cell}</span>;
        })}
      </div>
      <p className="dashboardMuted" role="status">
        {translate(board.fase)}
        {board.celula && ` · AGV ${board.celula}`}
        {board.origem && board.destino && ` · ${board.origem} → ${board.destino}`}
      </p>
      {!board.pronto && <p className="dashboardNotice">{tr("Configure a localização, as dimensões e a garra em config/agv.json.", "Configure localization, dimensions, and claw in config/agv.json.")}</p>}
      <form onSubmit={(event) => {event.preventDefault(); void send(`referencia ${start} ${heading}`);}}>
        <div className="dashboardForm boardFields">
          <label>{tr("Casa inicial do AGV", "AGV start square")}
            <select className="dashboardSelect" disabled={disabled} value={available.includes(start) ? start : ""} onChange={(event) => setStart(event.target.value)}>{placeholder}{options}</select>
          </label>
          <label>{tr("Frente do AGV", "AGV heading")}
            <select className="dashboardSelect" disabled={disabled} value={heading} onChange={(event) => setHeading(event.target.value)}>
              <option value="E">{tr("Leste", "East")} · A → {lastColumn}</option>
              <option value="N">{tr("Norte", "North")} · 1 → {board.divisoes}</option>
              <option value="O">{tr("Oeste", "West")} · {lastColumn} → A</option>
              <option value="S">{tr("Sul", "South")} · {board.divisoes} → 1</option>
            </select>
          </label>
        </div>
        <div className="dashboardActions">
          {board.referencia_automatica && (
            <button type="button" disabled={disabled} onClick={() => void send(`referencia auto ${heading}`)}>
              {tr("Detectar posição", "Detect position")}
            </button>
          )}
          <button disabled={disabled || !available.includes(start)}>{tr("Confirmar pose inicial", "Confirm starting pose")}</button>
        </div>
        {board.referencia_automatica && (
          <p className="dashboardMuted">
            {tr("Alinhe o AGV às paredes e selecione a direção da frente. A casa detectada aparece no tabuleiro.", "Align the AGV with the walls and select its heading. The detected square appears on the board.")}
          </p>
        )}
      </form>
      <form onSubmit={(event) => {event.preventDefault(); void send(`entregar ${pickup} ${dropoff}`);}}>
        {board.localizacao === "paredes" && <p className="dashboardMuted">{tr("Coloque o cubo no centro da casa de coleta.", "Place the cube in the center of the pickup square.")}</p>}
        <div className="dashboardForm boardFields">
          <label>{tr("Casa do bloco", "Block square")}
            <select className="dashboardSelect" disabled={disabled} value={available.includes(pickup) ? pickup : ""} onChange={(event) => setPickup(event.target.value)}>{placeholder}{options}</select>
          </label>
          <label>{tr("Casa de entrega", "Delivery square")}
            <select className="dashboardSelect" disabled={disabled} value={available.includes(dropoff) ? dropoff : ""} onChange={(event) => setDropoff(event.target.value)}>{placeholder}{options}</select>
          </label>
        </div>
        <div className="dashboardActions">
          {estimatedPickup && available.includes(estimatedPickup) && <button type="button" disabled={disabled} onClick={() => setPickup(estimatedPickup)}>{tr("Usar estimativa", "Use estimate")} · {estimatedPickup}</button>}
          <button className="primary" disabled={disabled || !board.referenciado || !available.includes(pickup) || !available.includes(dropoff) || pickup === dropoff}>{tr("Coletar e entregar", "Pick up and deliver")}</button>
        </div>
      </form>
    </section>
  );
}
