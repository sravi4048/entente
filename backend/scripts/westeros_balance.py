"""Score and tune Westeros scenarios on the cached province graph, without regenerating pixels.

    python scripts/westeros_balance.py -s 298-7p                 # static metrics table
    python scripts/westeros_balance.py -s 298-7p --sim 120       # + Monte Carlo self-play (greedy bots)
    python scripts/westeros_balance.py -s 298-7p --search        # hill-climb small edits, print the diff
    python scripts/westeros_balance.py -s 298-7p --search --apply   # ...and write them to westeros_scenarios.yaml

Static metrics (per power):
    hm/un   home centers / starting units (A+F)
    vor     graph-Voronoi share of all centers: each center goes to the power whose homes are fewest moves
            away (either unit type; ties split)
    y1      expected year-one gains: each neutral within two moves of a starting unit is split between the
            powers that reach it soonest
    unc     neutrals this power alone reaches first
    nb      neighbouring powers: powers with a home center within NB_MOVES moves of one of this power's
    exp     enemy starting units that can move into one of this power's homes in spring
Search edits: add a whitelisted adjacency (provinces that nearly touch on the map), remove one, move a
neutral center to a neighbouring province, swap a starting unit's type, add or drop a starting unit
(units stay within homes±1), trade a home for an adjacent neutral. Homes stay 3-5 per power.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import random
import statistics as st
import sys
from collections import deque

sys.path.insert(0, os.path.dirname(__file__))
import make_westeros_map as mw  # noqa: E402
import westeros_scenarios as ws  # noqa: E402

# ------------------------------------------------------------------ graph
_BASE = None


def base():
    global _BASE
    if _BASE is None:
        _BASE = mw.base_graph()
    return _BASE


NEAR_PX = 100   # straits and other links
PASS_PX = 160   # new passes through the Mountains of the Moon / Red Mountains
NB_MIN = 3
NB_MOVES = 3  # powers whose home centers are this many moves apart (either unit type) count as neighbours


def whitelist() -> list:
    """Non-adjacent province pairs that nearly touch on the map (gap <= NEAR_PX, not across impassable ground)."""
    path = os.path.join(mw.CACHE_DIR, f"near{NEAR_PX}-{PASS_PX}-{mw.geom_key()}.json")
    if os.path.exists(path):
        return json.load(open(path))
    import cv2
    import numpy as np
    g = mw.geometry()
    labels, idx = g["labels"], g["idx"]
    types = base()["types"]
    adj = {frozenset((e["a"], e["b"])) for e in base()["adjacency"]}
    sea_ids = [idx[c] for c, t in types.items() if t == "WATER"]
    ranges = [idx[c] for c in ("MOO", "RMO")]
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * PASS_PX + 1, 2 * PASS_PX + 1))
    out = []
    codes = [c for c, t in types.items() if t != "SHUT"]
    for a in codes:
        grown = cv2.dilate((labels == idx[a]).astype(np.uint8), k) > 0
        for v in np.unique(labels[grown]):
            if v == 0:
                continue
            b = g["codes"][v - 1]
            if b <= a or b not in codes or frozenset((a, b)) in adj:
                continue
            ta, tb = types[a], types[b]
            if "WATER" in (ta, tb) and "LAND" in (ta, tb):
                continue
            pa, pb = mw.crossing(labels, idx[a], idx[b], touch=-1)
            n = int(max(abs(pb[0] - pa[0]), abs(pb[1] - pa[1]))) + 2
            xs = np.linspace(pa[0], pb[0], n).round().astype(int)
            ys = np.linspace(pa[1], pb[1], n).round().astype(int)
            on = labels[ys, xs]
            between = set(on.tolist()) - {idx[a], idx[b], 0}
            if between - set(sea_ids) - set(ranges):
                continue  # would jump over another province (or Beyond the Wall / Skagos)
            via = "range" if between & set(ranges) else ("water" if between else "gap")
            gap = float(np.hypot(pb[0] - pa[0], pb[1] - pa[1]))
            if gap > (PASS_PX if via == "range" else NEAR_PX):
                continue
            if "WATER" in (ta, tb) and via != "gap":
                continue  # no sea lanes that jump over another sea or a range
            if "WATER" in (ta, tb):
                kind = "fleet"
            elif via == "range" or "LAND" in (ta, tb):
                kind = "army"
            else:
                kind = "both"
            out.append([a, b, kind, round(float(np.hypot(pb[0] - pa[0], pb[1] - pa[1])), 1)])
    with open(path, "w") as f:
        json.dump(out, f)
    return out


class Graph:
    def __init__(self, sc: dict):
        b = base()
        self.types = {c: t for c, t in b["types"].items() if t != "SHUT"}
        rel = {frozenset((e["a"], e["b"])): e["type"] for e in b["adjacency"]}
        for keep, gone in sc.get("merge", []):  # trial province merge: fold `gone` into `keep` (graph only)
            caps = {"army": {"a"}, "fleet": {"f"}, "both": {"a", "f"}}
            for pair in [p for p in rel if gone in p]:
                kind = rel.pop(pair)
                other = next(iter(pair - {gone}))
                if other == keep:
                    continue
                k2 = frozenset((keep, other))
                c = caps[kind] | caps[rel.get(k2, kind)]
                rel[k2] = "both" if len(c) == 2 else kind
            if self.types[gone] == "COAST":
                self.types[keep] = "COAST"
            del self.types[gone]
        for c in sc.get("drop", []):  # trial: delete a province outright (graph only)
            for pair in [p for p in rel if c in p]:
                del rel[pair]
            del self.types[c]
        self.names = {}
        for c, (name, t) in sc.get("new", {}).items():  # trial: brand-new province (graph only), links via adj_add
            self.types[c] = t
            self.names[c] = name
        for a, bb in sc.get("adj_remove", []):
            rel.pop(frozenset((a, bb)), None)
        for a, bb, kind in sc.get("adj_add", []):
            if "WATER" in (self.types[a], self.types[bb]):
                kind = "fleet"
            rel[frozenset((a, bb))] = kind
        # trial: make an impassable province playable (graph only), e.g.
        # {"BEY": {"land": ["STW", "EWS"], "coasts": {"WC": ["BOI", "STW"], "EC": ["BOS", "EWS"]}}}
        self.split = {}
        for c, o in sc.get("open", {}).items():
            self.types[c] = "COAST" if o.get("coasts") else "LAND"
            for x in o.get("land", []):
                rel[frozenset((c, x))] = "army"
            for xs in o.get("coasts", {}).values():
                for x in xs:
                    k = frozenset((c, x))
                    rel[k] = "both" if rel.get(k) in ("army", "both") else "fleet"
            if o.get("coasts"):
                self.split[c] = o["coasts"]
        # split coasts: the scenario's `coasts`, plus trial `split` (graph only), e.g. {"TWI": {"WC": ["IRB", "SEG"], ...}}
        for c, coasts in {**sc.get("coasts", {}), **sc.get("split", {})}.items():
            fl = {x for pair, k in rel.items() if c in pair and k in ("fleet", "both") for x in pair - {c}}
            listed = {x for xs in coasts.values() for x in xs}
            if fl != listed:
                raise ValueError(f"{c} coasts must list its fleet neighbours {sorted(fl)}, got {sorted(listed)}")
            self.split[c] = coasts
        for a, bb in mw.river_legs(sc):
            for c in (a, bb):
                if self.types[c] == "LAND":
                    self.types[c] = "COAST"
            rel[frozenset((a, bb))] = "both"
        self.rel = rel
        self.army = {c: set() for c in self.types}
        self.fleet = {c: set() for c in self.types}
        for pair, kind in rel.items():
            a, bb = tuple(pair)
            if kind in ("army", "both"):
                self.army[a].add(bb)
                self.army[bb].add(a)
            if kind in ("fleet", "both"):
                self.fleet[a].add(bb)
                self.fleet[bb].add(a)
        self.any = {c: self.army[c] | self.fleet[c] for c in self.types}
        # an army that may also cross water (a convoy): army links plus every link touching the sea
        self.amph = {c: self.army[c] | {x for x in self.fleet[c] if "WATER" in (self.types[c], self.types[x])}
                     for c in self.types}
        for c in self.split:  # bots name coast locations ("BEY/EC") as move targets: alias them to the province
            for cn in self.split[c]:
                for d in (self.army, self.fleet, self.any, self.amph):
                    d[f"{c}/{cn}"] = d[c]
        self._d = {}

    def dist(self, kind: str, src) -> dict:
        key = (kind, src if isinstance(src, str) else tuple(sorted(src)))
        if key not in self._d:
            g = getattr(self, kind)
            srcs = [src] if isinstance(src, str) else list(src)
            d = {s: 0 for s in srcs}
            q = deque(srcs)
            while q:
                x = q.popleft()
                for y in g[x]:
                    if y not in d:
                        d[y] = d[x] + 1
                        q.append(y)
            self._d[key] = d
        return self._d[key]


# ------------------------------------------------------------------ static metrics
def metrics(sc: dict, g: Graph | None = None) -> dict:
    g = g or Graph(sc)
    powers = sc["powers"]
    names = [p["name"] for p in powers]
    homes = {p["name"]: p["homes"] for p in powers}
    scs = [h for p in powers for h in p["homes"]] + list(sc["neutrals"])
    INF = 99
    dh = {n: g.dist("any", homes[n]) for n in names}
    vor = {n: 0.0 for n in names}
    for c in scs:
        ds = {n: dh[n].get(c, INF) for n in names}
        m = min(ds.values())
        win = [n for n in names if ds[n] == m]
        for n in win:
            vor[n] += 1 / len(win)
    # unit reach
    def ureach(p):
        out = {}
        for u in p["units"]:
            t, loc = u.split()
            for c, d in g.dist("army" if t == "A" else "fleet", loc).items():
                out[c] = min(out.get(c, INF), d)
        return out
    ur = {p["name"]: ureach(p) for p in powers}
    y1 = {n: 0.0 for n in names}
    unc = {n: 0 for n in names}
    for c in sc["neutrals"]:
        ds = {n: ur[n].get(c, INF) for n in names}
        m = min(ds.values())
        if m > 2:
            continue
        win = [n for n in names if ds[n] == m]
        for n in win:
            y1[n] += 1 / len(win)
        if len(win) == 1:
            unc[win[0]] += 1
    # territories and neighbours
    nb = {n: {q for q in names if q != n and min(dh[n].get(h, INF) for h in homes[q]) <= NB_MOVES} for n in names}
    exp = {n: 0 for n in names}
    for p in powers:
        for u in p["units"]:
            t, loc = u.split()
            for q in powers:
                if q is p:
                    continue
                if any(h in (g.army if t == "A" else g.fleet)[loc] for h in q["homes"]):
                    exp[q["name"]] += 1
    rows = {n: {"hm": len(homes[n]), "un": len(next(p for p in powers if p["name"] == n)["units"]),
                "A": sum(u.startswith("A") for u in next(p for p in powers if p["name"] == n)["units"]),
                "vor": vor[n], "y1": y1[n], "unc": unc[n], "nb": len(nb[n]), "nbs": sorted(nb[n]), "exp": exp[n]}
            for n in names}
    return {"rows": rows, "n_sc": len(scs), "victory": len(scs) // 2 + 1}


def score(m: dict, n_edits: int = 0) -> float:
    r = list(m["rows"].values())
    vor = [x["vor"] for x in r]
    y1 = [x["y1"] for x in r]
    nb = [x["nb"] for x in r]
    s = 2.0 * st.pstdev(vor) / st.mean(vor)          # priority 2: even territory
    s += 0.8 * st.pstdev(y1)                          # priority 2: even first-year growth
    s += 1.0 * sum(max(0.0, 1 - v) for v in y1)       # everyone has a first build
    s += 0.15 * st.pstdev(nb)                        # too many neighbours = surrounded (central powers)
    s += 0.3 * sum(max(0, NB_MIN - v) for v in nb) + 0.15 * max(0.0, 4 - st.mean(nb))   # priority 3: neighbours
    s += 0.1 * sum(x["hm"] == 5 for x in r)          # prefer <5 homes
    s += 0.03 * n_edits
    return round(s, 4)


def table(sc: dict, m: dict, sim: dict | None = None) -> str:
    hdr = f"{'power':<12}{'hm':>3}{'un':>3}{'A':>2}{'vor':>6}{'y1':>5}{'unc':>4}{'nb':>3}{'exp':>4}"
    if sim:
        hdr += f"{'sc3':>6}{'sc6':>6}{'sc10':>6}{'sd10':>5}{'elim':>5}{'lead':>5}{'solo':>5}"
    out = [hdr]
    for n, x in m["rows"].items():
        line = f"{n[:11]:<12}{x['hm']:>3}{x['un']:>3}{x['A']:>2}{x['vor']:>6.1f}{x['y1']:>5.1f}{x['unc']:>4}{x['nb']:>3}{x['exp']:>4}"
        if sim:
            s = sim[n]
            line += f"{s['y3']:>6.1f}{s['y6']:>6.1f}{s['y10']:>6.1f}{s['sd10']:>5.1f}{s['elim']:>5.0%}{s['lead']:>5.0%}{s['solo']:>5.0%}"
        out.append(line)
    out.append(f"centers {m['n_sc']}, victory {m['victory']}, score {score(m)}")
    return "\n".join(out)


# ------------------------------------------------------------------ engine map for simulation
def map_text(sc: dict, g: Graph) -> str:
    def entry(owner, x, kind):
        if g.types[owner] == "WATER" or g.types[x] == "WATER":
            return x.upper()
        return {"army": x.lower(), "fleet": x[0] + x[1:].lower()}.get(kind, x.upper())
    rows = {c: [] for c in g.types}
    for pair, kind in g.rel.items():
        a, b = tuple(pair)
        if a in g.split or b in g.split:
            continue
        rows[a].append(entry(a, b, kind))
        rows[b].append(entry(b, a, kind))
    coast_rows = {}
    for c, coasts in g.split.items():  # split coasts: armies use the base row, fleets the coast rows
        for pair, kind in g.rel.items():
            if c in pair and kind in ("army", "both"):
                x = next(iter(pair - {c}))
                rows[c].append(x.lower())
                rows[x].append(c.lower())
        for cn, xs in coasts.items():
            loc = f"{c}/{cn}"
            coast_rows[loc] = [x.upper() for x in xs]
            for x in xs:
                rows[x].append(loc)
                if g.types[x] == "WATER":
                    rows[c].append(x.upper())  # convoy routes start from the base province
    scs = {h for p in sc["powers"] for h in p["homes"]} | set(sc["neutrals"])
    lines = [f"VICTORY {len(scs) // 2 + 1}", "", f"BEGIN SPRING {sc['year']} MOVEMENT", ""]
    for p in sc["powers"]:
        # `builds` (optional) = build sites, when they differ from the centers a power starts with (`homes`)
        lines.append(f"{p['name']} ({p['adjective'].upper()}) {' '.join(p.get('builds', p['homes']))}")
        if "builds" in p:
            lines.append(f"CENTERS {' '.join(p['homes'])}")
        lines += p["units"] + [""]
    lines += [f"UNOWNED {' '.join(sc['neutrals'])}", ""]
    for c in g.types:
        nm = g.names.get(c) or mw.province_name(c)
        lines.append(f"{nm} = {c.lower()}")
        lines += [f"{nm} ({cn}) = {c.lower()}/{cn.lower()}" for cn in g.split.get(c, {})]
    lines.append("")
    for c in g.types:
        lines.append(f"{g.types[c]:<6} {c.lower() if c in g.split else c} ABUTS {' '.join(sorted(set(rows[c])))}")
        lines += [f"COAST  {loc} ABUTS {' '.join(sorted(r))}" for loc, r in coast_rows.items() if loc.startswith(c + "/")]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ greedy bots
def _engine_setup(path: str) -> None:
    """Give the engine this map's convoy paths from our own cache, so it never computes them per process
    or appends every candidate map to ~/.cache/diplomacy/convoy_paths_cache.pkl."""
    import io
    import contextlib
    import pickle
    import diplomacy.engine.map as dm
    from diplomacy.utils import convoy_paths as cp
    if path in dm.CONVOYS_PATH_CACHE:
        return
    if not hasattr(cp, "_build_convoy_paths_cache") or not hasattr(dm, "CONVOYS_PATH_CACHE"):
        # private diplomacy internals (pinned at diplomacy==1.2.0); if a new version drops them, fall back to the
        # engine's own convoy-path handling: slower, but still correct
        return
    pk = path + ".convoys.pkl"
    if os.path.exists(pk):
        with open(pk, "rb") as f:
            dm.CONVOYS_PATH_CACHE[path] = pickle.load(f)
        return
    with contextlib.redirect_stdout(io.StringIO()):
        paths = cp._build_convoy_paths_cache(dm.Map(path, use_cache=False), cp.MAX_CONVOY_LENGTH)
    with open(pk, "wb") as f:
        pickle.dump(paths, f)
    dm.CONVOYS_PATH_CACHE[path] = paths


def _play(args):
    path, sc, seed, years, *rest = args
    allies = bool(rest and rest[0])
    bot = rest[1] if len(rest) > 1 else "all"  # "all" = improved bot everywhere, "none" = old bot, int = only that seat
    import io
    import contextlib
    from diplomacy import Game
    _engine_setup(path)
    rnd = random.Random(seed)
    g = Graph(sc)
    scs = {h for p in sc["powers"] for h in p["homes"]} | set(sc["neutrals"])
    victory = len(scs) // 2 + 1
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        game = Game(map_name=path, rules=["NO_DEADLINE", "ALWAYS_WAIT", "IGNORE_ERRORS", "NO_PRESS"])
    y0 = sc["year"]
    snap = {}
    friends = {pn: set() for pn in game.powers}
    names = sorted(game.powers)
    if bot == "seat":  # head-to-head test: one improved power per game, rotating with the seed
        bot = seed
    smart = set(names) if bot == "all" else set() if bot == "none" else {names[bot % len(names)]}
    while not game.is_game_done:
        ph = game.get_current_phase()
        year = int(ph[1:5]) - y0
        if year >= years:
            break
        if allies and ph.startswith("S") and ph.endswith("M") and year % ALLY_YEARS == 0:
            friends = _pair_up(sorted(game.powers), rnd)
        po = game.get_all_possible_orders()
        for pn, power in game.powers.items():
            locs = game.get_orderable_locations(pn)
            if not locs:
                continue
            if ph.endswith("M"):
                orders = _moves(g, game, pn, locs, po, scs, rnd, fall=ph[0] == "F", friends=friends[pn],
                                smart=pn in smart)
            elif ph.endswith("R"):
                orders = (_retreat(g, game, pn, locs, po, scs, rnd) if pn in smart and "retreat" in BOT
                          else [rnd.choice(po[l]) for l in locs if po.get(l)])
            else:
                orders = _adjust(g, game, pn, locs, po, scs, rnd, smart=pn in smart and "adjust" in BOT)
            game.set_orders(pn, orders)
        with contextlib.redirect_stdout(io.StringIO()):
            game.process()
        if game.get_current_phase().startswith("S") or game.is_game_done:
            y = int(game.get_current_phase()[1:5]) - y0 if not game.is_game_done else year + 1
            snap[y] = {pn: len(p.centers) for pn, p in game.powers.items()}
    final = {pn: len(p.centers) for pn, p in game.powers.items()}
    solo = next((pn for pn, n in final.items() if n >= victory), None)
    return {"snap": snap, "final": final, "solo": solo}


ALLY_YEARS = 4  # --allies: random pairs, redrawn every this many years
# improved-bot features (WESTEROS_BOT picks them; "avoid", a penalty on moving into occupied provinces, tested neutral)
BOT = set(os.environ.get("WESTEROS_BOT", "retreat,adjust,support").split(","))


def _pair_up(names, rnd):
    """Random two-power alliances (one power sits out when the count is odd): power -> its allies."""
    names = list(names)
    rnd.shuffle(names)
    out = {n: set() for n in names}
    for a, b in zip(names[0::2], names[1::2]):
        out[a], out[b] = {b}, {a}
    return out


def _near(g, kind, x, targets):
    """Moves from x to the nearest target for this unit kind (50 if none is reachable)."""
    dd = g.dist(kind, x.split("/")[0])
    return min((dd[t] for t in targets if t in dd), default=50)


def _convoys(g, x, fleets):
    """Landings an army at x can make this turn through chains of up to three of these fleets:
    dest -> the fleet provinces used, shortest chain first."""
    out, seen = {}, set()
    q = deque((w, (w,)) for w in g.fleet[x] if w in fleets)
    while q:
        w, path = q.popleft()
        if w in seen:
            continue
        seen.add(w)
        for y in g.fleet[w]:
            if g.types[y] == "WATER":
                if y in fleets and y not in seen and len(path) < 3:
                    q.append((y, path + (y,)))
            elif y != x and y not in out:
                out[y] = path
    return out


def _moves(g, game, pn, locs, po, scs, rnd, fall, friends=frozenset(), smart=True):
    """Greedy: each unit heads for the nearest center it doesn't own; armies take a convoy when that
    is clearly shorter, and fleets ferry armies that are stuck. Allies' centers and units are left alone."""
    mine = set(game.get_centers(pn))
    targets = scs - mine - {c for q in friends for c in game.get_centers(q)}
    enemy = {u.split()[-1][:3] for q, p in game.powers.items() if q != pn and q not in friends for u in p.units}
    units = {u.split()[-1]: u for u in game.get_units(pn) if not u.startswith("*")}
    units = {l.split("/")[0]: u for l, u in units.items()}  # split coasts: orderable locs are provinces
    plan, taken, text = {}, set(), {}
    order = list(locs)
    rnd.shuffle(order)
    # convoys first: an army whose best landing (through our own fleets at sea) beats walking
    sea = {l for l in units if units[l][0] == "F" and g.types[l] == "WATER"}
    stuck = []
    for loc in order:
        u = units.get(loc)
        if not u or u[0] != "A" or g.types[loc] != "COAST" or (loc in targets and fall):
            continue
        walk = min((_near(g, "army", y, targets) for y in g.army[loc]), default=50) + 1
        here = _near(g, "army", loc, targets)
        best, bd = None, walk - 1.5
        for y, path in _convoys(g, loc, sea - set(plan)).items():
            if y in taken or f"{u} - {y} VIA" not in po.get(loc, []):
                continue
            d = _near(g, "army", y, targets) + 0.3 * len(path) + rnd.random() * 0.8 - (0.5 if y in targets else 0)
            if d < bd:
                best, bd = (y, path), d
        if best:
            y, path = best
            plan[loc], text[loc] = y, f"{u} - {y} VIA"
            taken.add(y)
            for w in path:
                plan[w], text[w] = None, f"{units[w]} C {u} - {y}"
        elif here >= 50 or walk - _near(g, "amph", loc, targets) >= 3:
            stuck.append(loc)
    # a fleet heads for the waters next to a stuck army (that army waits for it)
    for loc in stuck:
        wait = {w for w in g.fleet[loc] if g.types[w] == "WATER"}
        free = [l for l in units if units[l][0] == "F" and l not in plan]
        if not free or rnd.random() < 0.25:
            continue
        dd = {w: g.dist("fleet", w) for w in wait}
        f = min(free, key=lambda l: min((dd[w].get(l, 50) for w in wait), default=50))
        far = min((dd[w].get(f, 50) for w in wait), default=50)
        if far == 0:
            plan[f] = None  # already there: hold, and the army can sail next turn
        elif far <= 5:
            step = [o.split(" - ")[1].split()[0] for o in po.get(f, []) if " - " in o and "VIA" not in o]
            step = [y for y in step if y not in taken and min(dd[w].get(y, 50) for w in wait) < far]
            if step:
                plan[f] = rnd.choice(step)
                taken.add(plan[f])
        if f in plan and loc not in plan:
            plan[loc] = None
    # in the fall, cover an empty center of ours that an enemy could walk into
    if fall:
        for c in sorted(mine - set(units)):
            if not any(e in g.any[c] for e in enemy) or rnd.random() < 0.3:
                continue
            near = [l for l in order if l not in plan and f"{units[l]} - {c}" in po.get(l, [])]
            if near and c not in taken:
                l = rnd.choice(near)
                plan[l] = c
                taken.add(c)
    for loc in order:
        u = units.get(loc)
        if not u or loc in plan:
            continue
        kind = "army" if u[0] == "A" else "fleet"
        if loc in targets and fall:
            plan[loc] = None
            continue
        if loc in mine and any(e in g.any[loc] for e in enemy) and rnd.random() < 0.5:
            plan[loc] = None
            continue
        best, bd = None, 99
        for o in po.get(loc, []):
            if " - " not in o or "VIA" in o:
                continue
            dest = o.split(" - ")[1].split()[0]
            if dest in taken:
                continue
            d = _near(g, kind, dest, targets) + rnd.random() * 1.2
            if dest in targets:
                d -= 0.5
            if smart and "avoid" in BOT and dest in enemy:
                d += 0.4  # an occupied province usually bounces an unsupported move
            if d < bd:
                best, bd = dest, d
        if best is None or rnd.random() < 0.08:
            plan[loc] = None
        else:
            plan[loc] = best
            taken.add(best)
    if smart and "support" in BOT:
        # a unit only passing through supports a friend's attack on a contested center instead
        for loc, d in list(plan.items()):
            if d is None or loc in text or d not in targets or not (d in enemy or any(e in g.any[d] for e in enemy)):
                continue
            for l2 in order:
                d2 = plan.get(l2, "x")
                if l2 == loc or l2 in text or (d2 is not None and d2 in targets) or (d2 is None and l2 in mine):
                    continue
                cand = f"{units[l2]} S {units[loc]} - {d}"
                if cand in po.get(l2, []) and rnd.random() < 0.7:
                    plan[l2], text[l2] = None, cand
                    break
    orders = []
    for loc, dest in plan.items():
        u = units[loc]
        if loc in text:
            orders.append(text[loc])
            continue
        if dest is not None:
            orders.append(f"{u} - {dest}")
            continue
        sup = None
        for l2, d2 in plan.items():
            if d2 and l2 != loc and (d2 in enemy or any(e in g.any[d2] for e in enemy)):
                cand = f"{u} S {units[l2]} - {d2}"
                if cand in po.get(loc, []) and rnd.random() < 0.7:
                    sup = cand
                    break
        for l2, d2 in plan.items():  # else back up a unit holding a threatened center of ours
            if sup or d2 is not None or l2 == loc or l2 in text or l2 not in mine:
                continue
            cand = f"{u} S {units[l2]}"
            if any(e in g.any[l2] for e in enemy) and cand in po.get(loc, []) and rnd.random() < 0.7:
                sup = cand
        orders.append(sup or f"{u} H")
    return orders


def _retreat(g, game, pn, locs, po, scs, rnd):
    """Retreat toward an empty center of ours or the nearest target; never two units to one place."""
    mine = set(game.get_centers(pn))
    held = {u.split()[-1][:3] for p in game.powers.values() for u in p.units if not u.startswith("*")}
    targets = scs - mine
    orders, taken = [], set()
    for l in locs:
        opts = po.get(l, [])
        best, bd = None, 99
        for o in opts:
            if " R " not in o:
                continue
            y = o.split(" R ")[1].split()[0]
            if y in taken:
                continue
            d = -1 if (y in mine and y not in held) else _near(g, "army" if o[0] == "A" else "fleet", y, targets)
            d += rnd.random() * 0.5
            if d < bd:
                best, bd = (o, y), d
        if best:
            orders.append(best[0])
            taken.add(best[1])
        elif opts:
            orders.append(next((o for o in opts if o.endswith(" D")), opts[0]))
    return orders


def _adjust(g, game, pn, locs, po, scs, rnd, smart=True):
    p = game.powers[pn]
    diff = len(p.centers) - len(p.units)
    orders = []
    targets = scs - set(p.centers)
    enemy = {u.split()[-1][:3] for q, pp in game.powers.items() if q != pn for u in pp.units}
    if diff > 0:
        free = [l for l in locs if any(o.endswith(" B") for o in po.get(l, []))]
        rnd.shuffle(free)
        if smart:  # threatened homes first, then the ones nearest a target
            free.sort(key=lambda l: (-any(e in g.any[l] for e in enemy) * 3
                                     + min(_near(g, "army", l, targets), _near(g, "fleet", l, targets), 6)
                                     + rnd.random()))
        for l in free[:diff]:
            opts = [o for o in po[l] if o.endswith(" B")]
            fl = [o for o in opts if o.startswith("F")]
            # an army that could only leave by sea is mostly built as a fleet
            pf = 0.85 if _near(g, "army", l, targets) >= 50 else 0.45
            orders.append(rnd.choice(fl) if fl and rnd.random() < pf else rnd.choice(opts))
    elif diff < 0:
        ds = [o for l in locs for o in po.get(l, []) if o.endswith(" D")]
        rnd.shuffle(ds)
        if smart:  # drop the units farthest from anything worth taking
            ds.sort(key=lambda o: -_near(g, "army" if o[0] == "A" else "fleet", o.split()[1], targets)
                    - rnd.random() * 0.5)
        orders = ds[:-diff]
    return orders


def simulate(sc: dict, n: int = 100, years: int = 10, tag: str = "sim", allies: bool = False,
             bot="all", raw: bool = False) -> dict:
    from multiprocessing import Pool
    import hashlib
    g = Graph(sc)
    text = map_text(sc, g)
    simdir = os.path.join(mw.CACHE_DIR, "sim")
    os.makedirs(simdir, exist_ok=True)
    path = os.path.join(simdir, hashlib.sha1(text.encode()).hexdigest()[:16] + ".map")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(text)
    _engine_setup(path)  # writes the convoy-path pickle the workers load
    with Pool(int(os.environ.get("WESTEROS_PROCS", 5))) as pool:
        res = pool.map(_play, [(path, sc, s, years, allies, bot) for s in range(n)])
    if raw:
        return res
    names = [p["name"] for p in sc["powers"]]
    out = {}
    for nm in names:
        def at(y):
            return [r["snap"].get(y, r["final"])[nm] for r in res]
        f10 = [r["final"][nm] for r in res]
        lead = 0.0
        for r in res:
            top = max(r["final"].values())
            leaders = [q for q, v in r["final"].items() if v == top]
            lead += (nm in leaders) / len(leaders)
        out[nm] = {"y3": st.mean(at(3)), "y6": st.mean(at(6)), "y10": st.mean(f10), "sd10": st.pstdev(f10),
                   "elim": sum(v == 0 for v in f10) / n, "solo": sum(r["solo"] == nm for r in res) / n,
                   "lead": lead / n}
    return out


def sim_spread(sim: dict) -> float:
    """Imbalance in self-play, three parts weighted about equally: center counts (cv at years 6 and final),
    survivability (spread of elimination rates) and wins (spread of solo + leading-at-the-end rates)."""
    cv = [st.pstdev(v) / st.mean(v) for v in ([x["y6"] for x in sim.values()], [x["y10"] for x in sim.values()])]
    elim = st.pstdev([x["elim"] for x in sim.values()])
    win = st.pstdev([x["lead"] + x["solo"] for x in sim.values()])
    return round(sum(cv) / 2 + 2.0 * elim + 2.0 * win, 3)


SIM_W = 4.0       # self-play spread is the main objective when --search-sim is on
STATIC_W = 0.4    # ...with the static score as a tie-breaker
ACCEPT_SIM = 0.04 # an edit must beat the current total by this much (about the noise at 100 games)


# ------------------------------------------------------------------ search
def _canon(e):
    return sorted(e[:2])


def candidates(sc: dict, g: Graph, near: list):
    """Yield (description, new scenario) for every single edit."""
    homes = {h for p in sc["powers"] for h in p["homes"]}
    scs = homes | set(sc["neutrals"])
    unit_at = {u.split()[1] for p in sc["powers"] for u in p["units"]}
    added = {tuple(_canon(e)) for e in sc.get("adj_add", [])}
    for a, b, kind, gap in near:
        if (a, b) in added or frozenset((a, b)) in g.rel:
            continue
        s2 = copy.deepcopy(sc)
        s2.setdefault("adj_add", []).append([a, b, kind])
        yield f"add {a}-{b} ({kind}, gap {gap}px)", s2
    for e in sc.get("adj_add", []):  # only links we added; visible borders stay open
        s2 = copy.deepcopy(sc)
        s2["adj_add"] = [x for x in s2["adj_add"] if _canon(x) != _canon(e)]
        yield f"drop link {e[0]}-{e[1]}", s2
    for x in sc["neutrals"]:
        for y in g.any[x]:
            if g.types[y] == "WATER" or y in scs:
                continue
            s2 = copy.deepcopy(sc)
            s2["neutrals"] = [y if c == x else c for c in s2["neutrals"]]
            for q in s2["powers"]:
                if "builds" in q:
                    q["builds"] = [y if c == x else c for c in q["builds"]]
            yield f"move center {x}->{y}", s2
    open_ = sc.get("rivers", [])  # routes open in RIVERS order: only the next can open, the last close
    if len(open_) < len(mw.RIVERS):
        s2 = copy.deepcopy(sc)
        s2["rivers"] = open_ + [list(mw.RIVERS)[len(open_)]]
        yield f"open river {s2['rivers'][-1]}", s2
    if open_:
        s2 = copy.deepcopy(sc)
        s2["rivers"] = open_[:-1]
        yield f"close river {open_[-1]}", s2
    lo, hi = sc.get("sc_range", (0, 999))
    if len(scs) < hi:
        for y in g.types:
            if g.types[y] != "WATER" and y not in scs:
                s2 = copy.deepcopy(sc)
                s2["neutrals"].append(y)
                yield f"add center {y}", s2
    if len(scs) > lo:
        for x in sc["neutrals"]:
            s2 = copy.deepcopy(sc)
            s2["neutrals"].remove(x)
            yield f"remove center {x}", s2
    for i, p in enumerate(sc["powers"]):
        nh, nu = len(p["homes"]), len(p["units"])
        for j, u in enumerate(p["units"]):
            t, loc = u.split()
            if g.types[loc] == "COAST":
                s2 = copy.deepcopy(sc)
                s2["powers"][i]["units"][j] = f"{'F' if t == 'A' else 'A'} {loc}"
                yield f"{p['name']}: {u} -> {'F' if t == 'A' else 'A'}", s2
            if nu > nh - 1 and nu > 2:
                s2 = copy.deepcopy(sc)
                del s2["powers"][i]["units"][j]
                yield f"{p['name']}: drop {u}", s2
        if nu < nh + 1:
            for h in p["homes"]:
                for y in g.any[h]:
                    if y in unit_at or y in homes:
                        continue
                    for t in ("A", "F"):
                        if (t == "A" and g.types[y] == "WATER") or (t == "F" and g.types[y] == "LAND"):
                            continue
                        s2 = copy.deepcopy(sc)
                        s2["powers"][i]["units"].append(f"{t} {y}")
                        yield f"{p['name']}: add {t} {y}", s2
        for h in p["homes"]:
            for y in g.any[h]:
                if y not in sc["neutrals"]:
                    continue
                s2 = copy.deepcopy(sc)
                q = s2["powers"][i]
                q["homes"] = [y if c == h else c for c in q["homes"]]
                if "builds" in q:
                    q["builds"] = [y if c == h else c for c in q["builds"] if c != y]
                s2["neutrals"] = [h if c == y else c for c in s2["neutrals"]]
                q["units"] = [f"{u.split()[0]} {y}" if u.split()[1] == h else u for u in q["units"]]
                if any(u.startswith("F") and g.types[u.split()[1]] == "LAND" for u in q["units"]):
                    continue
                yield f"{p['name']}: home {h}->{y}", s2
        builds = p.get("builds", p["homes"])
        for y in sorted({y for h in builds for y in g.any[h]} & scs - set(builds)):
            s2 = copy.deepcopy(sc)
            s2["powers"][i].setdefault("builds", list(p["homes"])).append(y)
            yield f"{p['name']}: build site +{y}", s2
        for x in builds:
            s2 = copy.deepcopy(sc)
            s2["powers"][i].setdefault("builds", list(p["homes"])).remove(x)
            yield f"{p['name']}: build site -{x}", s2


def valid(sc: dict) -> bool:
    homes = {h for p in sc["powers"] for h in p["homes"]}
    if any(c in homes or c not in sc["neutrals"] for c in sc.get("keep_neutral", [])):
        return False
    owner = {h: p["name"] for p in sc["powers"] for h in p["homes"]}
    if any(owner.get(c) != pw for c, pw in (sc.get("keep_home") or {}).items()):
        return False
    rivers = sc.get("rivers", [])
    if rivers != list(mw.RIVERS)[:len(rivers)]:  # waterways open in a fixed order
        return False
    scs = homes | set(sc["neutrals"])
    if any(not set(p["builds"]) <= scs or not 3 <= len(p["builds"]) <= 6
           for p in sc["powers"] if "builds" in p):
        return False
    return all(3 <= len(p["homes"]) <= 5 and len(p["homes"]) - 1 <= len(p["units"]) <= len(p["homes"]) + 1
               for p in sc["powers"])


def search(sc: dict, budget: int = 8, sim_n: int = 0, topk: int = 5, years: int = 10, verbose: bool = True):
    """Greedy: each step scores every single edit statically; with sim_n, the top-k are re-ranked by
    static score + SIM_W * self-play spread (same seeds for every candidate)."""
    near = whitelist()
    n0 = len({h for p in sc["powers"] for h in p["homes"]} | set(sc["neutrals"]))
    sc = dict(sc, sc_range=sc.get("sc_range", (n0 - 2, n0 + 2)))

    def total(s, n_edits, m=None):
        v = score(m or metrics(s), n_edits)
        if not sim_n:
            return v
        return STATIC_W * v + SIM_W * sim_spread(simulate(s, sim_n, years, "search"))

    cur, log = sc, []
    cur_s = total(sc, 0)
    if verbose:
        print(f"  0. (start){'':<33} score {cur_s:.3f}", flush=True)
    for step in range(budget):
        g = Graph(cur)
        ranked = []
        for desc, s2 in candidates(cur, g, near):
            if valid(s2):
                ranked.append((score(metrics(s2), len(log) + 1), desc, s2))
        ranked.sort(key=lambda r: r[0])
        best = None
        for st_v, desc, s2 in ranked[: (topk if sim_n else 1)]:
            v = total(s2, len(log) + 1) if sim_n else st_v
            if best is None or v < best[0]:
                best = (v, desc, s2)
        if best is None or best[0] >= cur_s - (ACCEPT_SIM if sim_n else 0.01):
            break
        cur_s, cur = best[0], best[2]
        log.append(best[1])
        if verbose:
            print(f"  {step + 1}. {best[1]:<40} score {best[0]:.3f}", flush=True)
    cur = {k: v for k, v in cur.items() if k != "sc_range"}
    return cur, log


def connect(sc: dict, budget: int = 6, sim_n: int = 0, years: int = 10, tol: float = 0.06, verbose: bool = True):
    """Priority 3: add whitelisted adjacencies that give powers more neighbours, while the balance score
    (static, plus self-play spread with sim_n) stays within `tol` of where it started."""
    near = whitelist()

    def bal(s):
        v = score(metrics(s))
        return v + (SIM_W * sim_spread(simulate(s, sim_n, years, "connect")) if sim_n else 0.0)

    def conn(m):
        nb = [min(4, r["nb"]) for r in m["rows"].values()]
        return 3 * min(nb) + st.mean(nb)

    cur, log = sc, []
    base_bal = bal(sc)
    cur_c = conn(metrics(sc))
    if verbose:
        print(f"  0. (start){'':<33} balance {base_bal:.3f}  connectivity {cur_c:.2f}", flush=True)
    for step in range(budget):
        g = Graph(cur)
        added = {tuple(_canon(e)) for e in cur.get("adj_add", [])}
        ranked = []
        for a, b, kind, gap in near:
            if (a, b) in added or frozenset((a, b)) in g.rel:
                continue
            s2 = copy.deepcopy(cur)
            s2.setdefault("adj_add", []).append([a, b, kind])
            m2 = metrics(s2)
            c2 = conn(m2)
            if c2 > cur_c and score(m2) <= base_bal + tol and not sim_n or c2 > cur_c and score(m2) <= score(metrics(sc)) + tol:
                ranked.append((-(c2 - cur_c), gap, f"add {a}-{b} ({kind}, gap {gap}px)", s2, c2))
        ranked.sort(key=lambda r: (r[0], r[1]))
        pick = None
        for _, _, desc, s2, c2 in ranked[:4]:
            if not sim_n or bal(s2) <= base_bal + tol:
                pick = (desc, s2, c2)
                break
        if not pick:
            break
        log.append(pick[0])
        cur, cur_c = pick[1], pick[2]
        if verbose:
            print(f"  {step + 1}. {pick[0]:<40} connectivity {cur_c:.2f}", flush=True)
    return cur, log


# ------------------------------------------------------------------ hand-written packages
def apply_ops(sc: dict, ops: str) -> dict:
    """Apply '; '-separated ops:  +home P X | -home P X (start owning + build there) | +build P X | -build P X
    (build site only) | +unit P A/F X | -unit P X | +sc X | -sc X |
    +link A B [kind] | -link A B | +river NAME | -river NAME   (P = power name prefix, e.g. TUL)."""
    sc = copy.deepcopy(sc)
    types = base()["types"]

    def pw(name):
        return next(p for p in sc["powers"] if p["name"].startswith(name.upper()))
    for op in [o.strip() for o in ops.split(";") if o.strip()]:
        t = op.split()
        cmd, args = t[0], [x.upper() for x in t[1:]]
        if cmd == "+home":
            p, x = pw(args[0]), args[1]
            if x in sc["neutrals"]:
                sc["neutrals"].remove(x)
            p["homes"].append(x)
            if "builds" in p and x not in p["builds"]:
                p["builds"].append(x)
        elif cmd == "-home":
            p, x = pw(args[0]), args[1]
            p["homes"].remove(x)
            if x in p.get("builds", []):
                p["builds"].remove(x)
            sc["neutrals"].append(x)
        elif cmd in ("+build", "-build"):  # build sites only; starting ownership (`homes`) is unchanged
            p, x = pw(args[0]), args[1]
            b = p.setdefault("builds", list(p["homes"]))
            if cmd == "-build":
                b.remove(x)
            elif x not in b:
                if x not in {h for q in sc["powers"] for h in q["homes"]} | set(sc["neutrals"]):
                    raise SystemExit(f"{x} is not a center")
                b.append(x)
        elif cmd == "+unit":
            pw(args[0])["units"].append(f"{args[1]} {args[2]}")
        elif cmd == "-unit":
            p = pw(args[0])
            loc = args[-1]  # "-unit P X" or "-unit P A/F X"
            if not any(u.split()[1] == loc for u in p["units"]):
                raise ValueError(f"{p['name']} has no unit at {loc}")
            p["units"] = [u for u in p["units"] if u.split()[1] != loc]
        elif cmd == "+sc":
            sc["neutrals"].append(args[0])
        elif cmd == "-sc":
            sc["neutrals"].remove(args[0])
        elif cmd == "+river":
            sc.setdefault("rivers", []).append(t[1].lower())
        elif cmd == "-river":
            sc["rivers"].remove(t[1].lower())
        elif cmd == "+link":
            a, b = sorted(args[:2])
            kind = t[3].lower() if len(t) > 3 else (
                "fleet" if "WATER" in (types[a], types[b]) else "both" if types[a] == types[b] == "COAST" else "army")
            sc.setdefault("adj_add", []).append([a, b, kind])
        elif cmd == "-link":
            a, b = sorted(args[:2])
            before = len(sc.get("adj_add", []))
            sc["adj_add"] = [e for e in sc.get("adj_add", []) if sorted(e[:2]) != [a, b]]
            if len(sc["adj_add"]) == before:
                sc.setdefault("adj_remove", []).append([a, b])
        else:
            raise SystemExit(f"unknown op {op!r}")
    if not valid(sc):
        raise SystemExit(f"package breaks the home/unit/lock rules: {ops}")
    return sc


def brief(sc: dict, sim: dict) -> str:
    """One line per power: centers at year 10, elimination %, lead %."""
    cells = [f"{n[:4]} {x['y10']:.1f}/{x['elim']:.0%}/{x['lead']:.0%}" for n, x in sim.items()]
    return "  " + "  ".join(cells) + f"\n  spread {sim_spread(sim)}  (cv {sim_cv(sim):.3f}, elim sd {st.pstdev([x['elim'] for x in sim.values()]):.3f}, win sd {st.pstdev([x['lead'] + x['solo'] for x in sim.values()]):.3f})"


def sim_cv(sim):
    v = [x["y10"] for x in sim.values()]
    return st.pstdev(v) / st.mean(v)


# ------------------------------------------------------------------ main
def main(argv):
    ap = argparse.ArgumentParser(description="Score/tune a Westeros scenario.")
    ap.add_argument("-s", "--scenario", required=True)
    ap.add_argument("--sim", type=int, default=0, help="Monte Carlo games (0 = static only)")
    ap.add_argument("--years", type=int, default=10)
    ap.add_argument("--allies", action="store_true",
                    help="--sim/--try bots form random non-aggression pairs, redrawn every ALLY_YEARS years")
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--budget", type=int, default=8, help="max edits for --search")
    ap.add_argument("--search-sim", type=int, default=0, help="games per candidate when re-ranking with self-play")
    ap.add_argument("--search-years", type=int, default=6, help="game length for --search-sim")
    ap.add_argument("--topk", type=int, default=5)
    ap.add_argument("--connect", type=int, default=0, help="then add up to N adjacencies for more neighbours")
    ap.add_argument("--try", dest="tries", action="append", default=[],
                    help="evaluate a package of ops (see apply_ops) with --sim games; repeatable")
    ap.add_argument("--apply", action="store_true", help="write the searched scenario (or the single --try) to the YAML")
    a = ap.parse_args(argv)
    data = ws.load()
    sc = data[a.scenario]
    if a.tries:
        n = a.sim or 300
        print(f"== {a.scenario} baseline ({n} games)")
        print(brief(sc, simulate(sc, n, a.years, a.scenario, a.allies)), flush=True)
        for i, ops in enumerate(a.tries):
            s2 = apply_ops(sc, ops)
            print(f"== try {i + 1}: {ops}  (static score {score(metrics(s2))})")
            print(brief(s2, simulate(s2, n, a.years, a.scenario, a.allies)), flush=True)
        if a.apply and len(a.tries) == 1:
            data[a.scenario] = apply_ops(sc, a.tries[0])
            ws.save(data)
            print("applied")
        return
    m = metrics(sc)
    sim = simulate(sc, a.sim, a.years, a.scenario, a.allies) if a.sim else None
    print(f"== {a.scenario} (current)")
    print(table(sc, m, sim))
    if sim:
        print(f"sim spread: {sim_spread(sim)}")
    new, log = sc, []
    if a.search:
        print(f"== search (budget {a.budget})")
        new, more = search(new, a.budget, a.search_sim, a.topk, a.search_years)
        log += more
    if a.connect:
        print(f"== connect (budget {a.connect})")
        new, more = connect(new, a.connect, a.search_sim, a.search_years)
        log += more
    if not (a.search or a.connect):
        return
    if not log:
        print("  no improving edit")
        return
    m2 = metrics(new)
    sim2 = simulate(new, a.sim, a.years, a.scenario + "-new") if a.sim else None
    print(table(new, m2, sim2))
    if sim2:
        print(f"sim spread: {sim_spread(sim2)}")
    if a.apply:
        data[a.scenario] = new
        ws.save(data)
        print(f"applied {len(log)} edits to {ws.PATH}")
    print("edits:", "; ".join(log))


if __name__ == "__main__":
    main(sys.argv[1:])
