import { useEffect, useRef, useState, type CSSProperties, type PointerEvent as RPointerEvent } from "react";

/** Phones get the map full screen with the side panel as a bottom sheet; wider screens keep the two-column layout. */
export const PHONE_QUERY = "(max-width: 720px)";

export function useMedia(query: string): boolean {
  const [on, setOn] = useState(() => typeof window !== "undefined" && window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const update = () => setOn(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, [query]);
  return on;
}

export type SheetState = "peek" | "half" | "full";
const ORDER: SheetState[] = ["peek", "half", "full"];

/** Bottom sheet state for phones: drag the handle to resize (it snaps to peek / half / full), tap it to toggle. */
export function useSheet(phone: boolean, initial: SheetState = "peek") {
  const [state, setState] = useState<SheetState>(initial);
  const [dragH, setDragH] = useState<number | null>(null);
  const ref = useRef<HTMLElement>(null);
  const drag = useRef<{ y: number; h: number; now: number; moved: boolean } | null>(null);

  const heights = () => {
    // Keep in step with the .sheet heights in styles.css.
    const total = ref.current?.parentElement?.getBoundingClientRect().height ?? window.innerHeight;
    return { peek: peekPx(ref.current), half: total * 0.52, full: total - 8 };
  };

  const handle = {
    onPointerDown: (e: RPointerEvent<HTMLElement>) => {
      const h = ref.current?.getBoundingClientRect().height ?? 0;
      drag.current = { y: e.clientY, h, now: h, moved: false };
      try {
        e.currentTarget.setPointerCapture(e.pointerId); // keep getting moves once the finger leaves the handle
      } catch {
        /* the pointer is already gone */
      }
    },
    onPointerMove: (e: RPointerEvent<HTMLElement>) => {
      const d = drag.current;
      if (!d) return;
      const dy = d.y - e.clientY;
      if (!d.moved && Math.abs(dy) < 6) return;
      d.moved = true;
      const hs = heights();
      d.now = Math.min(Math.max(d.h + dy, hs.peek), hs.full);
      setDragH(d.now);
    },
    onPointerUp: () => {
      const d = drag.current;
      drag.current = null;
      if (!d) return;
      if (!d.moved) {
        setState((s) => (s === "peek" ? "half" : "peek"));
        return;
      }
      const hs = heights();
      const h = d.now;
      let best: SheetState = "peek";
      for (const s of ORDER) if (Math.abs(hs[s] - h) < Math.abs(hs[best] - h)) best = s;
      setState(best);
      setDragH(null);
    },
  };
  const handlers = { ...handle, onPointerCancel: handle.onPointerUp };

  const style: CSSProperties | undefined = phone && dragH !== null ? { height: dragH, transition: "none" } : undefined;
  const className = phone ? ` sheet ${state}` : "";
  return { state, setState, ref, handle: handlers, style, className, phone };
}

function peekPx(el: HTMLElement | null): number {
  const v = el ? getComputedStyle(el).getPropertyValue("--peek") : "";
  return parseFloat(v) || 64;
}

export type Sheet = ReturnType<typeof useSheet>;

export function SheetHandle({ sheet, label }: { sheet: Sheet; label: string }) {
  if (!sheet.phone) return null;
  return (
    <div
      className="sheet-handle"
      role="button"
      tabIndex={0}
      aria-label={sheet.state === "peek" ? `Open ${label}` : `Collapse ${label}`}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && sheet.setState((s) => (s === "peek" ? "half" : "peek"))}
      {...sheet.handle}
    >
      <span />
    </div>
  );
}
