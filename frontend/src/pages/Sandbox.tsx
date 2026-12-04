import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { PowerChip } from "../components/bits";
import MapView, { ADJ_MARK, ADJ_STYLE, type AdjacencyLine, type DrawnOrder } from "../components/MapView";
import { OrderControls, OrderSelect, useOrderEntry } from "../orderEntry";
import { describeOrder, parseOrder, prov, titleCase, type MapModel, type ConvoyOptions } from "../orders";
import { PHONE_QUERY, SheetHandle, useMedia, useSheet } from "../sheet";
import type { BoardState } from "../types";

// ------------------------------------------------------------------ adjacency

const adjCache = new Map<number, AdjacencyLine[]>();

/** Movement links for a game's map, fetched the first time the overlay is switched on. */
export function useAdjacency(gameId: number, wanted: boolean, onError: (m: string) => void) {
  const [adj, setAdj] = useState<AdjacencyLine[] | undefined>(() => adjCache.get(gameId));
  useEffect(() => {
    if (!wanted || adjCache.has(gameId)) return setAdj(adjCache.get(gameId));
    let live = true;
    api
      .get<AdjacencyLine[]>(`/games/${gameId}/adjacency`)
      .then((a) => {
        adjCache.set(gameId, a);
        if (live) setAdj(a);
      })
      .catch((e) => onError((e as Error).message));
    return () => {
      live = false;
    };
  }, [gameId, wanted]); // eslint-disable-line react-hooks/exhaustive-deps
  return adj;
}

export function AdjacencyLegend({ focus, locName, onClear }: { focus: string | null; locName: (l: string) => string; onClear: () => void }) {
  return (
    <div className="adj-legend">
      <strong>Adjacency</strong>
      {Object.entries(ADJ_STYLE).map(([t, st]) => (
        <div key={t} className="adj-row">
          <svg className="adj-swatch" width="30" height="8" aria-hidden>
            <line x1="1" y1="4" x2="29" y2="4" stroke="#15130f" strokeWidth="5" strokeLinecap="round" />
            <line x1="1" y1="4" x2="29" y2="4" stroke={st.color} strokeWidth="2.6" strokeLinecap="round" />
            {st.marks && <line x1="3" y1="4" x2="27" y2="4" stroke={ADJ_MARK} strokeWidth="1.3" strokeLinecap="round" strokeDasharray={st.marks.join(" ")} />}
          </svg>
          {st.label}
        </div>
      ))}
      <div className="adj-row">
        <svg className="adj-swatch" width="30" height="14" aria-hidden>
          <circle cx="15" cy="7" r="5" fill="#f4efe3" stroke="#d7261e" strokeWidth="2.4" />
        </svg>
        No links (map error)
      </div>
      <div className="adj-row">
        <span className="adj-coast">NC</span>
        Split coast (fleets)
      </div>
      <div className="muted small">
        {focus ? (
          <>
            Showing {locName(focus)}.{" "}
            <button className="linkish" onClick={onClear}>
              Show all
            </button>
          </>
        ) : (
          "Tap a territory to see just its links."
        )}
      </div>
    </div>
  );
}

// -------------------------------------------------------------------- sandbox

interface SandboxSnap {
  state: string;
  board: BoardState;
  possible: Record<string, Record<string, string[]>>;
  convoy?: ConvoyOptions | null;
  winner: string | null;
  last?: { phase: string; phase_label: string; orders: Record<string, string[]>; results: Record<string, string[]> };
}

interface Step {
  snap: SandboxSnap;
  orders: Record<string, string[]>;
}

/** Where a sandbox began: kept apart from `steps`, which is trimmed to the last MAX_STEPS. */
interface Origin {
  phase: string;
  label: string;
}

interface Saved {
  start: string | null;
  origin: Origin;
  steps: Step[];
  idx: number;
}

const storeKey = (gameId: number) => `entente.sandbox.${gameId}`;
const MAX_STEPS = 60;

function loadSaved(gameId: number): Saved | null {
  try {
    return JSON.parse(localStorage.getItem(storeKey(gameId)) ?? "null");
  } catch {
    return null;
  }
}

/** Same orders for every power, ignoring order and empty lists? */
function sameOrders(a: Record<string, string[]>, b: Record<string, string[]>) {
  const norm = (o: Record<string, string[]>) =>
    JSON.stringify(Object.keys(o).filter((k) => o[k]?.length).sort().map((k) => [k, [...o[k]].sort()]));
  return norm(a) === norm(b);
}

const failedFrom = (results: Record<string, string[]> | undefined, unit?: string) => {
  const res = unit ? results?.[unit] ?? [] : [];
  return res.length > 0 && !(res.length === 1 && res[0] === "");
};

interface Props {
  gameId: number;
  map: MapModel;
  /** Phase to start from (a history phase), or null for the live board. */
  startPhase: string | null;
  myPower: string | null;
  /** Pre-filled for `myPower` when starting from the live board. */
  myOrders: string[];
  adjacency?: AdjacencyLine[];
  adjToggle: ReactNode;
  onExit: () => void;
  onError: (m: string) => void;
}

export function SandboxView({ gameId, map, startPhase, myPower, myOrders, adjacency, adjToggle, onExit, onError }: Props) {
  const [steps, setSteps] = useState<Step[]>([]);
  const [idx, setIdx] = useState(0);
  const [busy, setBusy] = useState(false);
  const [adjFocus, setAdjFocus] = useState<string | null>(null);
  const [origin, setOrigin] = useState<Origin | null>(null);
  const phone = useMedia(PHONE_QUERY);
  const sheet = useSheet(phone);
  // Read at call time, so "Start over" uses your real orders as they are now.
  const mineRef = useRef({ myPower, myOrders });
  mineRef.current = { myPower, myOrders };

  const fresh = useCallback(async () => {
    const snap = await api.post<SandboxSnap>(`/games/${gameId}/sandbox`, { phase: startPhase });
    const { myPower: power, myOrders: list } = mineRef.current;
    const mine = power && !startPhase ? list.filter((o) => o !== "WAIVE") : [];
    return { snap, orders: mine.length ? { [power!]: mine } : {} } as Step;
  }, [gameId, startPhase]);

  // Start (or resume the sandbox saved for this game, if it began from the same board).
  useEffect(() => {
    let live = true;
    fresh()
      .then((first) => {
        if (!live) return;
        const saved = loadSaved(gameId);
        setOrigin({ phase: first.snap.board.phase, label: first.snap.board.phase_label });
        if (saved && saved.start === startPhase && saved.origin?.phase === first.snap.board.phase && saved.steps?.length) {
          setSteps(saved.steps);
          setIdx(Math.min(saved.idx, saved.steps.length - 1));
        } else {
          setSteps([first]);
          setIdx(0);
        }
      })
      .catch((e) => onError((e as Error).message));
    return () => {
      live = false;
    };
  }, [fresh, gameId, startPhase]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!steps.length || !origin) return;
    const saved: Saved = { start: startPhase, origin, steps, idx };
    try {
      localStorage.setItem(storeKey(gameId), JSON.stringify(saved));
    } catch {
      /* storage full: the sandbox still works, it just won't survive a reload */
    }
  }, [steps, idx, gameId, startPhase, origin]);

  const cur = steps[idx];
  const next = steps[idx + 1];
  const board = cur?.snap.board;
  const phaseType = board?.phase.slice(-1) ?? "M";
  const done = !!cur?.snap.winner;

  const po = useMemo(() => Object.assign({}, ...Object.values(cur?.snap.possible ?? {})) as Record<string, string[]>, [cur]);
  const ownerOf = useMemo(() => {
    const m = new Map<string, string>();
    for (const [power, locs] of Object.entries(cur?.snap.possible ?? {})) for (const loc of Object.keys(locs)) m.set(prov(loc), power);
    return m;
  }, [cur]);
  const flat = useMemo(() => Object.values(cur?.orders ?? {}).flat(), [cur]);

  const locName = (l: string) => map.locName(l);
  const describe = (o: string) => describeOrder(o, locName);

  /** Edit this step's orders. If they really change, steps adjudicated after it no longer follow from it. */
  const editOrders = (fn: (o: Record<string, string[]>) => Record<string, string[]>) => {
    setSteps((s) => {
      const orders = fn(s[idx].orders);
      if (sameOrders(orders, s[idx].orders)) return s;
      return [...s.slice(0, idx), { ...s[idx], orders }];
    });
  };

  const ctl = useOrderEntry({
    enabled: !!cur && !busy,
    phaseType,
    resetKey: `${idx}|${board?.phase ?? ""}`,
    po,
    convoy: cur?.snap.convoy,
    orders: flat,
    commit: (order) => {
      const p = parseOrder(order);
      const power = p.loc ? ownerOf.get(prov(p.loc)) : undefined;
      if (!power) return;
      editOrders((o) => ({ ...o, [power]: [...(o[power] ?? []).filter((x) => prov(parseOrder(x).loc ?? "") !== prov(p.loc!)), order] }));
    },
    clear: (province) => {
      const power = ownerOf.get(province);
      if (power) editOrders((o) => ({ ...o, [power]: (o[power] ?? []).filter((x) => prov(parseOrder(x).loc ?? "") !== province) }));
    },
    buildRoom: (loc) => {
      const power = ownerOf.get(prov(loc));
      if (!power || !board) return { count: 0, used: 0 };
      return { count: board.builds?.[power]?.count ?? 0, used: (cur.orders[power] ?? []).filter((o) => parseOrder(o).kind === "B").length };
    },
    locName,
    describe,
    unitLabel: (u) => map.unitLabel(u),
    onError,
  });

  const adjudicate = async () => {
    if (!cur) return;
    setBusy(true);
    try {
      const snap = await api.post<SandboxSnap>(`/games/${gameId}/sandbox`, { state: cur.snap.state, orders: cur.orders });
      setSteps((s) => [...s.slice(0, idx + 1), { snap, orders: {} }].slice(-MAX_STEPS));
      setIdx((i) => Math.min(i + 1, MAX_STEPS - 1));
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const restart = async () => {
    try {
      setSteps([await fresh()]);
      setIdx(0);
    } catch (e) {
      onError((e as Error).message);
    }
  };

  const onProvince = (p: string) => {
    // With the overlay on, a tap that isn't part of an order focuses that territory's links;
    // while ordering, the focus follows the selected unit instead.
    if (adjacency) setAdjFocus((f) => (ctl.usesClick(p) ? null : f === p ? null : p));
    if (ctl.usesClick(p)) sheet.setState("peek");
    ctl.onProvince(p);
  };

  if (!cur || !board) return <div className="center-page muted">Setting up the sandbox…</div>;

  // Orders drawn for this step: if it has already been adjudicated, mark what failed.
  const drawn: DrawnOrder[] = Object.entries(cur.orders).flatMap(([power, list]) =>
    list.map((raw) => ({ raw, power, pending: !next, failed: next ? failedFrom(next.snap.last?.results, parseOrder(raw).unit) : false })),
  );
  const powers = [...new Set([...Object.keys(cur.snap.possible), ...Object.keys(cur.orders).filter((p) => cur.orders[p].length)])].sort();
  const last = cur.snap.last;

  const hint =
    ctl.hint ??
    (done
      ? null
      : phaseType === "A"
        ? "Tap a highlighted home center to build, or a unit to disband."
        : phaseType === "R"
          ? "Tap a dislodged unit to order its retreat."
          : "Tap any unit to order it. Every power is yours here.");

  return (
    <div className="layout sandbox">
      <div className="board">
        <div className="board-head">
          <div className="phase-nav">
            <button className="icon" onClick={() => setIdx(idx - 1)} disabled={idx <= 0} aria-label="Previous sandbox phase">
              ‹
            </button>
            <div className="phase-name">
              {board.phase_label}
              <span className="tag sandbox-tag">sandbox</span>
            </div>
            <button className="icon" onClick={() => setIdx(idx + 1)} disabled={!next} aria-label="Next sandbox phase">
              ›
            </button>
          </div>
          {hint && <div className="hint">{hint}</div>}
          <div className="board-tools">
            {adjToggle}
            <button className="btn small primary" onClick={adjudicate} disabled={busy || !!done}>
              {busy ? "Adjudicating…" : next ? "Re-adjudicate" : "Adjudicate"}
            </button>
            <button className="btn small ghost" onClick={onExit}>
              Exit<span className="wide-only"> sandbox</span>
            </button>
          </div>
        </div>
        <MapView
          map={map}
          board={board}
          orders={drawn}
          highlights={ctl.highlights}
          selected={ctl.selectedProv}
          onProvinceClick={onProvince}
          focusPower={myPower}
          adjacency={adjacency}
          adjFocus={adjacency ? adjFocus ?? ctl.selectedProv : null}
        />
        {adjacency && <AdjacencyLegend focus={adjFocus} locName={locName} onClear={() => setAdjFocus(null)} />}
        <OrderControls ctl={ctl} phaseType={phaseType} unitLabel={(u) => map.unitLabel(u)} />
      </div>

      <aside className={`side${sheet.className}`} ref={sheet.ref} style={sheet.style}>
        <SheetHandle sheet={sheet} label="sandbox orders" />
        {phone && (
          <div className="sheet-title" onClick={() => sheet.setState((s) => (s === "peek" ? "half" : "peek"))}>
            Sandbox orders
            <span className="muted small">
              Step {idx + 1} of {steps.length}
            </span>
          </div>
        )}
        <div className="tabbody">
          <div className="orders-head sb-head">
            <h3 style={{ margin: 0 }}>Sandbox</h3>
            <span className="muted small">
              Step {idx + 1} of {steps.length}
            </span>
          </div>
          <p className="muted small" style={{ marginTop: 0 }}>
            Private to you. Nothing here is saved to the game or shown to other players. Started from{" "}
            {startPhase ? origin?.label ?? startPhase : "the live board"}.
          </p>
          {cur.snap.winner && <div className="banner">🏆 {titleCase(cur.snap.winner)} would win here.</div>}
          {next && <p className="small sb-note">This phase has already been adjudicated. Changing an order discards the later phases.</p>}

          {powers.map((power) => {
            const opts = cur.snap.possible[power] ?? {};
            const mine = cur.orders[power] ?? [];
            const ordered = new Set(mine.map((o) => prov(parseOrder(o).loc ?? "")));
            const unordered = phaseType === "A" ? [] : Object.keys(opts).filter((loc) => !ordered.has(prov(loc)));
            const bc = board.builds?.[power]?.count ?? 0;
            return (
              <div key={power} className="sbpower">
                <div className="sbpower-head">
                  <PowerChip power={power} />
                  {phaseType === "A" && bc !== 0 && <span className="muted small">{bc > 0 ? `${bc} build${bc > 1 ? "s" : ""}` : `disband ${-bc}`}</span>}
                </div>
                <ul className="olist">
                  {phaseType !== "A" &&
                    Object.keys(opts)
                      .sort()
                      .map((loc) => {
                        const o = mine.find((x) => prov(parseOrder(x).loc ?? "") === prov(loc));
                        const unit = (opts[loc][0] ?? "").split(" ").slice(0, 2).join(" ");
                        const failed = !!o && !!next && failedFrom(next.snap.last?.results, unit);
                        return (
                          <li key={loc} className={(o ? "" : "unset") + (failed ? " sb-failed" : "")}>
                            <button className="olink ounit" onClick={() => {
                              sheet.setState("peek");
                              ctl.setEntry({ mode: "unit", loc });
                            }}
                            title="Show on the map"
                          >
                              {map.unitLabel(unit)}
                            </button>
                            <OrderSelect
                              options={ctl.listOpts(loc)}
                              value={o}
                              label={`Order for ${map.unitLabel(unit)}`}
                              disabled={!ctl.enabled}
                              describe={describe}
                              emptyLabel={phaseType === "R" ? "No order (disbands)" : "No order (holds)"}
                              onPick={ctl.commit}
                              onClear={() => editOrders((x) => ({ ...x, [power]: (x[power] ?? []).filter((y) => y !== o) }))}
                            />
                            {failed && <span className="result">{next!.snap.last!.results[unit].join(", ")}</span>}
                          </li>
                        );
                      })}
                  {phaseType === "A" &&
                    mine.map((o) => (
                      <li key={o}>
                        <span className="olink">{describe(o)}</span>
                        <button className="x" onClick={() => editOrders((x) => ({ ...x, [power]: (x[power] ?? []).filter((y) => y !== o) }))} aria-label="Clear order">
                          ×
                        </button>
                      </li>
                    ))}
                  {!mine.length && !unordered.length && <li className="unset"><span className="olink">{phaseType === "A" ? "Tap the map to build or disband." : "Nothing to order."}</span></li>}
                </ul>
              </div>
            );
          })}
          {!powers.length && <p className="muted">Nobody has anything to order this phase. Adjudicate to move on.</p>}

          <div className="draw">
            <button className="btn small" onClick={() => editOrders(() => ({}))}>
              Clear all orders
            </button>
            <button className="btn small ghost" onClick={restart}>
              Start over
            </button>
          </div>

          {last && (
            <div className="historders">
              <h4>{last.phase_label}: what happened</h4>
              {Object.entries(last.orders).map(([power, list]) => (
                <div key={power} className="hgroup">
                  <PowerChip power={power} />
                  <ul>
                    {list.map((o) => {
                      const u = parseOrder(o).unit;
                      const res = u ? last.results[u] ?? [] : [];
                      const bad = failedFrom(last.results, u);
                      return (
                        <li key={o} className={bad ? "failed" : ""}>
                          {describe(o)}
                          {bad && <span className="result">{res.join(", ")}</span>}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
              {!Object.keys(last.orders).length && <p className="muted small">No orders were given: every unit held.</p>}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
