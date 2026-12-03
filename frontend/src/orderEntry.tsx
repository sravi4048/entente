import { useCallback, useEffect, useMemo, useState } from "react";
import { parseOrder, prov, withConvoys, type ConvoyOptions, type ParsedOrder } from "./orders";

/** The click-to-order state machine, shared by real play (your units) and the sandbox (everyone's). */

export type Entry =
  | { mode: "idle" }
  | { mode: "unit"; loc: string }
  | { mode: "support"; loc: string; target?: string }
  | { mode: "convoy"; loc: string; target?: string };

export type Chooser = { title: string; options: { label: string; order: string }[] } | null;

export interface EntryConfig {
  enabled: boolean;
  phaseType: string;
  /** When this changes (new phase, other sandbox step) any half-entered order is dropped. */
  resetKey: string;
  /** loc -> legal orders for every unit / build site this entry controls. */
  po: Record<string, string[]>;
  /** Movement phase: convoys offered from any coast to any coast (adjudication decides). */
  convoy?: ConvoyOptions | null;
  /** Current orders (flattened across powers in the sandbox). */
  orders: string[];
  /** Store an order, replacing any other order for the same province. */
  commit: (order: string) => void;
  clear: (province: string) => void;
  /** Adjustment phase: the build count of whoever owns `loc`, and how many builds/waives they've used. */
  buildRoom: (loc: string) => { count: number; used: number };
  locName: (loc: string) => string;
  describe: (order: string) => string;
  unitLabel: (unit: string) => string;
  onError: (msg: string) => void;
}

const coastWord = (loc: string) => {
  const c = loc.split("/")[1];
  return c ? ` (${c === "NC" ? "north" : c === "SC" ? "south" : c === "WC" ? "west" : "east"} coast)` : "";
};

export function useOrderEntry(cfg: EntryConfig) {
  const { enabled, phaseType, po, orders, locName, describe, unitLabel, buildRoom, onError } = cfg;
  const [entry, setEntry] = useState<Entry>({ mode: "idle" });
  const [chooser, setChooser] = useState<Chooser>(null);

  const reset = useCallback(() => {
    setEntry({ mode: "idle" });
    setChooser(null);
  }, []);

  useEffect(reset, [cfg.resetKey, reset]);

  const locByProv = useMemo(() => {
    const m = new Map<string, string>();
    for (const loc of Object.keys(po)) m.set(prov(loc), loc);
    return m;
  }, [po]);

  const convoy = cfg.convoy;
  const optsCache = useMemo(() => new Map<string, ParsedOrder[]>(), [po, convoy]);
  const listCache = useMemo(() => new Map<string, string[]>(), [po, convoy]);
  const parsedOpts = useCallback(
    (loc: string): ParsedOrder[] => {
      let hit = optsCache.get(loc);
      if (!hit) optsCache.set(loc, (hit = withConvoys(loc, po[loc] ?? [], convoy).map(parseOrder)));
      return hit;
    },
    [optsCache, po, convoy],
  );
  /** For the dropdown: what click-to-order offers, but a fleet only lists convoys of armies next to it (any army
   * anywhere would be hundreds of lines; clicking still offers them). Nothing here checks for a route. The same
   * array comes back until the options change, so the dropdowns don't rebuild on every render. */
  const listOpts = useCallback(
    (loc: string): string[] => {
      let hit = listCache.get(loc);
      if (!hit) {
        hit = parsedOpts(loc)
          .filter((o) => {
            const near = convoy?.near?.[o.unit!];
            return o.kind !== "C" || !near || near.includes(prov(o.targetLoc!));
          })
          .map((o) => o.raw);
        listCache.set(loc, hit);
      }
      return hit;
    },
    [listCache, parsedOpts, convoy],
  );

  const orderByProv = useMemo(() => {
    const m = new Map<string, string>();
    for (const o of orders) {
      const p = parseOrder(o);
      if (p.kind !== "WAIVE") m.set(prov(p.loc!), o);
    }
    return m;
  }, [orders]);

  const commit = (order: string) => {
    reset();
    cfg.commit(order);
  };

  const pickFrom = (cands: ParsedOrder[], title: string) => {
    const direct = cands.filter((c) => !c.via);
    const list = direct.length ? direct : cands;
    const byDest = new Map<string, ParsedOrder>();
    for (const c of list) if (!byDest.has(c.dest ?? c.raw)) byDest.set(c.dest ?? c.raw, c);
    const uniq = [...byDest.values()];
    if (uniq.length === 1) return commit(uniq[0].raw);
    setChooser({ title, options: uniq.map((c) => ({ label: c.dest ? locName(c.dest) : describe(c.raw), order: c.raw })) });
  };

  const onProvince = (p: string) => {
    if (!enabled) return;
    setChooser(null);

    if (phaseType === "A") {
      const loc = locByProv.get(p);
      if (!loc) return;
      if (orderByProv.has(p)) return cfg.clear(p);
      const opts = parsedOpts(loc).filter((o) => o.kind !== "WAIVE");
      const { count, used } = buildRoom(loc);
      if (count > 0) {
        if (used >= count) return onError(`Only ${count} build${count > 1 ? "s" : ""} available. Clear one first.`);
        if (opts.length === 1) return commit(opts[0].raw);
        return setChooser({
          title: `Build in ${locName(p)}`,
          options: opts.map((o) => ({ label: `${o.utype === "F" ? "Fleet" : "Army"}${coastWord(o.loc!)}`, order: o.raw })),
        });
      }
      const d = opts.find((o) => o.kind === "D");
      if (d) commit(d.raw);
      return;
    }

    const sameUnit = entry.mode !== "idle" && prov(entry.loc) === p;
    switch (entry.mode) {
      case "idle": {
        if (locByProv.has(p)) setEntry({ mode: "unit", loc: locByProv.get(p)! });
        return;
      }
      case "unit": {
        const opts = parsedOpts(entry.loc);
        if (sameUnit) {
          const hold = opts.find((o) => o.kind === "H");
          if (hold) commit(hold.raw);
          else setEntry({ mode: "idle" });
          return;
        }
        const moves = opts.filter((o) => (o.kind === "M" || o.kind === "R") && prov(o.dest!) === p);
        if (moves.length) return pickFrom(moves, `Move to ${locName(p)}`);
        if (locByProv.has(p)) return setEntry({ mode: "unit", loc: locByProv.get(p)! });
        return setEntry({ mode: "idle" });
      }
      case "support":
      case "convoy": {
        const kind = entry.mode === "support" ? "S" : "C";
        const opts = parsedOpts(entry.loc).filter((o) => o.kind === kind);
        if (!entry.target) {
          const forTarget = opts.filter((o) => prov(o.targetLoc!) === p);
          if (!forTarget.length) {
            if (sameUnit) return setEntry({ mode: "unit", loc: entry.loc });
            return;
          }
          const target = forTarget[0].target!;
          if (forTarget.length === 1 && !forTarget[0].dest) return commit(forTarget[0].raw);
          return setEntry({ ...entry, target });
        }
        const tProv = prov(entry.target.split(" ")[1]);
        const forT = opts.filter((o) => o.target === entry.target);
        if (p === tProv) {
          const hold = forT.find((o) => !o.dest);
          if (hold) return commit(hold.raw);
        }
        const dest = forT.filter((o) => o.dest && prov(o.dest) === p);
        if (dest.length) return commit(dest[0].raw);
        return;
      }
    }
  };

  const highlights = useMemo(() => {
    const s = new Set<string>();
    if (!enabled) return s;
    if (phaseType === "A") {
      for (const [p, loc] of locByProv) {
        const { count, used } = buildRoom(loc);
        if (count > 0 && used < count && !orderByProv.has(p)) s.add(p);
      }
      return s;
    }
    if (entry.mode === "unit") {
      for (const o of parsedOpts(entry.loc)) if ((o.kind === "M" || o.kind === "R") && o.dest) s.add(prov(o.dest));
    } else if (entry.mode === "support" || entry.mode === "convoy") {
      const kind = entry.mode === "support" ? "S" : "C";
      const opts = parsedOpts(entry.loc).filter((o) => o.kind === kind);
      if (!entry.target) for (const o of opts) s.add(prov(o.targetLoc!));
      else
        for (const o of opts.filter((x) => x.target === entry.target)) {
          if (o.dest) s.add(prov(o.dest));
          else s.add(prov(o.targetLoc!));
        }
    }
    return s;
  }, [entry, enabled, phaseType, locByProv, orderByProv, parsedOpts, buildRoom]);

  // Keyboard shortcuts while a unit is selected.
  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest("input, textarea, select")) return;
      if (e.key === "Escape") reset();
      if (entry.mode === "idle") return;
      const opts = parsedOpts(entry.loc);
      if (e.key === "h") {
        const hold = opts.find((o) => o.kind === "H");
        if (hold) commit(hold.raw);
      }
      if (e.key === "s" && opts.some((o) => o.kind === "S")) setEntry({ mode: "support", loc: entry.loc });
      if (e.key === "c" && opts.some((o) => o.kind === "C")) setEntry({ mode: "convoy", loc: entry.loc });
      if (e.key === "d") {
        const d = opts.find((o) => o.kind === "D");
        if (d) commit(d.raw);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const hint = (() => {
    if (!enabled) return null;
    if (entry.mode === "unit") return phaseType === "R" ? "Tap a highlighted territory to retreat." : "Tap a highlighted territory to move, or the unit again to hold.";
    if (entry.mode === "support") return entry.target ? `Tap where ${unitLabel(entry.target)} is going — or tap it to support its hold.` : "Tap the unit to support.";
    if (entry.mode === "convoy") return entry.target ? "Tap the army's destination." : "Tap the army to convoy.";
    return null;
  })();

  return {
    entry,
    setEntry,
    chooser,
    setChooser,
    reset,
    commit,
    onProvince,
    highlights,
    hint,
    selectedProv: entry.mode !== "idle" ? prov(entry.loc) : null,
    /** Would a tap on this province be part of giving an order (rather than free for other uses)? */
    usesClick: (p: string) => enabled && (entry.mode !== "idle" || locByProv.has(p)),
    selOpts: entry.mode !== "idle" ? parsedOpts(entry.loc) : [],
    listOpts,
    /** False while order entry is off (history, sandbox open, game not active): the dropdowns follow it. */
    enabled,
  };
}

export type OrderEntry = ReturnType<typeof useOrderEntry>;

/** The floating action bar for the selected unit, plus the "which destination?" chooser. */
export function OrderControls({ ctl, phaseType, unitLabel }: { ctl: OrderEntry; phaseType: string; unitLabel: (u: string) => string }) {
  const { entry, selOpts, chooser } = ctl;
  return (
    <>
      {entry.mode !== "idle" && (
        <div className="actionbar">
          <span className="unit-name">{unitLabel(selOpts[0]?.unit ?? entry.loc)}</span>
          {phaseType === "M" && (
            <>
              <button className={`btn small${entry.mode === "unit" ? " on" : ""}`} onClick={() => ctl.setEntry({ mode: "unit", loc: entry.loc })}>
                Move
              </button>
              {selOpts.some((o) => o.kind === "H") && (
                <button className="btn small" onClick={() => ctl.commit(selOpts.find((o) => o.kind === "H")!.raw)}>
                  Hold
                </button>
              )}
              {selOpts.some((o) => o.kind === "S") && (
                <button className={`btn small${entry.mode === "support" ? " on" : ""}`} onClick={() => ctl.setEntry({ mode: "support", loc: entry.loc })}>
                  Support
                </button>
              )}
              {selOpts.some((o) => o.kind === "C") && (
                <button className={`btn small${entry.mode === "convoy" ? " on" : ""}`} onClick={() => ctl.setEntry({ mode: "convoy", loc: entry.loc })}>
                  Convoy
                </button>
              )}
            </>
          )}
          {phaseType === "R" && selOpts.some((o) => o.kind === "D") && (
            <button className="btn small" onClick={() => ctl.commit(selOpts.find((o) => o.kind === "D")!.raw)}>
              Disband
            </button>
          )}
          <button className="btn small ghost" onClick={() => ctl.setEntry({ mode: "idle" })}>
            Cancel
          </button>
        </div>
      )}
      {chooser && (
        <div className="chooser">
          <div className="chooser-title">{chooser.title}</div>
          {chooser.options.map((o) => (
            <button key={o.order} className="btn" onClick={() => ctl.commit(o.order)}>
              {o.label}
            </button>
          ))}
          <button className="btn ghost" onClick={() => ctl.setChooser(null)}>
            Cancel
          </button>
        </div>
      )}
    </>
  );
}

const GROUPS: [string, (o: ParsedOrder) => boolean][] = [
  ["Hold", (o) => o.kind === "H"],
  ["Move", (o) => (o.kind === "M" && !o.via) || o.kind === "R"],
  ["Move by convoy", (o) => o.kind === "M" && !!o.via],
  ["Support", (o) => o.kind === "S"],
  ["Convoy", (o) => o.kind === "C"],
  ["Disband", (o) => o.kind === "D"],
];

/** A unit's order as a dropdown: the same orders click-to-order gives, grouped. */
export function OrderSelect({
  options,
  value,
  label,
  disabled,
  describe,
  emptyLabel,
  onPick,
  onClear,
}: {
  options: string[];
  value?: string;
  /** Read out by screen readers, e.g. "Order for Army Liverpool". */
  label: string;
  disabled?: boolean;
  describe: (order: string) => string;
  emptyLabel: string;
  onPick: (order: string) => void;
  onClear: () => void;
}) {
  const parsed = useMemo(() => {
    const list = value && !options.includes(value) ? [...options, value] : options;
    return list.map(parseOrder);
  }, [options, value]);
  return (
    <select
      className="oselect"
      aria-label={label}
      title={value ? describe(value) : emptyLabel}
      disabled={disabled}
      value={value ?? ""}
      onChange={(e) => (e.target.value ? onPick(e.target.value) : onClear())}
    >
      <option value="">{emptyLabel}</option>
      {GROUPS.map(([label, test]) => {
        const group = parsed.filter(test);
        return group.length ? (
          <optgroup key={label} label={label}>
            {group.map((o) => (
              <option key={o.raw} value={o.raw}>
                {describe(o.raw)}
              </option>
            ))}
          </optgroup>
        ) : null;
      })}
    </select>
  );
}
