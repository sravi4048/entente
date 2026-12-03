"""Thin wrapper around the DATC-compliant `diplomacy` adjudicator.

Everything that touches the rules engine lives here so the rest of the app
only deals with plain JSON-able data.
"""
import json
from collections import OrderedDict, deque
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

from diplomacy import Game as EngineGame
from diplomacy.engine import map as _engine_map
from diplomacy.utils import convoy_paths as _cp
from diplomacy.utils.export import from_saved_game_format, to_saved_game_format
from diplomacy.utils.order_results import VOID

# ---- convoys, found when needed instead of precomputed
# Out of the box, the first load of a map makes the engine list every chain of sea provinces that could ever carry
# an army (as if every sea held a fleet), using one worker process per CPU: minutes and over 1 GB for a
# Westeros-sized map, which OOM-killed the 512 MB server. The engine only ever uses the chains whose seas all hold a
# fleet right now, so we skip the precompute and search just those seas when a phase needs them: the same routes,
# in microseconds, for every map (uploads included). This patches two engine internals; diplomacy is pinned
# (1.2.0), and tests/test_convoys.py checks the search against the tables the engine ships for its own maps.
_engine_map.add_to_cache = lambda map_name, *args, **kwargs: {}  # Map() reads this for maps it has no table for


def _abuts(m, loc: str) -> List[str]:
    return [a.upper() for a in m.abut_list(loc, incl_no_coast=True)]


def convoy_routes(m, fleets: Set[str], max_len: int = _cp.MAX_CONVOY_LENGTH) -> List[Tuple[str, FrozenSet[str], Set[str]]]:
    """Every (start coast, fleets, destination coasts) convoy route through the seas in `fleets`.

    The engine's own search (convoy_paths._get_convoy_paths) run over occupied seas only: breadth first, keeping a
    route to a destination only if no route already kept there uses a subset of its fleets. A partial route is
    dropped when one ending at the same sea used a subset of its fleets, since everything it reaches the smaller
    one reaches first; that keeps the search small without changing what it returns."""
    water = {loc for loc in fleets if m.area_type(loc) in _cp.WATER_TYPES}
    if not water:
        return []
    coasts = [loc.upper() for loc in m.locs if m.area_type(loc) in _cp.COAST_TYPES and "/" not in loc]
    coast_set = set(coasts)
    out = []
    for start in dict.fromkeys(coasts):
        queue = deque((frozenset([w]), w) for w in _abuts(m, start) if w in water)
        if not queue:
            continue
        seen: Dict[str, List[FrozenSet[str]]] = {}
        dest_paths: Dict[str, List[FrozenSet[str]]] = {}
        while queue:
            path, last = queue.popleft()
            if any(s <= path for s in seen.get(last, [])):
                continue
            seen.setdefault(last, []).append(path)
            for loc in _abuts(m, last):
                if loc in coast_set and loc != start:
                    kept = dest_paths.setdefault(loc, [])
                    if not any(p <= path for p in kept):
                        kept.append(path)
                if loc in water and loc not in path and len(path) < max_len:
                    queue.append((path | {loc}, loc))
        by_path: Dict[FrozenSet[str], Set[str]] = {}
        for dest, paths in dest_paths.items():
            for p in paths:
                by_path.setdefault(p, set()).add(dest)
        out += [(start, p, d) for p, d in by_path.items()]
    out.sort(key=lambda r: len(r[1]))
    return out


def _build_list_possible_convoys(self) -> None:
    """Replaces Game._build_list_possible_convoys: same two tables, from convoy_routes instead of the map's
    precomputed list. The engine clears them (clear_cache) whenever units move."""
    if self.convoy_paths_possible is not None:
        return
    fleets = {
        unit[2:]
        for power in self.powers.values()
        for unit in power.units
        if unit[0] == "F" and self.map.area_type(unit[2:]) in ("WATER", "PORT")
    }
    self.convoy_paths_possible, self.convoy_paths_dest = [], {}
    for start, path, dests in convoy_routes(self.map, fleets):
        self.convoy_paths_possible.append((start, set(path), set(dests)))
        for dest in dests:
            self.convoy_paths_dest.setdefault(start, {}).setdefault(dest, []).append(set(path))


EngineGame._build_list_possible_convoys = _build_list_possible_convoys

CLASSIC_POWERS = ["AUSTRIA", "ENGLAND", "FRANCE", "GERMANY", "ITALY", "RUSSIA", "TURKEY"]
RULES = ["NO_DEADLINE", "ALWAYS_WAIT", "IGNORE_ERRORS"]

SEASONS = {"S": "Spring", "F": "Fall", "W": "Winter"}
PHASE_TYPES = {"M": "Movement", "R": "Retreats", "A": "Adjustments"}


def phase_label(name: Optional[str]) -> str:
    if not name or len(name) < 6 or name[0] not in SEASONS:
        return name or ""
    try:
        year = str(int(name[1:5]))
    except ValueError:
        year = name[1:5]
    return f"{SEASONS[name[0]]} {year} {PHASE_TYPES.get(name[5], '')}".strip()


def load_map(map_name: str):
    """The engine's Map for a map name or .map path (cached by the engine)."""
    return _engine_map.Map(map_name)


def new_game(map_name: str = "standard") -> EngineGame:
    return EngineGame(map_name=map_name, rules=list(RULES))


def load(state_json: str, map_name: Optional[str] = None) -> EngineGame:
    data = json.loads(state_json)
    if map_name:
        data["map"] = map_name  # generated maps live at a content-addressed path that may move
    return from_saved_game_format(data)


def powers(game: EngineGame) -> List[str]:
    return sorted(game.powers)


def dump(game: EngineGame) -> str:
    return json.dumps(to_saved_game_format(game))


def _state(game: EngineGame) -> dict:
    s = game.get_state()
    return {
        "units": {p: list(u) for p, u in s["units"].items()},
        "retreats": {p: {u: list(d) for u, d in r.items()} for p, r in s["retreats"].items()},
        "centers": {p: list(c) for p, c in s["centers"].items()},
        "influence": {p: list(i) for p, i in s["influence"].items()},
        "builds": s["builds"],
    }


def board(game: EngineGame) -> dict:
    out = _state(game)
    out["phase"] = game.get_current_phase()
    out["phase_type"] = game.phase_type
    out["phase_label"] = phase_label(out["phase"])
    out["eliminated"] = [p for p in powers(game) if game.powers[p].is_eliminated()]
    out["victory"] = int(game.victory[0]) if game.victory else None
    return out


_PO_CACHE: "OrderedDict[int, tuple]" = OrderedDict()


def _all_orders(game: EngineGame) -> Dict[str, List[str]]:
    """get_all_possible_orders() is the slow call; memoise it per game object + phase."""
    key = id(game)
    phase = game.get_current_phase()
    hit = _PO_CACHE.get(key)
    if hit and hit[0] is game and hit[1] == phase:
        _PO_CACHE.move_to_end(key)
        return hit[2]
    orders = game.get_all_possible_orders()
    _PO_CACHE[key] = (game, phase, orders)
    while len(_PO_CACHE) > 32:
        _PO_CACHE.popitem(last=False)
    return orders


def possible_orders(game: EngineGame, power: str) -> Dict[str, List[str]]:
    if game.is_game_done:
        return {}
    locs = game.get_orderable_locations(power)
    if not locs:
        return {}
    if game.phase_type == "A" and game.get_state()["builds"][power]["count"] == 0:
        return {}
    all_orders = _all_orders(game)
    return {loc: sorted(all_orders.get(loc, [])) for loc in locs if all_orders.get(loc)}


def needs_orders(game: EngineGame, power: str) -> bool:
    return bool(possible_orders(game, power))


def _province(loc: str) -> str:
    return loc.split("/")[0].upper()


_COASTS: Dict[str, FrozenSet[str]] = {}


def _coasts(m) -> FrozenSet[str]:
    """Provinces an army can be convoyed from or to."""
    if m.name not in _COASTS:
        _COASTS[m.name] = frozenset(l.upper() for l in m.locs if m.area_type(l) in _cp.COAST_TYPES and "/" not in l)
    return _COASTS[m.name]


def _can_convoy(m, loc: str) -> bool:
    return m.area_type(loc) in ("WATER", "PORT")


def convoy_options(game: EngineGame) -> Optional[dict]:
    """What order entry offers for convoys in a movement phase: an army on any coast may order a move by convoy
    to any other coast, and a fleet at sea may convoy any such army to any coast. Whether a route of fleets
    actually exists is decided at adjudication (an order without one is void)."""
    if game.phase_type != "M" or game.is_game_done:
        return None
    coasts = _coasts(game.map)
    units = [u for p in game.powers.values() for u in p.units]
    return {
        "coasts": sorted(coasts),
        "armies": sorted(u for u in units if u[0] == "A" and u[2:] in coasts),
        "fleets": sorted(u for u in units if u[0] == "F" and _can_convoy(game.map, u[2:])),
        # coasts next to each such fleet, to keep the dropdown short (clicking offers any army)
        "near": {
            u: sorted({a for a in _abuts(game.map, u[2:]) if a in coasts})
            for u in units
            if u[0] == "F" and _can_convoy(game.map, u[2:])
        },
    }


def _convoy_order_loc(game: EngineGame, power: str, order: str) -> Optional[str]:
    """The ordering unit's location if `order` is one of convoy_options' orders for this power, else None."""
    if game.phase_type != "M":
        return None
    t = order.split()
    coasts, mine = _coasts(game.map), set(game.powers[power].units)
    if len(t) == 5 and t[0] == "A" and t[2] == "-" and t[4] == "VIA":
        ok = f"A {t[1]}" in mine and t[1] in coasts and t[3] in coasts and t[3] != t[1]
        return t[1] if ok else None
    if len(t) == 7 and t[0] == "F" and t[2] == "C" and t[3] == "A" and t[5] == "-":
        armies = {u for p in game.powers.values() for u in p.units if u[0] == "A"}
        ok = (f"F {t[1]}" in mine and _can_convoy(game.map, t[1]) and f"A {t[4]}" in armies
              and t[4] in coasts and t[6] in coasts and t[6] != t[4])
        return t[1] if ok else None
    return None


def validate_orders(game: EngineGame, power: str, orders: List[str]) -> List[str]:
    """Return the cleaned order list or raise ValueError with a readable reason."""
    options = possible_orders(game, power)
    by_order = {}
    for loc, opts in options.items():
        for o in opts:
            by_order.setdefault(o, loc)

    cleaned: List[str] = []
    used_provinces = set()
    builds = disbands = waives = 0
    for raw in orders:
        order = " ".join(str(raw).upper().split())
        if order not in by_order:
            loc = _convoy_order_loc(game, power, order)
            if loc is None:
                raise ValueError(f"Illegal order: {order}")
            by_order[order] = loc
        if order == "WAIVE":
            waives += 1
            cleaned.append(order)
            continue
        prov = _province(by_order[order])
        if prov in used_provinces:
            raise ValueError(f"More than one order for {prov}")
        used_provinces.add(prov)
        if game.phase_type == "A":
            if order.endswith(" B"):
                builds += 1
            elif order.endswith(" D"):
                disbands += 1
        cleaned.append(order)

    if game.phase_type == "A":
        count = game.get_state()["builds"][power]["count"]
        if count > 0 and builds + waives > count:
            raise ValueError(f"You may build at most {count} unit(s)")
        if count < 0 and disbands > -count:
            raise ValueError(f"You only need to disband {-count} unit(s)")
    return cleaned


def _unit(order: str) -> str:
    return " ".join(order.split()[:2])


def _set_orders(game: EngineGame, orders_by_power: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """Give the engine everyone's orders. Returns, per power, the movement orders it refused (IGNORE_ERRORS drops
    them silently): a convoy with no route of fleets, mostly."""
    refused = {}
    for power in powers(game):
        submitted = [" ".join(str(o).upper().split()) for o in orders_by_power.get(power, [])]
        game.set_orders(power, submitted)
        kept = {_unit(o) for o in game.get_orders(power)}
        if game.phase_type == "M":
            units = set(game.powers[power].units)
            refused[power] = [o for o in submitted if _unit(o) in units and _unit(o) not in kept]
    return refused


def _record_void(game: EngineGame, phase: str, refused: Dict[str, List[str]]) -> None:
    """Put refused orders back into the phase's history as void, so players see the order failed (the unit held)."""
    if phase not in game.order_history or phase not in game.result_history:
        return
    for power, orders in refused.items():
        for o in orders:
            game.order_history[phase].setdefault(power, []).append(o)
            game.result_history[phase][_unit(o)] = [VOID]


def process(game: EngineGame, orders_by_power: Dict[str, List[str]]) -> None:
    phase = game.get_current_phase()
    refused = _set_orders(game, orders_by_power)
    game.process()
    _record_void(game, phase, refused)


# ---- adjacency (derived from the engine map, so it works for every variant)

_ADJ_CACHE: Dict[str, List[dict]] = {}


def adjacency(map_name: str) -> List[dict]:
    """Every link the engine allows a unit to move along: [{a, b, type: army|fleet|both}].

    Army links join provinces; fleet links into split-coast provinces end at the coast
    (e.g. SPA/NC), exactly as the adjudicator sees them. Convoy routes are not links.
    Cached per map; generated maps are content-addressed, so a name never changes meaning.
    """
    key = map_name
    if key in _ADJ_CACHE:
        return _ADJ_CACHE[key]
    m = new_game(map_name).map
    abut = {k.upper(): [n.upper() for n in v] for k, v in m.loc_abut.items()}
    kinds: Dict[tuple, set] = {}
    for loc in sorted(abut):
        for other in abut[loc]:
            pair = tuple(sorted((loc, other)))
            for unit, kind in (("A", "army"), ("F", "fleet")):
                if m.abuts(unit, loc, "-", other) and m.abuts(unit, other, "-", loc):
                    kinds.setdefault(pair, set()).add(kind)
    out = [
        {"a": a, "b": b, "type": "both" if len(k) == 2 else next(iter(k))}
        for (a, b), k in sorted(kinds.items())
    ]
    _ADJ_CACHE[key] = out
    return out


# ---- sandbox: a private what-if board, carried by the client as a one-phase snapshot

def _trim(game: EngineGame) -> EngineGame:
    for h in (game.state_history, game.order_history, game.result_history, game.message_history):
        h.clear()
    return game


def sandbox_from(game: EngineGame, phase: Optional[str] = None) -> EngineGame:
    """A history-free copy of the game at `phase` (default: the live phase)."""
    if phase and phase != game.get_current_phase():
        if phase not in game.state_history:
            raise ValueError("No such phase")
        data = game.get_phase_from_history(phase)
        fresh = EngineGame(map_name=game.map_name, rules=list(RULES))
        fresh.set_phase_data(data)
        return _trim(fresh)
    return _trim(load(dump(game), game.map_name))


def sandbox_load(state_json: str, map_name: str) -> EngineGame:
    data = json.loads(state_json)
    if not isinstance(data, dict) or not isinstance(data.get("phases"), list) or len(data["phases"]) != 1:
        raise ValueError("Bad sandbox state")
    data["map"] = map_name  # never trust the client's map or rules
    data["rules"] = list(RULES)
    return from_saved_game_format(data)


def sandbox_process(game: EngineGame, orders_by_power: Dict[str, List[str]]) -> dict:
    """Adjudicate one sandbox phase. Orders the engine refuses (a convoy with no route) come back void."""
    phase = game.get_current_phase()
    refused = _set_orders(game, {p: o[:60] for p, o in orders_by_power.items()})
    accepted = {p: list(game.get_orders(p)) for p in powers(game)}
    game.process()
    _record_void(game, phase, refused)
    orders = {p: accepted[p] + refused.get(p, []) for p in accepted}  # what each power entered, kept or void
    results = game.result_history.get(phase, {}) if phase in game.result_history else {}
    last = {
        "phase": phase,
        "phase_label": phase_label(phase),
        "orders": {p: list(o) for p, o in orders.items() if o},
        "results": {str(u): [str(r) for r in res] for u, res in results.items()},
    }
    _trim(game)
    return last


def sandbox_view(game: EngineGame) -> dict:
    done = is_done(game)
    return {
        "state": dump(game),
        "board": board(game),
        "possible": {} if done else {p: o for p in powers(game) if (o := possible_orders(game, p))},
        "convoy": None if done else convoy_options(game),
        "winner": solo_winner(game),
    }


def solo_winner(game: EngineGame) -> Optional[str]:
    need = int(game.victory[0]) if game.victory else len(game.map.scs) // 2 + 1
    for p in powers(game):
        if len(game.get_centers(p)) >= need:
            return p
    return None


def is_done(game: EngineGame) -> bool:
    return bool(game.is_game_done) or solo_winner(game) is not None


def alive_powers(game: EngineGame) -> List[str]:
    return [p for p in powers(game) if not game.powers[p].is_eliminated()]


# ---- history (read straight from the stored JSON, no engine needed) ----

def history_index(state_json: str) -> List[str]:
    phases = json.loads(state_json)["phases"]
    return [p["name"] for p in phases[:-1]]  # last entry is the live phase


def history_phase(state_json: str, name: str) -> Optional[dict]:
    phases = json.loads(state_json)["phases"]
    for i, ph in enumerate(phases[:-1]):
        if ph["name"] == name:
            st = ph["state"]
            return {
                "phase": ph["name"],
                "phase_label": phase_label(ph["name"]),
                "phase_type": ph["name"][-1],
                "units": st.get("units", {}),
                "retreats": st.get("retreats", {}),
                "centers": st.get("centers", {}),
                "influence": st.get("influence", {}),
                "builds": st.get("builds", {}),
                "orders": ph.get("orders", {}),
                "results": {u: [str(r) for r in res] for u, res in (ph.get("results") or {}).items()},
                "next_phase": phases[i + 1]["name"],
            }
    return None
