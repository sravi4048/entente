// Heraldic unit tokens (geometry `tokens: "heraldic"`, the Westeros maps): a shield for an army, a longship for a
// fleet, each carrying the power's emblem. The emblems are simple originals, drawn in a 24×24 box centred on 0,0
// in white; `c` is the field (power) colour, used to cut details such as eyes out of the white charge.
import type { ReactNode } from "react";

const W = "#fff";
const S = ({ d, w = 2.4 }: { d: string; w?: number }) => (
  <path d={d} fill="none" stroke={W} strokeWidth={w} strokeLinecap="round" strokeLinejoin="round" />
);


const MANE = "M-2.80 -13.00 L-1.62 -11.23 L0.34 -12.08 L0.37 -9.95 L2.48 -9.61 L1.36 -7.80 L2.94 -6.37 L1.02 -5.46 L1.58 -3.40 L-0.53 -3.67 L-1.17 -1.63 L-2.80 -3.00 L-4.43 -1.63 L-5.07 -3.67 L-7.18 -3.40 L-6.62 -5.46 L-8.54 -6.37 L-6.96 -7.80 L-8.08 -9.61 L-5.97 -9.95 L-5.94 -12.08 L-3.98 -11.23 Z";
const SUN_RAYS = Array.from({ length: 12 }, (_, i) => {
  const a = (Math.PI / 6) * i;
  const p = (r: number, t: number) => `${(r * Math.cos(t)).toFixed(2)} ${(r * Math.sin(t)).toFixed(2)}`;
  return `M${p(6, a - 0.17)} L${p(11, a)} L${p(6, a + 0.17)} Z`;
}).join(" ");
const PETALS = Array.from({ length: 5 }, (_, i) => {
  const a = (Math.PI * 2 * i) / 5 - Math.PI / 2;
  return [5.6 * Math.cos(a), 5.6 * Math.sin(a) - 1] as const;
});

const DRAGON_HEAD = "M0 -1.7 L-2.6 -2.3 L-6.2 -1.1 L-3.6 -0.3 L-6 1.3 L-2.6 1.7 L0 1.7 Z M-0.4 -1.6 L1.8 -4 L-1.8 -2.1 Z";

const SIGILS: Record<string, (c: string) => ReactNode> = {
  // a running direwolf
  wolf: (c) => (
    <>
      <path
        d="M-13 -3.6 L-9.6 -5.6 L-7.6 -7.4 L-6.8 -11.2 L-5 -8 L-3.6 -8.4 L-3 -6.6 L-1.4 -6.8 L-0.8 -5.2 Q4 -4.6 8.4 -4.6 Q11.5 -4.6 13.4 -3 Q11.6 -1.4 9.4 -2 L9.6 0.6 L12.8 4.8 L11.6 5.8 L7.6 2 L6 2.4 L7 6.6 L5.6 7 L3.6 2.2 Q-0.5 2.4 -4.4 1.4 L-9.6 4.6 L-10.6 3.6 L-6.6 -0.2 L-7.2 -2.2 L-10.4 -2.6 Z M-4 1.2 L-7.2 6.4 L-5.8 7 L-1.6 2 Z"
        fill={W}
      />
      <circle cx={-8.2} cy={-5.2} r={0.8} fill={c} />
    </>
  ),
  kraken: () => (
    <>
      <path d="M0 -12 C6 -12 7 -6 5 -2 L-5 -2 C-7 -6 -6 -12 0 -12 Z" fill={W} />
      <S d="M-4.5 -2 Q-11 3 -7 10 M-1.5 -2 Q-4 5 -2 11 M1.5 -2 Q4 5 2 11 M4.5 -2 Q11 3 7 10" />
      <S d="M-5 -3 Q-12 -3 -11 3 M5 -3 Q12 -3 11 3" w={2} />
    </>
  ),
  // a lion rampant
  lion: (c) => (
    <>
      <path d="M0 -7 L2.8 -5.2 Q4.6 -2.4 5.4 0.6 Q6.6 2.4 7.6 1.8 Q9.4 -0.4 9.2 -4.2 Q9 -6.6 10.6 -8 Q12.4 -8.6 12.4 -6.8 Q11 -7.2 10.6 -5.4 Q11 -1 9 2.6 Q8 4 7.2 4.4 L7.6 7 Q8.4 9.6 10.2 10.6 L10.2 11.8 L5.8 11.8 L5.6 10.4 L4.4 7.6 Q3.4 7.6 2.2 8.4 L-0.6 9.8 L-2.4 9.4 L-1.8 8.2 L1 6.4 Q0.6 3.6 0.4 1.6 Q-1.4 0.4 -2.6 -0.6 L-5.8 0.6 L-8.6 1 L-9.2 0 L-8.4 -0.8 L-5.4 -2 L-4.4 -3 L-7.4 -3.2 L-9.8 -3 L-10.4 -4 L-9.2 -4.4 L-6 -4.6 L-4 -5 Z M10.4 -7.6 L10.4 -10.6 L11.6 -8.8 L12.8 -10.4 L12.8 -7.6 Z M-5.8 -9.6 L-9.8 -8.8 L-10.4 -7 L-8.6 -6.6 L-10 -5.6 L-6.6 -4.6 Z" fill={W} />
      <path d={MANE} fill={W} />
      <circle cx={-6.4} cy={-8.2} r={0.6} fill={c} />
    </>
  ),
  fish: (c) => (
    <g transform="rotate(-28)">
      <path d="M-10 0 Q-1 -8.5 7 0 Q-1 8.5 -10 0 Z M6 0 L12 -6 L10.5 0 L12 6 Z M-2 -5 L2 -9 L3 -4.5 Z" fill={W} />
      <circle cx={-5.5} cy={-1} r={1.3} fill={c} />
    </g>
  ),
  // moon-and-falcon: a falcon in the field colour on a white moon
  falcon: (c) => (
    <>
      <circle r={12} fill={W} />
      <g fill={c} transform="translate(0 0.6) scale(0.8)">
        <path d="M-2 -3.4 L-6 -7 L-11 -12 L-10.4 -9 L-12.4 -8.8 L-10.8 -6.4 L-12.6 -5.6 L-10.4 -3.8 L-11.4 -2.6 L-6.6 -0.6 L-2.6 1.2 Z M2 -3.4 L6 -7 L11 -12 L10.4 -9 L12.4 -8.8 L10.8 -6.4 L12.6 -5.6 L10.4 -3.8 L11.4 -2.6 L6.6 -0.6 L2.6 1.2 Z" />
        <path d="M-2.8 -4.2 Q0 -5.6 2.8 -4.2 L3 3 Q2 6 0 6.6 Q-2 6 -3 3 Z M-2 5.4 L-4.2 10.6 L-1.4 9.4 L0 11.6 L1.4 9.4 L4.2 10.6 L2 5.4 Z" />
        <circle cx={0.3} cy={-6.4} r={2.3} />
        <path d="M1.8 -8 Q5.4 -8.2 5.6 -5.2 Q4.8 -6.2 2.4 -5.4 Z" />
        <circle cx={1} cy={-7} r={0.55} fill={W} />
      </g>
    </>
  ),
  crown: () => (
    <>
      <path d="M-11 5 L-11 -7 L-5.5 -1 L0 -10 L5.5 -1 L11 -7 L11 5 Z" fill={W} />
      <rect x={-11} y={6.5} width={22} height={4} rx={1} fill={W} />
    </>
  ),
  rose: (c) => (
    <>
      {PETALS.map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r={4.6} fill={W} />
      ))}
      <circle cy={-1} r={3.1} fill={c} />
      <circle cy={-1} r={1.5} fill={W} />
      <path d="M-2 8 Q-9 9 -11 5 Q-6 4 -2 8 Z M2 8 Q9 9 11 5 Q6 4 2 8 Z" fill={W} />
    </>
  ),
  stag: (c) => (
    <>
      <S d="M-2.5 -2 L-6.5 -8 L-6 -12 M-5.4 -6.4 L-10.5 -8.5 M-6.2 -9.6 L-9.5 -12" w={2.2} />
      <S d="M2.5 -2 L6.5 -8 L6 -12 M5.4 -6.4 L10.5 -8.5 M6.2 -9.6 L9.5 -12" w={2.2} />
      <path d="M-4 -3 L4 -3 L3 6 L1.4 11 L-1.4 11 L-3 6 Z M-6.5 -3 L-3.5 -1.5 L-3.6 1 Z M6.5 -3 L3.5 -1.5 L3.6 1 Z" fill={W} />
      <circle cx={-1.6} cy={1} r={0.9} fill={c} />
      <circle cx={1.6} cy={1} r={0.9} fill={c} />
    </>
  ),
  sun: () => (
    <>
      <path d={SUN_RAYS} fill={W} />
      <circle r={5.4} fill={W} />
      <S d="M-12 12 L7 -7" w={1.8} />
      <path d="M6 -9.5 L12 -12 L9.5 -6 Z" fill={W} />
    </>
  ),
  saltire: (c) => (
    <>
      <S d="M-9 -10 L9 10 M9 -10 L-9 10" w={5} />
      <circle r={2} fill={c} />
    </>
  ),
  bolt: () => <path d="M3.5 -12 L-6.5 1.5 L-0.8 1.5 L-4 12 L6.5 -2 L0.8 -2 Z" fill={W} />,
  // three-headed dragon, after the Targaryen banner
  dragon: () => (
    <>
      <path d="M2.5 1.5 L3.5 -9 L13 -11.5 L11 -7.5 L12.8 -5.5 L10 -4.5 L11.3 -1.2 L7 1.8 Z" fill={W} />
      <ellipse cx={2.5} cy={4.5} rx={6.3} ry={3.6} transform="rotate(-12 2.5 4.5)" fill={W} />
      <path d="M5 5 L8.5 9.8 L11 10 L10.6 11.4 L6.6 11.2 L2.8 7 Z M-1 5 L-3.6 10 L-0.6 10.2 L1.6 6 Z" fill={W} />
      <S d="M7.5 5.5 Q12.8 5 12.6 8.8 Q12.2 12.4 8.2 12" w={1.8} />
      <S d="M-0.6 2.6 Q-1.6 -4.5 -4.6 -8.4 M-1.4 3.4 Q-3.6 -1 -6.6 -3 M-2 4.6 Q-4 4.4 -6.4 2.7" w={2.6} />
      {[[-4.6, -8.4], [-6.6, -3], [-6.4, 2.7]].map(([x, y]) => (
        <path key={y} transform={`translate(${x} ${y})`} d={DRAGON_HEAD} fill={W} />
      ))}
    </>
  ),
  // the fiery heart with the crowned stag inside
  heart: (c) => (
    <>
      <path
        d="M-10 4 Q-13.5 -2 -9 -7.5 Q-9.2 -3.5 -7 -2.5 Q-8.5 -8.5 -3 -12 Q-4.2 -7 -1.2 -5 Q-0.5 -10.5 3.5 -12.8 Q2 -7.5 4.2 -5 Q6 -9.5 9.5 -10.5 Q7.2 -5.5 8.8 -2.5 Q12 -4 12 -7.5 Q14.5 -1 10 4 L0 12.5 Z"
        fill={W}
      />
      <path d="M0 11 L-7.6 2.6 A4.3 4.3 0 0 1 0 -2.4 A4.3 4.3 0 0 1 7.6 2.6 Z" fill={W} stroke={c} strokeWidth={1.4} />
      <path d="M-1 1.6 L-3.2 -1 L-3 -3 M-2.6 -0.4 L-4.8 -0.6 M1 1.6 L3.2 -1 L3 -3 M2.6 -0.4 L4.8 -0.6" fill="none" stroke={c} strokeWidth={1.1} strokeLinecap="round" />
      <path d="M-1.6 1 H1.6 L0.7 6 H-0.7 Z" fill={c} />
    </>
  ),
};

/** Power name → emblem. Powers not listed get a plain field. */
const POWER_SIGIL: Record<string, string> = {
  STARK: "wolf",
  GREYJOY: "kraken",
  LANNISTER: "lion",
  TULLY: "fish",
  ARRYN: "falcon",
  CROWN: "crown",
  TYRELL: "rose",
  BARATHEON: "stag",
  MARTELL: "sun",
  STANNIS: "heart",
  BOLTON: "saltire",
  EURON: "kraken",
  BROTHERHOOD: "bolt",
  VALE: "falcon",
  REACH: "rose",
  GRIFF: "dragon",
  DORNE: "sun",
};

function Sigil({ power, color, scale, y = 0 }: { power: string; color: string; scale: number; y?: number }) {
  const draw = SIGILS[POWER_SIGIL[power]];
  return draw ? <g transform={`translate(0 ${y}) scale(${scale})`}>{draw(color)}</g> : null;
}

const SHIELD = "M-21 -25 H21 V-6 C21 10 10 20 0 27 C-10 20 -21 10 -21 -6 Z";
const SHIELD_INNER = "M-17 -21 H17 V-6 C17 8 8 16.5 0 22.5 C-8 16.5 -17 8 -17 -6 Z";
const HULL = "M-25 4 H25 Q22 17 0 18 Q-22 17 -25 4 Z";
const SAIL = "M-17.5 -24 Q0 -27 17.5 -24 Q19.5 -10 17.5 1 Q0 -2 -17.5 1 Q-19.5 -10 -17.5 -24 Z";
const PROW = "M24 5 Q31 -3 26.5 -10 Q23.5 -12.5 22.5 -8.5 M-24 5 Q-30 -1 -27 -7";
const WOOD = "#6b4426";
const EDGE = "#f4efe3";

/** Drawn at the unit's spot, in token units (the caller scales by the map's `k`); same footprint as a round token. */
export function HeraldicToken({ type, power, color, dislodged, ghost }: { type: string; power: string; color: string; dislodged?: boolean; ghost?: boolean }) {
  const line = dislodged ? { stroke: "#e5322d", strokeWidth: 3.5 } : { stroke: "#fff", strokeWidth: 2.6 };
  const dash = ghost ? "5 4" : undefined;
  if (type === "F")
    return (
      <g transform={dislodged ? "scale(0.75)" : undefined}>
        <path d={`${HULL} M-17.5 -24 H17.5 V1 H-17.5 Z`} transform="translate(0 2.5)" fill="#000" opacity={0.28} />
        <path d={PROW} fill="none" stroke={EDGE} strokeWidth={6} strokeLinecap="round" />
        <path d={PROW} fill="none" stroke={WOOD} strokeWidth={3.2} strokeLinecap="round" />
        <line x1={0} y1={-28} x2={0} y2={5} stroke={WOOD} strokeWidth={2.4} />
        <path d={SAIL} fill={color} {...line} strokeWidth={dislodged ? 3.5 : 2.2} strokeDasharray={dash} />
        <Sigil power={power} color={color} scale={0.82} y={-11.5} />
        <path d={HULL} fill={WOOD} stroke={dislodged ? "#e5322d" : EDGE} strokeWidth={dislodged ? 3.5 : 1.8} strokeDasharray={dash} />
        {[-15, -7.5, 0, 7.5, 15].map((x) => (
          <circle key={x} cx={x} cy={8.5} r={2.6} fill={color} stroke={EDGE} strokeWidth={0.9} />
        ))}
      </g>
    );
  return (
    <g transform={dislodged ? "scale(0.75)" : undefined}>
      <path d={SHIELD} transform="translate(0 2.5)" fill="#000" opacity={0.28} />
      <path d={SHIELD} fill={color} {...line} strokeDasharray={dash} />
      <path d={SHIELD_INNER} fill="none" stroke="#fff" strokeOpacity={0.45} strokeWidth={1} />
      <Sigil power={power} color={color} scale={1.25} y={-2} />
    </g>
  );
}
