"""Fun stats for a game and for the whole site, read from a game's saved phase history.

Everything here works on the engine's saved-game JSON (`games.engine_state`): every phase's starting state, the
orders everyone gave and how they resolved. No engine and no map needed, so it works for every variant, and it never
touches play: it only reads phases that have already resolved.
"""
import json
from collections import OrderedDict, defaultdict
from typing import Dict, List, Optional, Tuple

# key, label, one-line explanation, group. Order here is display order.
STATS: List[Tuple[str, str, str, str]] = [
    ("sc_final", "Now", "Supply centers held now (or at the end)", "Centers"),
    ("sc_peak", "Peak", "Most supply centers held at once", "Centers"),
    ("neutrals", "Neutrals", "Neutral supply centers captured", "Centers"),
    ("taken", "Taken", "Supply centers taken from other powers", "Centers"),
    ("homes_taken", "Homes taken", "Other powers' home centers taken", "Conquest"),
    ("lost", "Lost", "Supply centers lost to other powers", "Centers"),
    ("homes_lost", "Homes lost", "Own home centers lost", "Conquest"),
    ("homes_regained", "Retaken", "Own home centers won back after losing them", "Conquest"),
    ("armies_built", "Armies built", "Armies built in adjustment phases", "Forces"),
    ("fleets_built", "Fleets built", "Fleets built in adjustment phases", "Forces"),
    ("dislodges", "Enemies dislodged", "Enemy units dislodged by your moves", "Forces"),
    ("dislodged", "Got dislodged", "Own units dislodged", "Forces"),
    ("destroyed", "Units lost", "Own units lost: dislodged with no retreat, or disbanded", "Forces"),
    ("eliminations", "Final blows", "Powers you took the last supply center from", "Conquest"),
    ("moves", "Moves", "Move orders given", "Orders"),
    ("moves_ok", "Moves made", "Move orders that succeeded", "Orders"),
    ("bounces", "Bounces", "Moves that bounced", "Orders"),
    ("supports", "Supports", "Support orders given", "Orders"),
    ("supports_cut", "Cut", "Own supports that were cut", "Orders"),
    ("supports_others", "Help given", "Supports given to another power's units", "Diplomacy"),
    ("supports_received", "Help received", "Supports other powers gave your units", "Diplomacy"),
    ("convoys", "Armies shipped", "Own armies carried by convoy", "Navy"),
    ("convoy_seas", "Seas crossed", "Sea spaces your armies crossed by convoy (one per fleet in the chain)", "Navy"),
    ("ferried", "Ferry trips", "Successful convoys your fleets took part in", "Navy"),
    ("ferried_others", "Ferry for others", "Convoys your fleets gave another power's army", "Navy"),
    ("lost_at_sea", "Lost at sea", "Convoy moves with no route of fleets (void)", "Navy"),
]
STAT_KEYS = [s[0] for s in STATS]
# Stats where a low number is the good one (leaderboards still sort high first; the UI just says so).
LOW_IS_GOOD = {"lost", "homes_lost", "dislodged", "destroyed", "bounces", "supports_cut", "lost_at_sea"}

# Game superlatives: (title, stat, blurb). Awarded to the single leader if the stat is > 0; ties share it.
# Order is priority: the game's Stats tab shows the first three that apply before "Show all".
AWARDS = [
    ("Conqueror", "taken", "Most supply centers taken from other powers"),
    ("Executioner", "eliminations", "Most powers eliminated by taking their last center"),
    ("Home Invader", "homes_taken", "Most of other powers' home centers taken"),
    ("Comeback", "homes_regained", "Most lost home centers won back"),
    ("Admiral", "ferried", "Most convoys their fleets carried out"),
    ("Hammer", "dislodges", "Most enemy units dislodged"),
    ("Good Neighbour", "supports_others", "Most supports given to other powers' units"),
    ("Pioneer", "neutrals", "Most neutral supply centers claimed"),
    ("Sea Legs", "convoys", "Most of their armies moved by convoy"),
    ("Shipwright", "fleets_built", "Most fleets built"),
    ("Drill Sergeant", "armies_built", "Most armies built"),
    ("Brick Wall", "bounces", "Most moves that bounced"),
]


# Badges: earned by meeting a condition, so any number of powers (or none) can earn each one.
# key, name, what it takes, group, only decided once the game is over
BADGES: List[Tuple[str, str, str, str, bool]] = [
    ("victory", "Victory", "Won the game outright with a solo", "Victory", True),
    ("et_tu", "Et Tu?", "Took a center from a power that was supporting or convoying them on that very turn", "Diplomacy", False),
    ("ride_or_die", "Ride or Die", "Helped the same ally in 5 or more moves and never took a center from them", "Diplomacy", False),
    ("blood_feud", "Blood Feud", "Two powers each took 3 or more centers from the other", "Diplomacy", False),
    ("blitz", "Blitzkrieg", "Gained 4 or more supply centers in a single year", "Conquest", False),
    ("opportunist", "Opportunist", "Took centers from 3 different powers in a single year", "Conquest", False),
    ("land_rush", "Land Rush", "Claimed 4 or more neutral centers by the end of the second year", "Conquest", False),
    ("capital_crimes", "Capital Crimes", "Took home centers from 3 different powers", "Conquest", False),
    ("clean_sweep", "Clean Sweep", "Held every home center of another power at once", "Conquest", False),
    ("coup_de_grace", "Coup de Grâce", "Took a power's last supply center", "Conquest", False),
    ("last_stand", "Last Stand", "Held on with a single supply center for 3 or more years", "Survival", False),
    ("phoenix", "Phoenix", "Fell to 2 or fewer centers, then climbed back to their starting count", "Survival", False),
    ("fortress", "Fortress", "Finished the game without losing a single home center", "Survival", True),
    ("holdout", "Holdout", "Was the smallest power on the board at some point and still finished the game alive", "Survival", True),
    ("long_haul", "Long Haul", "Moved an army through a convoy of 3 or more fleets", "Navy", False),
    ("ferryman", "Ferryman", "Convoyed another power's army", "Navy", False),
    ("lost_at_sea", "Lost at Sea", "Ordered a convoy with no route of fleets", "Navy", False),
    ("perfect_turn", "Perfect Turn", "Every move succeeded in a turn with 4 or more units moving", "Tactics", False),
    ("juggernaut", "Juggernaut", "Dislodged 3 or more units in one turn", "Tactics", False),
    ("standoff", "Standoff", "Bounced with the same power in the same space 3 turns running", "Tactics", False),
]


def _prov(loc: str) -> str:
    return loc.lstrip("*").split("/")[0].upper()


def _year(phase: str) -> Optional[int]:
    try:
        return int(phase[1:5])
    except (ValueError, IndexError):
        return None


def _ok(res) -> bool:
    return all(str(r) == "" for r in (res or []))


def _unit_owner(state: dict) -> Dict[str, str]:
    """Province -> power, for every unit on the board in this state."""
    out = {}
    for power, units in (state.get("units") or {}).items():
        for u in units or []:
            parts = u.lstrip("*").split()
            if len(parts) == 2:
                out[_prov(parts[1])] = power
    return out


def _owners(state: dict) -> Dict[str, str]:
    return {c: p for p, cs in (state.get("centers") or {}).items() for c in (cs or [])}


def compute(state_json: str, finished: bool = False, winner: Optional[str] = None) -> dict:
    """Stats for one game from its saved engine state. Only resolved phases count (the live phase has no results)."""
    data = json.loads(state_json)
    phases = data.get("phases") or []
    if not phases:
        return {"powers": {}, "timeline": [], "events": [], "rivalries": [], "awards": [], "badges": []}
    first = phases[0]["state"]
    powers = sorted((first.get("units") or {}).keys() | (first.get("centers") or {}).keys())
    homes = {p: set(first.get("homes", {}).get(p) or first.get("centers", {}).get(p) or []) for p in powers}
    home_of = {c: p for p, hs in homes.items() for c in hs}
    s = {p: {k: 0 for k in STAT_KEYS} for p in powers}
    events: List[dict] = []
    took = defaultdict(int)  # (taker, loser) -> centers
    lost_home: Dict[str, set] = {p: set() for p in powers}
    # recent help: per movement phase, set of (helper, helped)
    help_log: List[Tuple[str, set]] = []
    eliminated: Dict[str, str] = {}
    first_year = _year(phases[0]["name"]) or 0
    earned: Dict[str, set] = defaultdict(set)  # badge key -> powers
    ally_moves = defaultdict(int)  # (helper, helped) -> movement phases with help
    victims_in_year = defaultdict(set)  # (taker, year) -> powers they took centers from
    gains = defaultdict(int)  # (power, year) -> centers gained
    early_neutrals = defaultdict(int)
    home_victims = defaultdict(set)
    standoff: Dict[tuple, int] = {}  # (pair, province) -> consecutive movement phases bouncing there

    def counts(state):
        return {p: len((state.get("centers") or {}).get(p) or []) for p in powers}

    timeline = [{"phase": phases[0]["name"], "year": _year(phases[0]["name"]), "centers": counts(first)}]

    for i, ph in enumerate(phases[:-1]):
        name, st, nxt = ph["name"], ph["state"], phases[i + 1]["state"]
        kind = name[-1:]
        orders = {p: [" ".join(str(o).upper().split()) for o in (os or [])] for p, os in (ph.get("orders") or {}).items()}
        results = {k.lstrip("*"): v for k, v in (ph.get("results") or {}).items()}
        owner = _unit_owner(st)

        if kind == "M":
            helped = set()
            convoys_by_army: Dict[Tuple[str, str], List[str]] = defaultdict(list)  # (army prov, dest) -> fleet powers
            for p, os in orders.items():
                for o in os:
                    t = o.split()
                    if len(t) >= 7 and t[2] == "C":  # F NTH C A YOR - NWY
                        if _ok(results.get(" ".join(t[:2]))):
                            convoys_by_army[(_prov(t[4]), _prov(t[6]))].append(p)
                        other = owner.get(_prov(t[4]))
                        if other and other != p:
                            helped.add((p, other))
            moved_into: Dict[str, str] = {}
            tried, made = defaultdict(int), defaultdict(int)
            bounced_at: Dict[str, set] = defaultdict(set)
            for p, os in orders.items():
                for o in os:
                    t = o.split()
                    if len(t) < 3:
                        continue
                    unit = " ".join(t[:2])
                    res = results.get(unit)
                    if t[2] == "-":
                        s[p]["moves"] += 1
                        tried[p] += 1
                        if res and any(str(r) == "bounce" for r in res):
                            s[p]["bounces"] += 1
                            bounced_at[_prov(t[3])].add(p)
                        if res and any(str(r) == "void" for r in res) and t[-1] == "VIA":
                            s[p]["lost_at_sea"] += 1
                        if _ok(res):
                            s[p]["moves_ok"] += 1
                            made[p] += 1
                            moved_into[_prov(t[3])] = p
                            fleets = convoys_by_army.get((_prov(t[1]), _prov(t[3])))
                            if t[0] == "A" and fleets:
                                s[p]["convoys"] += 1
                                s[p]["convoy_seas"] += len(fleets)
                                if len(fleets) >= 3:
                                    earned["long_haul"].add(p)
                                for fp in set(fleets):
                                    s[fp]["ferried"] += 1
                                    if fp != p:
                                        s[fp]["ferried_others"] += 1
                    elif t[2] == "S" and len(t) >= 5:
                        s[p]["supports"] += 1
                        if res and any(str(r) == "cut" for r in res):
                            s[p]["supports_cut"] += 1
                        other = owner.get(_prov(t[4]))
                        if other and other != p:
                            s[p]["supports_others"] += 1
                            s[other]["supports_received"] += 1
                            helped.add((p, other))
            hits = defaultdict(int)
            for unit, res in results.items():
                if any(str(r) == "dislodged" for r in res or []):
                    parts = unit.split()
                    victim = owner.get(_prov(parts[-1]))
                    if victim:
                        s[victim]["dislodged"] += 1
                    attacker = moved_into.get(_prov(parts[-1]))
                    if attacker and attacker != victim:
                        s[attacker]["dislodges"] += 1
                        hits[attacker] += 1
                        if hits[attacker] >= 3:
                            earned["juggernaut"].add(attacker)
            for p, n in tried.items():
                if n >= 4 and made[p] == n:
                    earned["perfect_turn"].add(p)
            streak = {}
            for prov, ps in bounced_at.items():
                ps = sorted(ps)
                for x in range(len(ps)):
                    for y in range(x + 1, len(ps)):
                        key = (ps[x], ps[y], prov)
                        streak[key] = standoff.get(key, 0) + 1
                        if streak[key] >= 3:
                            earned["standoff"].update((ps[x], ps[y]))
            standoff = streak
            for pair in helped:
                ally_moves[pair] += 1
            help_log.append((name, helped))

        elif kind == "R":
            for p, rets in (st.get("retreats") or {}).items():
                for unit in rets or {}:
                    kept = any(
                        o.startswith(unit.lstrip("*") + " R ") and _ok(results.get(unit.lstrip("*")))
                        for o in orders.get(p, [])
                    )
                    if not kept and p in s:
                        s[p]["destroyed"] += 1

        elif kind == "A":
            after = {p: set(u.lstrip("*") for u in us or []) for p, us in (nxt.get("units") or {}).items()}
            for p, os in orders.items():
                for o in os:
                    t = o.split()
                    if len(t) == 3 and t[2] == "B" and " ".join(t[:2]) in after.get(p, set()):
                        s[p]["armies_built" if t[0] == "A" else "fleets_built"] += 1
            before = {p: set(u.lstrip("*") for u in us or []) for p, us in (st.get("units") or {}).items()}
            for p in powers:
                gone = before.get(p, set()) - after.get(p, set())
                s[p]["destroyed"] += len(gone)

        # supply centers that changed hands when this phase resolved
        was, now = _owners(st), _owners(nxt)
        year = _year(name)
        # help given on the turn that just resolved (a retreat or build phase follows its movement phase)
        last_turn = help_log[-1][1] if help_log and _year(help_log[-1][0]) == year else set()
        for c in sorted(set(was) | set(now)):
            a, b = was.get(c), now.get(c)
            if a == b or b is None:
                continue
            gains[(b, year)] += 1
            if gains[(b, year)] >= 4:
                earned["blitz"].add(b)
            if a is None:
                s[b]["neutrals"] += 1
                if year is not None and year <= first_year + 1:
                    early_neutrals[b] += 1
                    if early_neutrals[b] >= 4:
                        earned["land_rush"].add(b)
            else:
                if (a, b) in last_turn:
                    earned["et_tu"].add(b)
                s[b]["taken"] += 1
                s[a]["lost"] += 1
                took[(b, a)] += 1
                if home_of.get(c) == a:
                    s[a]["homes_lost"] += 1
                    lost_home[a].add(c)
                    s[b]["homes_taken"] += 1
                    home_victims[b].add(a)
                    if len(home_victims[b]) >= 3:
                        earned["capital_crimes"].add(b)
                    events.append({"phase": name, "kind": "home", "power": b, "other": a, "center": c})
                elif home_of.get(c) != b:
                    events.append({"phase": name, "kind": "take", "power": b, "other": a, "center": c})
                victims_in_year[(b, year)].add(a)
                if len(victims_in_year[(b, year)]) >= 3:
                    earned["opportunist"].add(b)
            if home_of.get(c) == b and c in lost_home[b]:
                lost_home[b].discard(c)
                s[b]["homes_regained"] += 1
                events.append({"phase": name, "kind": "regain", "power": b, "other": a, "center": c})
        for victim, hs in homes.items():
            owners = {now.get(c) for c in hs}
            if len(hs) >= 2 and len(owners) == 1 and next(iter(owners)) not in (None, victim):
                earned["clean_sweep"].add(next(iter(owners)))
        for p in powers:
            had = (st.get("centers") or {}).get(p) or (st.get("units") or {}).get(p)
            has = (nxt.get("centers") or {}).get(p) or (nxt.get("units") or {}).get(p)
            if had and not has and p not in eliminated:
                eliminated[p] = name
                last = [now.get(c) for c in (st.get("centers") or {}).get(p) or [] if now.get(c) not in (None, p)]
                killer = max(set(last), key=last.count) if last else None
                if killer:
                    s[killer]["eliminations"] += 1
                events.append({"phase": name, "kind": "eliminated", "power": p, "other": killer, "center": None})
        if phases[i + 1]["name"][:1] == "S" or i + 1 == len(phases) - 1:
            timeline.append({"phase": phases[i + 1]["name"], "year": _year(phases[i + 1]["name"]), "centers": counts(nxt)})

    peak = {p: max(pt["centers"][p] for pt in timeline) for p in powers}
    final = counts(phases[-1]["state"])
    for p in powers:
        s[p]["sc_final"] = final[p]
        s[p]["sc_peak"] = max(peak[p], final[p])

    # badges read off the whole game
    for p in powers:
        if s[p]["eliminations"]:
            earned["coup_de_grace"].add(p)
        if s[p]["ferried_others"]:
            earned["ferryman"].add(p)
        if s[p]["lost_at_sea"]:
            earned["lost_at_sea"].add(p)
        if any(n >= 5 for (h, q), n in ally_moves.items() if h == p and not took.get((p, q))):
            earned["ride_or_die"].add(p)
        series = [pt["centers"][p] for pt in timeline]
        run = best_run = 0
        for n in series:
            run = run + 1 if n == 1 else 0
            best_run = max(best_run, run)
        if best_run >= 3:
            earned["last_stand"].add(p)
        low = next((i for i, n in enumerate(series) if 0 < n <= 2 and n < series[0]), None)
        if low is not None and any(n >= series[0] for n in series[low:]):
            earned["phoenix"].add(p)
    for (a, b), n in list(took.items()):
        if n >= 3 and took.get((b, a), 0) >= 3:
            earned["blood_feud"].update((a, b))
    if finished and winner in s:
        earned["victory"].add(winner)
    if finished:
        alive = [p for p in powers if p not in eliminated]
        for p in alive:
            if not s[p]["homes_lost"]:
                earned["fortress"].add(p)
        for pt in timeline[1:]:
            living = {p: n for p, n in pt["centers"].items() if n > 0}
            if len(living) >= 2:
                least = min(living.values())
                smallest = [p for p, n in living.items() if n == least]
                if len(smallest) == 1 and smallest[0] in alive:
                    earned["holdout"].add(smallest[0])
    badges = [{"key": k, "powers": sorted(earned[k])} for k, *_ in BADGES if earned.get(k)]

    awards = []
    for title, key, blurb in AWARDS:
        best = max((s[p][key] for p in powers), default=0)
        if best > 0:
            awards.append({"title": title, "stat": key, "blurb": blurb, "value": best,
                           "powers": [p for p in powers if s[p][key] == best]})
    rivalries = sorted(({"power": a, "other": b, "taken": n} for (a, b), n in took.items() if n), key=lambda r: -r["taken"])
    return {
        "powers": s,
        "timeline": timeline,
        "events": events,
        "rivalries": rivalries,
        "awards": awards,
        "badges": badges,
        "eliminated": eliminated,
        "phases_played": len(phases) - 1,
    }


# ------------------------------------------------------------------ cache

_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()


def for_game(game_id: int, stamp: str, load_state, finished: bool = False, winner: Optional[str] = None) -> dict:
    """compute() memoised per game and version stamp (`updated_at`); `load_state()` gives the JSON on a miss."""
    key = (game_id, stamp, finished, winner)
    hit = _CACHE.get(key)
    if hit is not None:
        _CACHE.move_to_end(key)
        return hit
    out = compute(load_state(), finished, winner)
    _CACHE[key] = out
    while len(_CACHE) > 256:
        _CACHE.popitem(last=False)
    return out


def catalog() -> List[dict]:
    return [{"key": k, "label": l, "help": h, "group": g, "low_is_good": k in LOW_IS_GOOD} for k, l, h, g in STATS]


def badge_catalog() -> List[dict]:
    return [{"key": k, "name": n, "help": h, "group": g, "at_end": e} for k, n, h, g, e in BADGES]
