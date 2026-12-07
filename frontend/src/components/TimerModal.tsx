import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../api";
import { deadlineLabel, durationLabel, PHASE_LENGTHS } from "../orders";
import type { GameDetail } from "../types";

interface Props {
  game: GameDetail;
  skew: number;
  onClose: () => void;
  onChange: (g: GameDetail) => void;
  onError: (m: string) => void;
}

/** `YYYY-MM-DDTHH:mm` in the viewer's local time, for <input type="datetime-local">. */
function toLocalInput(d: Date): string {
  const p = (n: number) => n.toString().padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

const NUDGES = [
  { label: "−1h", minutes: -60 },
  { label: "+1h", minutes: 60 },
  { label: "+6h", minutes: 360 },
  { label: "+12h", minutes: 720 },
  { label: "+24h", minutes: 1440 },
];

function LengthSelect({ value, onChange, empty }: { value: number | null; onChange: (v: number | null) => void; empty: string }) {
  const options = PHASE_LENGTHS.some((d) => d.value === value) || value === null ? PHASE_LENGTHS : [...PHASE_LENGTHS, { label: durationLabel(value), value }];
  return (
    <select value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
      <option value="">{empty}</option>
      {options.map((d) => (
        <option key={d.value} value={d.value}>
          {d.label}
        </option>
      ))}
    </select>
  );
}

export default function TimerModal({ game, skew, onClose, onChange, onError }: Props) {
  const active = game.status === "active";
  const current = game.deadline_at ? new Date(game.deadline_at) : null;
  const [at, setAt] = useState(toLocalInput(current ?? new Date(Date.now() + skew + 24 * 3600_000)));
  useEffect(() => {
    if (game.deadline_at) setAt(toLocalInput(new Date(game.deadline_at)));
  }, [game.deadline_at]);
  const [weekday, setWeekday] = useState<number | null>(game.deadline_minutes);
  const [weekend, setWeekend] = useState<number | null>(game.weekend_deadline_minutes);
  const [retreat, setRetreat] = useState<number | null>(game.retreat_deadline_minutes);
  const [build, setBuild] = useState<number | null>(game.build_deadline_minutes);
  const [busy, setBusy] = useState(false);

  const send = async (body: Record<string, unknown>) => {
    setBusy(true);
    try {
      onChange(await api.post<GameDetail>(`/games/${game.id}/timer`, body));
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const schedule = {
    deadline_minutes: weekday,
    weekend_deadline_minutes: weekday ? weekend : null,
    retreat_deadline_minutes: weekday ? retreat : null,
    build_deadline_minutes: weekday ? build : null,
  };
  const defaultsChanged = (Object.keys(schedule) as (keyof typeof schedule)[]).some((k) => schedule[k] !== game[k]);

  return createPortal(
    <div className="modal-bg" onClick={onClose}>
      <div className="modal card timer-modal" onClick={(e) => e.stopPropagation()}>
        <h2>Move timer</h2>

        {active && (
          <section>
            <h3>This phase · {game.phase_label}</h3>
            <p className="muted small">
              {current ? <>Deadline: {current.toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</> : "No clock — resolves when everyone is ready."}
            </p>
            <div className="row wrap">
              {NUDGES.filter((n) => current || n.minutes > 0).map((n) => (
                <button key={n.label} className="btn small" disabled={busy} onClick={() => send({ extend_minutes: n.minutes, phase: game.phase })}>
                  {current ? n.label : n.label.replace("+", "")}
                </button>
              ))}
              {current && (
                <button className="btn small ghost" disabled={busy} onClick={() => send({ deadline_at: null, phase: game.phase })}>
                  Stop clock
                </button>
              )}
            </div>
            <div className="row wrap" style={{ marginTop: 10 }}>
              <input type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} style={{ flex: 1, minWidth: 190 }} />
              <button className="btn small" disabled={busy || !at} onClick={() => send({ deadline_at: new Date(at).toISOString(), phase: game.phase })}>
                Set deadline
              </button>
            </div>
          </section>
        )}

        <section>
          <h3>{active ? "Next phase only" : "First phase only"}</h3>
          <LengthSelect
            value={game.next_deadline_minutes}
            onChange={(v) => send({ next_deadline_minutes: v })}
            empty={`Use the schedule (${deadlineLabel(game)})`}
          />
          <p className="muted small">A one-off length; the schedule takes over again afterwards.</p>
        </section>

        <section>
          <h3>Schedule</h3>
          <label>
            Movement · weekdays
            <LengthSelect value={weekday} onChange={setWeekday} empty="No clock — resolve when everyone's ready" />
          </label>
          {weekday && (
            <label>
              Movement · weekends
              <LengthSelect value={weekend} onChange={setWeekend} empty="Same as weekdays" />
              <small className="muted">For phases that start on Saturday or Sunday ({game.timezone}).</small>
            </label>
          )}
          {weekday && (
            <label>
              Retreats
              <LengthSelect value={retreat} onChange={setRetreat} empty="Same as movement" />
            </label>
          )}
          {weekday && (
            <label>
              Builds
              <LengthSelect value={build} onChange={setBuild} empty="Same as movement" />
            </label>
          )}
          <div className="row end">
            <button
              className="btn primary small"
              disabled={busy || !defaultsChanged}
              onClick={() => send(schedule)}
            >
              Save schedule
            </button>
          </div>
          <p className="muted small">Applies from the next phase. Use the controls above to change the current one.</p>
        </section>

        {game.deadline_minutes !== null && (
          <section>
            <h3>Missed orders</h3>
            <select
              value={game.missed_orders}
              disabled={busy}
              onChange={(e) => send({ missed_orders: e.target.value })}
            >
              <option value="process">Resolve at the deadline anyway (their units hold)</option>
              <option value="wait">Wait for anyone who hasn't entered orders</option>
            </select>
            <p className="muted small">
              When waiting, an overdue phase resolves as soon as everyone has saved orders or marked ready. Applies right away,
              including to a phase that is already overdue.
            </p>
          </section>
        )}

        <div className="row end">
          <button className="btn ghost" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
