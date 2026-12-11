import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { GROUPS, StatTable } from "../components/StatsPanel";
import { powerColor, titleCase } from "../orders";
import type { LeaderRow, Leaderboard as Board } from "../types";

/** Records worth a trophy card, in order. */
const RECORDS: { key: string; title: string; icon: string; unit: string }[] = [
  { key: "sc_peak", title: "Biggest empire", icon: "👑", unit: "centers at once" },
  { key: "taken", title: "Conqueror", icon: "⚔️", unit: "centers taken" },
  { key: "homes_taken", title: "Home invader", icon: "🏰", unit: "home centers taken" },
  { key: "supports_others", title: "Good neighbour", icon: "🤝", unit: "supports given away" },
  { key: "ferried", title: "Admiral", icon: "⚓", unit: "convoys run" },
  { key: "convoy_seas", title: "Long haul", icon: "🌊", unit: "seas crossed by convoy" },
  { key: "dislodges", title: "Hammer", icon: "🔨", unit: "units dislodged" },
  { key: "neutrals", title: "Pioneer", icon: "🧭", unit: "neutrals claimed" },
  { key: "homes_regained", title: "Comeback", icon: "🔁", unit: "homes won back" },
  { key: "eliminations", title: "Executioner", icon: "💀", unit: "powers finished off" },
  { key: "fleets_built", title: "Shipwright", icon: "⛵", unit: "fleets built" },
];

const SUMMARY = [
  { key: "score", label: "Score", help: "1 per solo win; a draw splits 1 among the powers in it" },
  { key: "games", label: "Games", help: "Games played (started)" },
  { key: "solos", label: "Solos", help: "Solo wins" },
  { key: "draws", label: "Draws", help: "Draws shared" },
  { key: "eliminated", label: "Out", help: "Times eliminated", low: true },
  { key: "badges", label: "Badges", help: "Badges earned across all games" },
  { key: "avg_final", label: "Avg SC", help: "Average supply centers at the end of finished games", fmt: (v: number | null) => (v === null ? "—" : String(v)) },
  { key: "sc_peak", label: "Best", help: "Most supply centers held at once in any game" },
];

export default function Leaderboard() {
  const [scope, setScope] = useState<"all" | "finished">("all");
  const [board, setBoard] = useState<Board | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [group, setGroup] = useState("Overview");

  useEffect(() => {
    setError(null);
    api.get<Board>(`/stats/leaderboard?scope=${scope}`).then(setBoard).catch((e) => setError(e.message));
  }, [scope]);

  const defs = useMemo(
    () => (board?.catalog ?? []).filter((d) => d.group === group && d.key !== "sc_final" && d.key !== "sc_peak"),
    [board, group],
  );

  const records = RECORDS.filter((r) => board?.records[r.key]);

  return (
    <main className="leaderboard">
      <div className="lb-head">
        <div>
          <h2>Leaderboard</h2>
          <p className="muted small">Counted from every resolved phase. Only totals leave a game: no orders, press or targets.</p>
        </div>
        <div className="seg">
          <button className={scope === "all" ? "on" : ""} onClick={() => setScope("all")}>
            All games
          </button>
          <button className={scope === "finished" ? "on" : ""} onClick={() => setScope("finished")}>
            Finished only
          </button>
        </div>
      </div>

      {error && <p className="muted">{error}</p>}
      {!board && !error && <p className="muted">Tallying…</p>}
      {board && !board.rows.length && <div className="card empty">No {scope === "finished" ? "finished " : ""}games yet. Go stab someone.</div>}

      {board && board.rows.length > 0 && (
        <>
          <section className="card">
            <div className="chips">
              {["Overview", ...GROUPS].map((g) => (
                <button key={g} className={`chipbtn${g === group ? " on" : ""}`} onClick={() => setGroup(g)}>
                  {g}
                </button>
              ))}
            </div>
            <StatTable<LeaderRow>
              key={group}
              rows={board.rows}
              defs={group === "Overview" ? [] : defs}
              lead={group === "Overview" ? SUMMARY : [{ key: "games", label: "Games", help: "Games played" }]}
              value={(r, k) => (r[k] as number | null) ?? null}
              label={(r) => (
                <span>
                  {r.user.display_name} <span className="muted small">@{r.user.username}</span>
                </span>
              )}
              rowClass={(r) => (r.user.id === board.me ? "me" : "")}
            />
            <p className="muted small">Totals over all games. Hover a heading for what it counts; click it to sort.</p>
          </section>

          {records.length > 0 && (
            <section>
              <h3 className="lb-sub">Single-game records</h3>
              <div className="records">
                {records.map((r) => {
                  const rec = board.records[r.key];
                  return (
                    <div key={r.key} className="record card">
                      <div className="record-icon">{r.icon}</div>
                      <div className="record-body">
                        <div className="record-title">{r.title}</div>
                        <div className="record-value">
                          {rec.value} <span className="muted small">{r.unit}</span>
                        </div>
                        <div className="small">
                          {rec.user.display_name} as <span style={{ color: powerColor(rec.power) }}>●</span> {titleCase(rec.power)}
                        </div>
                        <div className="muted small">
                          {rec.game.member ? <a href={`#/game/${rec.game.id}`}>{rec.game.name}</a> : rec.game.name}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {board.rivalries.length > 0 && (
            <section>
              <h3 className="lb-sub">Grudges</h3>
              <div className="card">
                <ul className="events">
                  {board.rivalries.map((r) => (
                    <li key={`${r.taker.id}-${r.loser.id}`}>
                      <b>{r.taker.display_name}</b> has taken {r.taken} center{r.taken === 1 ? "" : "s"} from <b>{r.loser.display_name}</b>
                    </li>
                  ))}
                </ul>
              </div>
            </section>
          )}
        </>
      )}
    </main>
  );
}
