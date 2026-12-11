import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "../api";
import { powerAdj, titleCase } from "../orders";
import type { GameStats, StatDef, StatEvent } from "../types";
import Medal from "./Medal";
import { PowerChip } from "./bits";

export const AWARD_ICON: Record<string, string> = {
  Conqueror: "⚔️",
  "Home Invader": "🏰",
  Pioneer: "🧭",
  "Good Neighbour": "🤝",
  Admiral: "⚓",
  "Sea Legs": "🌊",
  Shipwright: "⛵",
  "Drill Sergeant": "🥁",
  Hammer: "🔨",
  Comeback: "🔁",
  Executioner: "💀",
  "Brick Wall": "🧱",
};

/** Tab groups shown as chips over the table. */
export const GROUPS = ["Centers", "Conquest", "Forces", "Navy", "Diplomacy", "Orders"];

/** Sortable table: one row per subject, one column per stat. */
export function StatTable<R>({
  rows,
  defs,
  value,
  label,
  rowClass,
  lead = [],
}: {
  rows: R[];
  defs: StatDef[];
  value: (r: R, key: string) => number | null;
  label: (r: R) => ReactNode;
  rowClass?: (r: R) => string;
  lead?: { key: string; label: string; help: string; low?: boolean; fmt?: (v: number | null) => string }[];
}) {
  const cols = [...lead, ...defs.map((d) => ({ key: d.key, label: d.label, help: d.help + (d.low_is_good ? " (lower is better)" : ""), low: d.low_is_good, fmt: undefined }))];
  const [sort, setSort] = useState<string | null>(null);
  const key = sort && cols.some((c) => c.key === sort) ? sort : cols[0]?.key;
  const sorted = [...rows].sort((a, b) => (value(b, key) ?? -1) - (value(a, key) ?? -1));
  const top = (k: string) => Math.max(0, ...rows.map((r) => value(r, k) ?? 0));
  return (
    <div className="stat-table-wrap">
      <table className="stat-table">
        <thead>
          <tr>
            <th />
            {cols.map((c) => (
              <th key={c.key} title={c.help} className={c.key === key ? "on" : ""} onClick={() => setSort(c.key)}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r, i) => (
            <tr key={i} className={rowClass?.(r) ?? ""}>
              <td className="who">{label(r)}</td>
              {cols.map((c) => {
                const v = value(r, c.key);
                const best = !c.low && v !== null && v > 0 && v === top(c.key);
                return (
                  <td key={c.key} className={`num${best ? " best" : ""}`}>
                    {c.fmt ? c.fmt(v) : v ?? "—"}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function eventText(e: StatEvent, name: (c: string) => string): ReactNode {
  const c = e.center ? name(e.center) : "";
  const P = <b>{titleCase(e.power)}</b>;
  const O = e.other ? <b>{titleCase(e.other)}</b> : null;
  if (e.kind === "take")
    return (
      <>
        ⚔️ {P} took {c} from {O}
      </>
    );
  if (e.kind === "home") {
    const adj = e.other ? powerAdj(e.other) : "";
    return (
      <>
        🏰 {P} took {c}, {/^[aeiou]/i.test(adj) ? "an" : "a"} {adj} home center
      </>
    );
  }
  if (e.kind === "regain")
    return (
      <>
        🔁 {P} won back {c}
      </>
    );
  return (
    <>
      💀 {P} was eliminated{O ? <> by {O}</> : null}
    </>
  );
}

export default function StatsPanel({
  gameId,
  phase,
  myPower,
  locName,
}: {
  gameId: number;
  phase: string | null;
  myPower: string | null;
  locName: (l: string) => string;
}) {
  const [stats, setStats] = useState<GameStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [group, setGroup] = useState("Centers");
  const [allEvents, setAllEvents] = useState(false);
  const [allAwards, setAllAwards] = useState(false);
  const [view, setView] = useState<"scores" | "badges">("scores");

  useEffect(() => {
    api.get<GameStats>(`/games/${gameId}/stats`).then(setStats).catch((e) => setError(e.message));
  }, [gameId, phase]);

  const defs = useMemo(() => stats?.catalog.filter((d) => d.group === group) ?? [], [stats, group]);
  if (error && !stats) return <p className="muted">{error}</p>;
  if (!stats) return <p className="muted">Counting…</p>;
  if (!stats.phases_played) return <p className="muted">Stats start once the first phase resolves.</p>;

  const powers = Object.keys(stats.powers);
  const who = (p: string) => stats.players[p]?.display_name;
  const events = [...stats.events].reverse().map((e) => ({ e, text: eventText(e, locName) }));
  const shown = allEvents ? events : events.slice(0, 6);

  const earnedCount = stats.badges.reduce((n, b) => n + b.powers.length, 0);
  return (
    <div className="stats-panel">
      <div className="seg stats-switch">
        <button className={view === "scores" ? "on" : ""} onClick={() => setView("scores")}>
          Scoreboard
        </button>
        <button className={view === "badges" ? "on" : ""} onClick={() => setView("badges")}>
          Badges{earnedCount > 0 && <span className="count">{earnedCount}</span>}
        </button>
      </div>
      {view === "badges" ? (
        <BadgesView stats={stats} myPower={myPower} />
      ) : (
      <>
      {stats.awards.length > 0 && (
        <section>
          <h4>Awards so far</h4>
          <ul className="awards">
            {(allAwards ? stats.awards : stats.awards.slice(0, 3)).map((a) => (
              <li key={a.title} className="award">
                <span className="award-icon">{AWARD_ICON[a.title] ?? "🏅"}</span>
                <span className="award-text">
                  <span className="award-title">{a.title}</span>
                  <span className="award-blurb">{a.blurb}</span>
                </span>
                <span className="award-who">
                  {a.powers.map((p) => (
                    <span key={p} title={who(p)}>
                      <PowerChip power={p} />
                    </span>
                  ))}
                  <span className="award-value">{a.value}</span>
                </span>
              </li>
            ))}
          </ul>
          {stats.awards.length > 3 && (
            <button className="link small more" onClick={() => setAllAwards(!allAwards)}>
              {allAwards ? "Show fewer" : `Show all ${stats.awards.length}`}
            </button>
          )}
        </section>
      )}

      <section>
        <h4>Scoreboard</h4>
        <div className="chips">
          {GROUPS.map((g) => (
            <button key={g} className={`chipbtn${g === group ? " on" : ""}`} onClick={() => setGroup(g)}>
              {g}
            </button>
          ))}
        </div>
        <StatTable
          key={group}
          rows={powers}
          defs={defs}
          value={(p, k) => stats.powers[p][k] ?? 0}
          label={(p) => (
            <span title={who(p)}>
              <PowerChip power={p} />
            </span>
          )}
          rowClass={(p) => (p === myPower ? "me" : stats.eliminated[p] ? "out" : "")}
        />
        <p className="muted small">Hover a heading for what it counts; tap it to sort.</p>
      </section>

      {events.length > 0 && (
        <section>
          <h4>Highlights</h4>
          <ul className="events">
            {shown.map(({ e, text }, i) => (
              <li key={i}>
                <span className="muted small">{e.phase.slice(0, 5)}</span> {text}
              </li>
            ))}
          </ul>
          {events.length > 6 && (
            <button className="link small" onClick={() => setAllEvents(!allEvents)}>
              {allEvents ? "Show fewer" : `Show all ${events.length}`}
            </button>
          )}
        </section>
      )}

      {stats.rivalries.length > 0 && (
        <section>
          <h4>Rivalries</h4>
          <ul className="events">
            {stats.rivalries.slice(0, 4).map((r) => (
              <li key={r.power + r.other}>
                <b>{titleCase(r.power)}</b> took {r.taken} center{r.taken === 1 ? "" : "s"} from <b>{titleCase(r.other)}</b>
              </li>
            ))}
          </ul>
        </section>
      )}
      </>
      )}
    </div>
  );
}

function BadgesView({ stats, myPower }: { stats: GameStats; myPower: string | null }) {
  const won = new Map(stats.badges.map((b) => [b.key, b.powers]));
  const earned = stats.badge_catalog.filter((d) => won.has(d.key));
  const open = stats.badge_catalog.filter((d) => !won.has(d.key));
  const who = (p: string) => stats.players[p]?.display_name;
  return (
    <>
      <section>
        <h4>Decorations awarded</h4>
        {!earned.length && <p className="muted small">No one has earned a badge yet.</p>}
        <ul className="badges">
          {earned.map((d) => (
            <li key={d.key} className={`badge-row${won.get(d.key)!.includes(myPower ?? "") ? " mine" : ""}`}>
              <Medal badge={d.key} group={d.group} size={40} />
              <span className="badge-text">
                <span className="badge-name">{d.name}</span>
                <span className="badge-help">{d.help}</span>
                <span className="badge-who">
                  {won.get(d.key)!.map((p) => (
                    <span key={p} title={who(p)}>
                      <PowerChip power={p} label={`${titleCase(p)}${who(p) ? ` · ${who(p)}` : ""}`} />
                    </span>
                  ))}
                </span>
              </span>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h4>Yet to be won</h4>
        <div className="badge-grid">
          {open.map((d) => (
            <div key={d.key} className="badge-cell" title={`${d.help}${d.at_end ? " (decided when the game ends)" : ""}`}>
              <Medal badge={d.key} group={d.group} size={34} locked />
              <span>{d.name}</span>
            </div>
          ))}
        </div>
        <p className="muted small">Hover a medal for what it takes.</p>
      </section>
    </>
  );
}
