import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import { Countdown, PowerChip, Toast } from "../components/bits";
import FormingRoom from "../components/FormingRoom";
import MapView, { type DrawnOrder } from "../components/MapView";
import PowersPanel from "../components/PowersPanel";
import PressPanel from "../components/PressPanel";
import StatsPanel from "../components/StatsPanel";
import TimerModal from "../components/TimerModal";
import { useLive } from "../live";
import { OrderControls, OrderSelect, useOrderEntry } from "../orderEntry";
import { describeOrder, parseOrder, powerAdj, prov, titleCase, useMap } from "../orders";
import type { GameDetail, HistoryPhase, Message, UserBrief } from "../types";
import DeleteGameModal from "../components/DeleteGameModal";
import { PHONE_QUERY, SheetHandle, useMedia, useSheet } from "../sheet";
import { AdjacencyLegend, SandboxView, useAdjacency } from "./Sandbox";

type Tab = "orders" | "press" | "powers" | "history" | "stats";
const NO_ORDERS: Record<string, string[]> = {};

export default function GamePage({ gameId, me }: { gameId: number; me: UserBrief }) {
  const [game, setGame] = useState<GameDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [orders, setOrders] = useState<string[]>([]);
  const [tab, setTab] = useState<Tab>("orders");
  const [unread, setUnread] = useState(0);
  const [viewPhase, setViewPhase] = useState<string | null>(null);
  const [hist, setHist] = useState<HistoryPhase | null>(null);
  const [saving, setSaving] = useState(false);
  const [skew, setSkew] = useState(0);
  const phaseRef = useRef<string | null>(null);
  const map = useMap(game && game.status !== "forming" ? `/games/${gameId}/map` : null);
  const locName = (l: string) => (map ? map.locName(l) : l);
  const unitLabel = (u: string) => (map ? map.unitLabel(u) : u);
  const describe = (o: string) => describeOrder(o, locName);

  const load = useCallback(async () => {
    try {
      const g = await api.get<GameDetail>(`/games/${gameId}`);
      setSkew(new Date(g.server_time).getTime() - Date.now());
      setGame(g);
      setOrders(g.my_orders ?? []);
      if (phaseRef.current && phaseRef.current !== g.phase) setViewPhase(null);
      phaseRef.current = g.phase;
    } catch (e) {
      const status = (e as { status?: number }).status;
      if (status === 403 || status === 404) setNotFound(true);
      else setError((e as Error).message);
    }
  }, [gameId]);

  const loadMessages = useCallback(() => {
    api.get<Message[]>(`/games/${gameId}/messages`).then(setMessages).catch(() => {});
  }, [gameId]);

  useEffect(() => {
    load();
    loadMessages();
  }, [load, loadMessages]);

  useLive(
    (e) => {
      if (e.type === "reconnected") {
        load();
        loadMessages();
      }
      if (e.type === "game" && e.game_id === gameId) {
        if (e.event === "deleted") location.hash = "#/";
        else {
          load();
          if (e.event === "started" || e.event === "finished" || e.event === "processed") loadMessages();
        }
      }
      if (e.type === "message" && e.game_id === gameId) setMessages((m) => (m.some((x) => x.id === e.message.id) ? m : [...m, e.message]));
    },
    [gameId, load, loadMessages],
  );

  // ---- history
  useEffect(() => {
    if (!viewPhase) return setHist(null);
    api.get<HistoryPhase>(`/games/${gameId}/history/${viewPhase}`).then(setHist).catch((e) => setError(e.message));
  }, [viewPhase, gameId]);

  const sendMessage = async (to: string, body: string) => {
    try {
      const m = await api.post<Message>(`/games/${gameId}/messages`, { to, body });
      setMessages((list) => (list.some((x) => x.id === m.id) ? list : [...list, m]));
    } catch (e) {
      setError((e as Error).message);
      throw e;
    }
  };

  const board = game?.board;
  const myPower = game?.my_power ?? null;
  const po = game?.possible_orders ?? NO_ORDERS;
  const phaseType = board?.phase.slice(-1) ?? "M";
  const active = game?.status === "active";
  const viewingHistory = !!viewPhase;
  const buildCount = myPower && board ? board.builds?.[myPower]?.count ?? 0 : 0;

  const save = async (next: string[]) => {
    const prev = orders;
    setOrders(next);
    setSaving(true);
    try {
      const r = await api.post<{ orders: string[] }>(`/games/${gameId}/orders`, { orders: next });
      setOrders(r.orders);
    } catch (e) {
      setOrders(prev);
      setError((e as Error).message);
      load();
    } finally {
      setSaving(false);
    }
  };

  const commitOrder = (order: string) => {
    const p = parseOrder(order);
    const key = p.kind === "WAIVE" ? null : prov(p.loc!);
    const next = key ? orders.filter((o) => parseOrder(o).kind === "WAIVE" || prov(parseOrder(o).loc!) !== key) : [...orders];
    next.push(order);
    save(next);
  };

  const clearOrder = (key: string) => save(orders.filter((o) => (parseOrder(o).kind === "WAIVE" ? key !== "WAIVE" : prov(parseOrder(o).loc!) !== key)));
  const removeOneWaive = () => {
    const i = orders.indexOf("WAIVE");
    if (i >= 0) save(orders.filter((_, j) => j !== i));
  };

  const [sandbox, setSandbox] = useState<{ phase: string | null } | null>(null);
  const [showAdj, setShowAdj] = useState(false);
  const [adjFocus, setAdjFocus] = useState<string | null>(null);
  const adjacency = useAdjacency(gameId, showAdj, setError);
  const phone = useMedia(PHONE_QUERY);
  const sheet = useSheet(phone);
  // On a phone the side panel is a bottom sheet over the map: anything aimed at the map tucks it away.
  const showMap = () => sheet.setState("peek");
  const openTab = (t: Tab) => {
    if (phone && t === tab && sheet.state !== "peek") sheet.setState("peek");
    else if (phone) sheet.setState((s) => (t === "press" ? "full" : s === "peek" ? "half" : s));
    setTab(t);
  };

  const ctl = useOrderEntry({
    enabled: active && !viewingHistory && !!myPower && !sandbox,
    phaseType,
    resetKey: board?.phase ?? "",
    po,
    convoy: game?.convoy,
    orders,
    commit: commitOrder,
    clear: clearOrder,
    buildRoom: () => ({ count: buildCount, used: orders.filter((o) => parseOrder(o).kind === "B" || o === "WAIVE").length }),
    locName,
    describe,
    unitLabel,
    onError: setError,
  });
  const onProvince = (p: string) => {
    // With the overlay on, a tap that isn't part of an order focuses that territory's links;
    // while ordering, the focus follows the selected unit instead.
    if (showAdj) setAdjFocus((f) => (ctl.usesClick(p) ? null : f === p ? null : p));
    if (ctl.usesClick(p)) showMap();
    ctl.onProvince(p);
  };

  if (notFound)
    return (
      <div className="center-page">
        <div className="card narrow">
          <h2>Game not found</h2>
          <p className="muted">It may have been deleted, or you're not a member. Ask for the invite link.</p>
          <a className="btn" href="#/">
            Back to lobby
          </a>
        </div>
      </div>
    );
  if (!game) return <div className="center-page muted">Loading game…</div>;

  if (game.status === "forming")
    return (
      <div className="page">
        <TopBar game={game} skew={skew} onChange={setGame} onError={setError} />
        <FormingRoom game={game} meId={me.id} messages={messages} onChange={setGame} onSend={sendMessage} onError={setError} />
        <Toast text={error} onClose={() => setError(null)} />
      </div>
    );

  if (!map) return <div className="center-page muted">Loading map…</div>;
  const shownBoard = hist ?? board!;
  const drawn: DrawnOrder[] = hist
    ? Object.entries(hist.orders).flatMap(([power, list]) =>
        (list ?? []).map((raw) => {
          const p = parseOrder(raw);
          const res = p.unit ? hist.results[p.unit] ?? [] : [];
          return { raw, power, failed: res.length > 0 && !(res.length === 1 && res[0] === "") };
        }),
      )
    : myPower
      ? orders.map((raw) => ({ raw, power: myPower, pending: true }))
      : [];

  const history = game.history ?? [];
  const histIdx = viewPhase ? history.indexOf(viewPhase) : history.length;
  const step = (d: number) => {
    const i = Math.min(Math.max(histIdx + d, 0), history.length);
    setViewPhase(i >= history.length ? null : history[i]);
    ctl.reset();
  };

  const me_ = game.players.find((p) => p.user_id === me.id);
  const iNeed = !!me_?.needs_orders;
  const waiting = game.players.filter((p) => p.needs_orders && !p.ready && p.user_id !== me.id);

  const toggleReady = async () => {
    try {
      const g = await api.post<GameDetail>(`/games/${gameId}/ready`, { ready: !game.ready });
      setGame(g);
      setOrders(g.my_orders ?? []);
      phaseRef.current = g.phase;
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const toggleDraw = async () => {
    try {
      setGame(await api.post<GameDetail>(`/games/${gameId}/draw`, { vote: !game.draw_vote }));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const hint = (() => {
    if (viewingHistory || !active || !myPower) return null;
    if (phaseType === "A") {
      if (buildCount > 0) return `Tap a highlighted home center to build (${buildCount} available).`;
      if (buildCount < 0) return `Tap ${-buildCount} of your units to disband.`;
      return null;
    }
    if (ctl.hint) return ctl.hint;
    if (iNeed) return phaseType === "R" ? "Tap a dislodged unit to order its retreat." : "Tap one of your units to give it an order.";
    return null;
  })();

  return (
    <div className="page game">
      <TopBar game={game} skew={skew} onChange={setGame} onError={setError} />
      {map?.geo.notice && <div className="banner">{map.geo.notice}</div>}
      {game.result && (
        <div className="banner">
          {game.result.type === "solo" ? (
            <>
              🏆 <strong>{titleCase(game.result.powers[0])}</strong> wins with a solo victory!
            </>
          ) : (
            <>
              🤝 Draw shared by {game.result.powers.map((p) => titleCase(p)).join(", ")}.
            </>
          )}
        </div>
      )}
      {sandbox ? (
        <SandboxView
          gameId={gameId}
          map={map}
          startPhase={sandbox.phase}
          myPower={myPower}
          myOrders={!sandbox.phase ? orders : []}
          adjacency={showAdj ? adjacency : undefined}
          adjToggle={<AdjToggle on={showAdj} onClick={() => setShowAdj((v) => !v)} />}
          onExit={() => setSandbox(null)}
          onError={setError}
        />
      ) : (
      <div className="layout">
        <div className="board">
          <div className="board-head">
            <div className="phase-nav">
              <button className="icon" onClick={() => step(-1)} disabled={histIdx <= 0} aria-label="Previous phase">
                ‹
              </button>
              <div className="phase-name">
                {shownBoard.phase_label}
                {viewingHistory && <span className="tag">history</span>}
              </div>
              <button className="icon" onClick={() => step(1)} disabled={!viewingHistory} aria-label="Next phase">
                ›
              </button>
              {viewingHistory && (
                <button className="btn small" onClick={() => setViewPhase(null)}>
                  Back to now
                </button>
              )}
            </div>
            {hint && <div className="hint">{hint}</div>}
            <div className="board-tools">
              <AdjToggle on={showAdj} onClick={() => setShowAdj((v) => !v)} />
              <button
                className="btn small"
                onClick={() => {
                  ctl.reset();
                  setSandbox({ phase: viewPhase });
                }}
                title="Try out moves for every power on a private copy of this board"
              >
                Sandbox
              </button>
            </div>
          </div>
          <MapView
            map={map}
            board={shownBoard}
            orders={drawn}
            highlights={ctl.highlights}
            selected={ctl.selectedProv}
            onProvinceClick={onProvince}
          focusPower={myPower}
            adjacency={showAdj ? adjacency : undefined}
            adjFocus={showAdj ? adjFocus ?? ctl.selectedProv : null}
          />
          {showAdj && <AdjacencyLegend focus={adjFocus} locName={locName} onClear={() => setAdjFocus(null)} />}
          {!viewingHistory && <OrderControls ctl={ctl} phaseType={phaseType} unitLabel={unitLabel} />}
        </div>

        <aside className={`side${sheet.className}`} ref={sheet.ref} style={sheet.style}>
          <SheetHandle sheet={sheet} label="panel" />
          <nav className="tabs">
            {(["orders", "press", "powers", "history", "stats"] as Tab[]).map((t) => (
              <button key={t} className={tab === t ? "on" : ""} onClick={() => openTab(t)}>
                {t === "orders" ? "Orders" : t === "press" ? "Press" : t === "powers" ? "Powers" : t === "history" ? "History" : "Stats"}
                {t === "press" && unread > 0 && (tab !== "press" || (phone && sheet.state === "peek")) && <span className="badge">{unread}</span>}
              </button>
            ))}
          </nav>
          <div className="tabbody">
            <div style={{ display: tab === "orders" ? "block" : "none" }}>
              <OrdersTab
                game={game}
                orders={orders}
                po={po}
                buildCount={buildCount}
                phaseType={phaseType}
                saving={saving}
                iNeed={iNeed}
                waiting={waiting.map((w) => w.power!).filter(Boolean)}
                describe={describe}
                unitLabel={unitLabel}
                onSelect={(loc) => {
                  setViewPhase(null);
                  showMap();
                  ctl.setEntry({ mode: "unit", loc });
                }}
                listOpts={ctl.listOpts}
                canEdit={ctl.enabled}
                onPick={commitOrder}
                onClear={clearOrder}
                onWaive={() => commitOrder("WAIVE")}
                onUnwaive={removeOneWaive}
                onReady={toggleReady}
                onDraw={toggleDraw}
              />
            </div>
            <div style={{ display: tab === "press" ? "block" : "none" }} className="fill">
              <PressPanel game={game} messages={messages} onSend={sendMessage} onUnread={setUnread} active={tab === "press" && !(phone && sheet.state === "peek")} />
            </div>
            {tab === "powers" && <PowersPanel game={game} board={shownBoard} />}
            {tab === "stats" && <StatsPanel gameId={gameId} phase={game.phase} myPower={game.my_power} locName={locName} />}
            {tab === "history" && (
              <div className="histlist">
                {!history.length && <p className="muted">Nothing has happened yet.</p>}
                {[...history].reverse().map((h) => (
                  <button
                    key={h}
                    className={`histitem${viewPhase === h ? " on" : ""}`}
                    onClick={() => {
                      setViewPhase(h);
                      ctl.reset();
                      showMap();
                    }}
                  >
                    {h}
                    <span className="muted small">{labelOf(h)}</span>
                  </button>
                ))}
                {hist && <HistoryOrders hist={hist} describe={describe} />}
              </div>
            )}
          </div>
        </aside>
      </div>
      )}
      <Toast text={error} onClose={() => setError(null)} />
    </div>
  );
}

function AdjToggle({ on, onClick }: { on: boolean; onClick: () => void }) {
  return (
    <button className={`btn small${on ? " on" : ""}`} onClick={onClick} title="Show which territories border each other">
      Adjacency
    </button>
  );
}

const SEASON: Record<string, string> = { S: "Spring", F: "Fall", W: "Winter" };
const PTYPE: Record<string, string> = { M: "Movement", R: "Retreats", A: "Adjustments" };
const labelOf = (h: string) => `${SEASON[h[0]] ?? ""} ${h.slice(1, 5)} ${PTYPE[h[5]] ?? ""}`;

function TopBar({
  game,
  skew,
  onChange,
  onError,
}: {
  game: GameDetail;
  skew: number;
  onChange: (g: GameDetail) => void;
  onError: (m: string) => void;
}) {
  const [timer, setTimer] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const phone = useMedia(PHONE_QUERY);
  const canTimer = game.can_admin && game.status !== "finished";
  const canDelete = game.can_admin;
  return (
    <header className="topbar">
      <a href="#/" className="back" aria-label="Back to lobby">
        {phone ? "‹" : "‹ Games"}
      </a>
      <div className="title">
        <strong>{game.name}</strong>
        {game.status === "active" && <span className="muted"> · {game.phase_label}</span>}
      </div>
      <div className="right">
        {game.status === "active" && <Countdown deadline={game.deadline_at} skew={skew} waits={game.missed_orders === "wait"} />}
        {!phone && canTimer && (
          <button className="btn ghost small" onClick={() => setTimer(true)} title="Adjust the move timer">
            Timer
          </button>
        )}
        {!phone && canDelete && (
          <button className="btn ghost small danger" onClick={() => setDeleting(true)} title="Delete this game for everyone">
            Delete game
          </button>
        )}
        {game.my_power && <PowerChip power={game.my_power} />}
        {phone && (canTimer || canDelete) && (
          <TopMenu>
            {canTimer && <button onClick={() => setTimer(true)}>Move timer…</button>}
            {canDelete && (
              <button className="danger" onClick={() => setDeleting(true)}>
                Delete game…
              </button>
            )}
          </TopMenu>
        )}
      </div>
      {deleting && <DeleteGameModal game={game} onClose={() => setDeleting(false)} onError={onError} />}
      {timer && <TimerModal game={game} skew={skew} onClose={() => setTimer(false)} onChange={onChange} onError={onError} />}
    </header>
  );
}

/** A "⋯" button with a drop-down of actions; a tap anywhere else or a pick closes it. */
function TopMenu({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: PointerEvent) => ref.current?.contains(e.target as Node) || setOpen(false);
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [open]);
  return (
    <div className="menu-wrap" ref={ref}>
      <button className="btn ghost small" aria-label="More actions" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        ⋯
      </button>
      {open && (
        <div className="menu" role="menu" onClick={() => setOpen(false)}>
          {children}
        </div>
      )}
    </div>
  );
}

function HistoryOrders({ hist, describe }: { hist: HistoryPhase; describe: (o: string) => string }) {
  return (
    <div className="historders">
      {Object.entries(hist.orders)
        .filter(([, l]) => l && l.length)
        .map(([power, list]) => (
          <div key={power} className="hgroup">
            <PowerChip power={power} />
            <ul>
              {list.map((o) => {
                const p = parseOrder(o);
                const res = p.unit ? hist.results[p.unit] ?? [] : [];
                return (
                  <li key={o} className={res.length ? "failed" : ""}>
                    {describe(o)}
                    {res.length > 0 && <span className="result">{res.join(", ")}</span>}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
    </div>
  );
}

interface OrdersTabProps {
  game: GameDetail;
  describe: (o: string) => string;
  unitLabel: (u: string) => string;
  orders: string[];
  po: Record<string, string[]>;
  buildCount: number;
  phaseType: string;
  saving: boolean;
  iNeed: boolean;
  waiting: string[];
  onSelect: (loc: string) => void;
  /** The dropdown's orders for a unit. */
  listOpts: (loc: string) => string[];
  /** Order entry is on (not viewing history, no sandbox open). */
  canEdit: boolean;
  onPick: (order: string) => void;
  onClear: (key: string) => void;
  onWaive: () => void;
  onUnwaive: () => void;
  onReady: () => void;
  onDraw: () => void;
}

function OrdersTab(props: OrdersTabProps) {
  const { game, orders, po, buildCount, phaseType, saving, iNeed, waiting, describe, unitLabel } = props;
  const me = game.my_power;
  if (game.status === "finished")
    return <p className="muted">The game is over. Use History to replay every phase, and Press to read everyone's messages.</p>;
  if (!me) return <p className="muted">You're watching this game.</p>;

  const byProv = new Map<string, string>();
  for (const o of orders) {
    const p = parseOrder(o);
    if (p.kind !== "WAIVE") byProv.set(prov(p.loc!), o);
  }
  const waives = orders.filter((o) => o === "WAIVE").length;
  const locs = Object.keys(po).sort();

  return (
    <div className="orders">
      <div className="orders-head">
        <PowerChip power={me} label={`${powerAdj(me)} orders`} />
        <span className="muted small">{saving ? "Saving…" : orders.length ? "Saved" : ""}</span>
      </div>

      {!iNeed && <p className="muted">You have nothing to order this phase{waiting.length ? " — waiting on the others." : "."}</p>}

      {iNeed && phaseType !== "A" && (
        <ul className="olist">
          {locs.map((loc) => {
            const o = byProv.get(prov(loc));
            const unit = (po[loc][0] ?? "").split(" ").slice(0, 2).join(" ");
            return (
              <li key={loc} className={o ? "" : "unset"}>
                <button className="olink ounit" onClick={() => props.onSelect(loc)} title="Show on the map">
                  {unitLabel(unit)}
                </button>
                <OrderSelect
                  options={props.listOpts(loc)}
                  value={o}
                  label={`Order for ${unitLabel(unit)}`}
                  disabled={!props.canEdit}
                  describe={describe}
                  emptyLabel={phaseType === "R" ? "No order (disbands)" : "No order (holds)"}
                  onPick={props.onPick}
                  onClear={() => props.onClear(prov(loc))}
                />
              </li>
            );
          })}
        </ul>
      )}

      {iNeed && phaseType === "A" && (
        <div>
          <p>
            {buildCount > 0
              ? `You may build ${buildCount} unit${buildCount > 1 ? "s" : ""} in your vacant home centers.`
              : `You must disband ${-buildCount} unit${buildCount < -1 ? "s" : ""}. If you don't choose, the engine picks for you.`}
          </p>
          <ul className="olist">
            {orders
              .filter((o) => o !== "WAIVE")
              .map((o) => (
                <li key={o}>
                  <span className="olink">{describe(o)}</span>
                  <button className="x" onClick={() => props.onClear(prov(parseOrder(o).loc!))} aria-label="Clear order">
                    ×
                  </button>
                </li>
              ))}
            {Array.from({ length: waives }, (_, i) => (
              <li key={`w${i}`}>
                <span className="olink">Waived build</span>
                <button className="x" onClick={props.onUnwaive} aria-label="Undo waive">
                  ×
                </button>
              </li>
            ))}
          </ul>
          {buildCount > 0 && orders.length < buildCount && (
            <button className="btn small" onClick={props.onWaive}>
              Waive a build
            </button>
          )}
        </div>
      )}

      {iNeed && (
        <button className={`btn big ${game.ready ? "ready" : "primary"}`} onClick={props.onReady}>
          {game.ready ? "✓ Ready — tap to keep editing" : "I'm done — mark ready"}
        </button>
      )}
      <p className="muted small">
        {waiting.length
          ? `Waiting on ${waiting.map((w) => titleCase(w)).join(", ")}.`
          : game.ready || !iNeed
            ? "Everyone else is ready."
            : ""}{" "}
        The phase resolves when everyone is ready
        {game.deadline_at
          ? game.missed_orders === "wait"
            ? ", or when the clock runs out and everyone has entered orders"
            : " or the clock runs out"
          : ""}
        .
      </p>

      <div className="draw">
        <button className={`btn small ${game.draw_vote ? "on" : "ghost"}`} onClick={props.onDraw}>
          {game.draw_vote ? "Withdraw draw vote" : "Vote for a draw"}
        </button>
        <span className="muted small">{game.players.filter((p) => p.draw_vote).length} voted</span>
      </div>

      <details className="help">
        <summary>How to give orders</summary>
        <ul>
          <li>Tap a unit, then a highlighted territory to <b>move</b>. Tap the unit again to <b>hold</b>.</li>
          <li><b>Support</b>: tap your unit → Support → the unit you're helping → where it's going (or the unit itself to support its hold).</li>
          <li><b>Convoy</b>: tap your fleet → Convoy → the army → its destination. Then order the army to move there (any coast, "by convoy"). If no chain of fleets connects them, both orders are void when the phase resolves; try it in the Sandbox first.</li>
          <li>Every unit also has a dropdown in this list with the same choices.</li>
          <li>Keyboard: H hold · S support · C convoy · Esc cancel.</li>
        </ul>
      </details>
    </div>
  );
}
