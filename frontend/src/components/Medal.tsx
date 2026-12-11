/** Badge medals in an early-20th-century campaign-medal style: a striped ribbon, a ring, and a struck metal medal
 * with an engraved device. All shapes are drawn here (original SVG); nothing is copied from real decorations. */
import { useId, type ReactNode } from "react";

type Metal = "gold" | "silver" | "bronze";
type Shape = "round" | "cross" | "star" | "shield" | "octagon";

const METALS: Record<Metal, { hi: string; mid: string; lo: string; ink: string }> = {
  gold: { hi: "#f6e2a0", mid: "#c9a24a", lo: "#7f5f1c", ink: "#5a420f" },
  silver: { hi: "#f7f7f5", mid: "#b8bcc4", lo: "#6f757f", ink: "#434852" },
  bronze: { hi: "#f0c08f", mid: "#b5743c", lo: "#6e4120", ink: "#4a2a12" },
};

const C = {
  crimson: "#8c1d24", navy: "#1f2f55", black: "#1d1b1a", cream: "#efe6cf", gold: "#c9a24a", green: "#2f5d3a",
  sky: "#7096bd", purple: "#4b2a5e", orange: "#b5652a", grey: "#6b6e73",
};

// Shape follows the badge's group; metal its difficulty; ribbon stripes are symmetric, left to right.
const SHAPE_OF_GROUP: Record<string, Shape> = { Victory: "round", Diplomacy: "cross", Conquest: "star", Survival: "round", Navy: "octagon", Tactics: "shield" };

const DESIGN: Record<string, { metal: Metal; ribbon: string[]; glyph: string }> = {
  victory: { metal: "gold", ribbon: [C.purple, C.gold, C.cream, C.gold, C.purple], glyph: "laurel" },
  et_tu: { metal: "bronze", ribbon: [C.black, C.crimson, C.black], glyph: "dagger" },
  ride_or_die: { metal: "silver", ribbon: [C.navy, C.cream, C.navy, C.cream, C.navy], glyph: "chain" },
  opportunist: { metal: "silver", ribbon: [C.crimson, C.black, C.cream, C.black, C.crimson], glyph: "daggers" },
  blood_feud: { metal: "bronze", ribbon: [C.crimson, C.crimson, C.black, C.crimson, C.crimson], glyph: "swords" },
  blitz: { metal: "silver", ribbon: [C.black, C.orange, C.black], glyph: "bolt" },
  land_rush: { metal: "bronze", ribbon: [C.green, C.gold, C.green], glyph: "flag" },
  capital_crimes: { metal: "gold", ribbon: [C.purple, C.gold, C.purple], glyph: "crown" },
  clean_sweep: { metal: "gold", ribbon: [C.gold, C.crimson, C.gold, C.crimson, C.gold], glyph: "broom" },
  coup_de_grace: { metal: "silver", ribbon: [C.black, C.cream, C.black], glyph: "skull" },
  last_stand: { metal: "silver", ribbon: [C.grey, C.crimson, C.grey], glyph: "hourglass" },
  phoenix: { metal: "gold", ribbon: [C.orange, C.crimson, C.gold, C.crimson, C.orange], glyph: "flame" },
  fortress: { metal: "silver", ribbon: [C.grey, C.navy, C.grey], glyph: "tower" },
  holdout: { metal: "bronze", ribbon: [C.navy, C.gold, C.navy], glyph: "candle" },
  long_haul: { metal: "gold", ribbon: [C.navy, C.sky, C.cream, C.sky, C.navy], glyph: "anchor" },
  ferryman: { metal: "bronze", ribbon: [C.sky, C.navy, C.sky], glyph: "boat" },
  lost_at_sea: { metal: "bronze", ribbon: [C.navy, C.grey, C.navy], glyph: "waves" },
  perfect_turn: { metal: "silver", ribbon: [C.crimson, C.cream, C.navy, C.cream, C.crimson], glyph: "target" },
  juggernaut: { metal: "gold", ribbon: [C.black, C.gold, C.black, C.gold, C.black], glyph: "hammer" },
  standoff: { metal: "bronze", ribbon: [C.orange, C.navy, C.orange], glyph: "arrows" },
};

/** Devices on a 24×24 grid; drawn in the metal's ink with a struck highlight. */
function Glyph({ name }: { name: string }): ReactNode {
  const dagger = (
    <>
      <path d="M12 1.5 L13.8 14 H10.2 Z" />
      <rect x="7" y="14" width="10" height="2" rx="0.6" />
      <rect x="11" y="16" width="2" height="5" />
      <circle cx="12" cy="22" r="1.5" />
    </>
  );
  const sword = (
    <>
      <path d="M11.3 1 H12.7 L12.7 16 H11.3 Z" />
      <rect x="8" y="15.5" width="8" height="1.8" rx="0.6" />
      <rect x="11.2" y="17.3" width="1.6" height="4" />
      <circle cx="12" cy="22" r="1.3" />
    </>
  );
  switch (name) {
    case "dagger":
      return dagger;
    case "daggers":
      return (
        <>
          <g transform="rotate(-32 12 12)">{dagger}</g>
          <g transform="rotate(32 12 12)">{dagger}</g>
        </>
      );
    case "swords":
      return (
        <>
          <g transform="rotate(-42 12 12)">{sword}</g>
          <g transform="rotate(42 12 12)">{sword}</g>
        </>
      );
    case "chain":
      return (
        <g fill="none" strokeWidth="2.4">
          <rect x="2.5" y="8" width="11" height="8" rx="4" transform="rotate(-30 8 12)" />
          <rect x="10.5" y="8" width="11" height="8" rx="4" transform="rotate(-30 16 12)" />
        </g>
      );
    case "scales":
      return (
        <>
          <rect x="11.3" y="4" width="1.4" height="16" />
          <rect x="7" y="20" width="10" height="2" rx="0.6" />
          <rect x="3.5" y="6.5" width="17" height="1.4" rx="0.6" />
          <circle cx="12" cy="4" r="1.6" />
          <path d="M2 14 h7 a3.5 3 0 0 1 -7 0 Z M15 14 h7 a3.5 3 0 0 1 -7 0 Z" />
          <path d="M4.6 7.5 L2.4 14 M4.6 7.5 L8.6 14 M19.4 7.5 L15.4 14 M19.4 7.5 L21.6 14" fill="none" strokeWidth="0.8" />
        </>
      );
    case "bolt":
      return <path d="M14 1.5 L5.5 13.5 H11 L9 22.5 L18.5 9 H13 L15.5 1.5 Z" />;
    case "flag":
      return (
        <>
          <rect x="5.5" y="2.5" width="1.6" height="19.5" />
          <path d="M7.1 3.5 C11 2 13 5.5 19 4 V12 C13 13.5 11 10 7.1 11.5 Z" />
          <rect x="3.5" y="21" width="5.5" height="1.5" rx="0.5" />
        </>
      );
    case "crown":
      return (
        <>
          <path d="M3 17 L2.5 7 L7.5 11.5 L12 4 L16.5 11.5 L21.5 7 L21 17 Z" />
          <rect x="3" y="18" width="18" height="3" rx="0.8" />
          <circle cx="2.5" cy="6.5" r="1.3" />
          <circle cx="12" cy="3.5" r="1.3" />
          <circle cx="21.5" cy="6.5" r="1.3" />
        </>
      );
    case "broom":
      // a besom: long handle, a tied band, and a fan of straws
      return (
        <g transform="rotate(32 12 12)">
          <rect x="11.3" y="0.5" width="1.4" height="12.5" rx="0.6" />
          <rect x="9.6" y="12.2" width="4.8" height="2.2" rx="0.6" />
          <path d="M10 14.4 C8.5 17 7 19.5 5.5 23 H18.5 C17 19.5 15.5 17 14 14.4 Z" />
          <path
            d="M10.5 15.5 L7.8 22.6 M11.5 15.5 L10.3 22.6 M12.5 15.5 L13.7 22.6 M13.5 15.5 L16.2 22.6"
            fill="none"
            stroke="#fff"
            strokeOpacity="0.55"
            strokeWidth="0.7"
          />
        </g>
      );
    case "skull":
      return (
        <path
          fillRule="evenodd"
          d="M5 10.5 a7 7 0 1 1 14 0 c0 2.6 -1.2 4.2 -3 5 V19 H8 V15.5 c-1.8 -0.8 -3 -2.4 -3 -5 Z M7.6 10.5 a1.9 1.9 0 1 0 3.8 0 a1.9 1.9 0 1 0 -3.8 0 Z M12.6 10.5 a1.9 1.9 0 1 0 3.8 0 a1.9 1.9 0 1 0 -3.8 0 Z M11.2 13.2 L12 15 L12.8 13.2 Z M9 19.5 h1.5 v2.5 h-1.5 Z M11.25 19.5 h1.5 v2.5 h-1.5 Z M13.5 19.5 h1.5 v2.5 h-1.5 Z"
        />
      );
    case "hourglass":
      return <path d="M5.5 2.5 H18.5 V4.5 H17 C17 9 13.4 10.6 13.4 12 C13.4 13.4 17 15 17 19.5 H18.5 V21.5 H5.5 V19.5 H7 C7 15 10.6 13.4 10.6 12 C10.6 10.6 7 9 7 4.5 H5.5 Z" />;
    case "flame":
      return <path d="M12 1.5 C14 7 19.5 9 18.5 15.5 C18 19.5 15 22.5 12 22.5 C8.5 22.5 5.5 19.5 5.5 15.5 C5.5 12 8.2 10.5 8.8 7 C10.3 9 10.6 10.8 11 12.5 C12.8 9.5 13.2 5.8 12 1.5 Z" />;
    case "key":
      return (
        <path
          fillRule="evenodd"
          d="M2 12 a5 5 0 1 1 10 0 a5 5 0 1 1 -10 0 Z M4.8 12 a2.2 2.2 0 1 0 4.4 0 a2.2 2.2 0 1 0 -4.4 0 Z M11.5 10.8 H22 V13.2 H21 V16.5 H18.8 V13.2 H17.6 V15.5 H15.4 V13.2 H11.5 Z"
        />
      );
    case "tower":
      return (
        <path
          fillRule="evenodd"
          d="M4.5 22 V9 H6.5 V5.5 H9 V8 H11 V5.5 H13 V8 H15 V5.5 H17.5 V9 H19.5 V22 Z M10.3 22 V17 a1.7 1.7 0 0 1 3.4 0 V22 Z M8 11.5 h1.6 v2.6 h-1.6 Z M14.4 11.5 h1.6 v2.6 h-1.6 Z"
        />
      );
    case "candle":
      return (
        <>
          <path d="M12 2 C13.8 4.8 14.4 6.6 12 9 C9.6 6.6 10.2 4.8 12 2 Z" />
          <rect x="9.3" y="10" width="5.4" height="10" rx="0.6" />
          <path d="M5.5 20 H18.5 L17 22.5 H7 Z" />
        </>
      );
    case "anchor":
      return (
        <>
          <circle cx="12" cy="4" r="2.1" fill="none" strokeWidth="1.6" />
          <rect x="11.1" y="6" width="1.8" height="15" />
          <rect x="7" y="8" width="10" height="1.8" rx="0.7" />
          <path d="M4 14.5 C5 20 10 21.5 12 21.5 C14 21.5 19 20 20 14.5" fill="none" strokeWidth="2" />
          <path d="M2.5 15.5 L4 12.5 L5.8 15.3 Z M21.5 15.5 L20 12.5 L18.2 15.3 Z" />
        </>
      );
    case "boat":
      return (
        <>
          <path d="M2 14.5 H22 L18.5 19.5 H5.5 Z" />
          <rect x="11.2" y="3" width="1.6" height="11" />
          <path d="M12.8 4 L19.5 13 H12.8 Z M11.2 6 L6 13 H11.2 Z" />
          <path d="M2 21.5 q2.5 -1.6 5 0 t5 0 t5 0 t5 0" fill="none" strokeWidth="1.2" />
        </>
      );
    case "waves":
      return (
        <g fill="none" strokeWidth="2" strokeLinecap="round">
          <path d="M2.5 7.5 q2.4 -2.6 4.8 0 t4.8 0 t4.8 0 t4.8 0" />
          <path d="M2.5 12.5 q2.4 -2.6 4.8 0 t4.8 0 t4.8 0 t4.8 0" />
          <path d="M2.5 17.5 q2.4 -2.6 4.8 0 t4.8 0 t4.8 0 t4.8 0" />
        </g>
      );
    case "target":
      return (
        <>
          <circle cx="12" cy="12" r="9" fill="none" strokeWidth="1.8" />
          <circle cx="12" cy="12" r="5.4" fill="none" strokeWidth="1.8" />
          <circle cx="12" cy="12" r="2.1" />
        </>
      );
    case "hammer":
      return (
        <g transform="rotate(-35 12 12)">
          <path d="M4 3.5 H17 C18.5 3.5 20 4.5 20.5 6 L21.5 8.5 H4 Z" />
          <rect x="10.8" y="8.5" width="2.6" height="14" rx="0.8" />
        </g>
      );
    case "laurel": {
      // a victor's wreath of separate leaves, open at the top, around a star
      const leaf = "M0 0 C1.5 -1.2 1.5 -3.4 0 -4.8 C-1.5 -3.4 -1.5 -1.2 0 0 Z"; // points along -y
      const leaves = [];
      for (let i = 0; i < 5; i++) {
        const deg = 100 + i * 24; // 100° bottom-left … 196° upper-left (SVG angles, y down)
        const t = (deg * Math.PI) / 180;
        const x = 12 + 9 * Math.cos(t), y = 12 + 9 * Math.sin(t);
        const tilt = deg - 180 + 25; // along the ring, heading up, leaning outward
        leaves.push(<path key={`l${i}`} d={leaf} transform={`translate(${x} ${y}) rotate(${tilt})`} />);
        leaves.push(<path key={`r${i}`} d={leaf} transform={`translate(${24 - x} ${y}) rotate(${-tilt})`} />);
      }
      const star = Array.from({ length: 10 }, (_, k) => {
        const r = k % 2 ? 2.3 : 5.2, t = (Math.PI * (k * 36 - 90)) / 180;
        return `${(12 + r * Math.cos(t)).toFixed(2)} ${(12.3 + r * Math.sin(t)).toFixed(2)}`;
      });
      return (
        <>
          {leaves}
          <path d={`M${star.join(" L")} Z`} />
          <path d="M10.4 21.2 L12 22.6 L13.6 21.2 L13 23.6 H11 Z" />
        </>
      );
    }
    case "arrows":
      return (
        <>
          <path d="M1.5 12 L8 6.5 V9.8 H10.8 V14.2 H8 V17.5 Z" />
          <path d="M22.5 12 L16 6.5 V9.8 H13.2 V14.2 H16 V17.5 Z" />
          <rect x="11.4" y="5" width="1.2" height="14" />
        </>
      );
    default:
      return <circle cx="12" cy="12" r="5" />;
  }
}

function body(shape: Shape): { outline: string; field: { r: number }; device: number } {
  // Medal centred at (0,0). `field` is the plain roundel the device sits on, `device` its scale.
  switch (shape) {
    case "cross": {
      const arm = "M-4 -6 L-9.5 -22 Q0 -24.5 9.5 -22 L4 -6 Z";
      const arms = [0, 90, 180, 270].map((a) => rotatePath(arm, a)).join(" ");
      return { outline: arms, field: { r: 12.5 }, device: 0.82 };
    }
    case "star": {
      const pts: string[] = [];
      for (let i = 0; i < 16; i++) {
        const r = i % 2 === 0 ? 23.5 : 17;
        const a = (Math.PI / 8) * i - Math.PI / 2;
        pts.push(`${(r * Math.cos(a)).toFixed(2)} ${(r * Math.sin(a)).toFixed(2)}`);
      }
      return { outline: `M${pts.join(" L")} Z`, field: { r: 13.5 }, device: 0.88 };
    }
    case "shield":
      return { outline: "M-18 -19 H18 V-1 C18 12 7 19 0 23 C-7 19 -18 12 -18 -1 Z", field: { r: 0 }, device: 1.05 };
    case "octagon": {
      const pts: string[] = [];
      for (let i = 0; i < 8; i++) {
        const a = (Math.PI / 4) * i + Math.PI / 8;
        pts.push(`${(21.5 * Math.cos(a)).toFixed(2)} ${(21.5 * Math.sin(a)).toFixed(2)}`);
      }
      return { outline: `M${pts.join(" L")} Z`, field: { r: 0 }, device: 1.05 };
    }
    default:
      return { outline: "M-21 0 a21 21 0 1 0 42 0 a21 21 0 1 0 -42 0 Z", field: { r: 0 }, device: 1.1 };
  }
}

function rotatePath(d: string, deg: number): string {
  const rad = (deg * Math.PI) / 180;
  const cos = Math.cos(rad), sin = Math.sin(rad);
  return d.replace(/(-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)/g, (_, x, y) => {
    const nx = Number(x) * cos - Number(y) * sin;
    const ny = Number(x) * sin + Number(y) * cos;
    return `${nx.toFixed(2)} ${ny.toFixed(2)}`;
  });
}

export default function Medal({ badge, group, size = 48, locked = false }: { badge: string; group: string; size?: number; locked?: boolean }) {
  const d = DESIGN[badge] ?? { metal: "bronze" as Metal, ribbon: [C.grey], glyph: "" };
  const m = METALS[d.metal];
  const shape = SHAPE_OF_GROUP[group] ?? "round";
  const b = body(shape);
  const id = `md${useId().replace(/:/g, "")}`;
  const stripeW = 26 / d.ribbon.length;
  return (
    <svg
      className={`medal${locked ? " locked" : ""}`}
      viewBox="0 0 60 86"
      width={size}
      height={(size * 86) / 60}
      role="img"
      aria-label={badge}
    >
      <defs>
        <radialGradient id={`${id}m`} cx="38%" cy="32%" r="75%">
          <stop offset="0" stopColor={m.hi} />
          <stop offset="0.55" stopColor={m.mid} />
          <stop offset="1" stopColor={m.lo} />
        </radialGradient>
        <linearGradient id={`${id}r`} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#000" stopOpacity="0" />
          <stop offset="1" stopColor="#000" stopOpacity="0.28" />
        </linearGradient>
        <clipPath id={`${id}c`}>
          <path d="M17 1 H43 V25 L30 31 L17 25 Z" />
        </clipPath>
      </defs>
      {/* ribbon */}
      <g clipPath={`url(#${id}c)`}>
        {d.ribbon.map((c, i) => (
          <rect key={i} x={17 + i * stripeW} y="0" width={stripeW + 0.2} height="32" fill={c} />
        ))}
        <rect x="17" y="0" width="26" height="32" fill={`url(#${id}r)`} />
        <path d="M17 3 H43" stroke="#00000030" strokeWidth="1" />
      </g>
      <path d="M17 1 H43 V25 L30 31 L17 25 Z" fill="none" stroke="#00000035" strokeWidth="0.6" />
      {/* suspension ring */}
      <circle cx="30" cy="33" r="3.2" fill="none" stroke={m.lo} strokeWidth="2.2" />
      <circle cx="30" cy="33" r="3.2" fill="none" stroke={m.hi} strokeWidth="0.7" opacity="0.8" />
      {/* medal */}
      <g transform="translate(30 60)">
        <path d={b.outline} fill={m.lo} transform="translate(0.8 1.2)" opacity="0.55" />
        <path d={b.outline} fill={`url(#${id}m)`} stroke={m.lo} strokeWidth="0.9" strokeLinejoin="round" />
        {shape === "round" && <circle r="17.5" fill="none" stroke={m.lo} strokeWidth="0.8" opacity="0.7" />}
        {shape === "octagon" && <circle r="16.5" fill="none" stroke={m.lo} strokeWidth="0.8" strokeDasharray="1.2 1.4" opacity="0.8" />}
        {shape === "shield" && <path d="M-14.5 -15.5 H14.5 V-1 C14.5 9.5 6 15.5 0 19 C-6 15.5 -14.5 9.5 -14.5 -1 Z" fill="none" stroke={m.lo} strokeWidth="0.8" opacity="0.7" />}
        {b.field.r > 0 && (
          <>
            <circle r={b.field.r} fill={`url(#${id}m)`} stroke={m.lo} strokeWidth="0.9" />
            <circle r={b.field.r - 2} fill="none" stroke={m.lo} strokeWidth="0.5" opacity="0.6" />
          </>
        )}
        <g transform={`scale(${b.device}) translate(-12 -12)`}>
          <g fill="#fff" stroke="#fff" strokeWidth="0" opacity="0.45" transform="translate(0.45 0.55)">
            <Glyph name={d.glyph} />
          </g>
          <g fill={m.ink} stroke={m.ink} strokeWidth="0">
            <Glyph name={d.glyph} />
          </g>
        </g>
      </g>
    </svg>
  );
}
