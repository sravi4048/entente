"""Thin wrapper around the DATC-compliant `diplomacy` adjudicator.

Everything that touches the rules engine lives here so the rest of the app
only deals with plain JSON-able data.
"""
import json
import threading
from collections import OrderedDict
from typing import Dict, List, Optional

from diplomacy import Game as EngineGame
from diplomacy.engine import map as engine_map
from diplomacy.utils.export import from_saved_game_format, to_saved_game_format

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


# ---- loading maps
# The first time the engine loads a map it computes the map's convoy paths with a pool of worker processes
# (one per CPU; over 1 GB for a Westeros-sized map) and saves them under $HOME/.cache. The Docker build bakes
# every built-in's paths into the image (bake_convoy_cache), so on the server only an uploaded map computes,
# once, with $HOME on the data volume; first loads go one at a time so two can't stack up.
_MAP_LOCK = threading.Lock()


def ensure_map(map_name: str) -> None:
    """Load a map into the engine's cache, one map at a time. Cheap once loaded."""
    if map_name in engine_map.MAP_CACHE:
        return
    with _MAP_LOCK:
        if map_name not in engine_map.MAP_CACHE:
            engine_map.Map(map_name)


def bake_convoy_cache(map_names: List[str]) -> int:
    """Docker build step: load each map once and store its convoy paths in the engine's internal cache, which
    ships inside the image, so the live server never computes them. Returns how many maps were added."""
    import os
    import pickle

    from diplomacy.utils import convoy_paths as cp

    for name in map_names:
        ensure_map(name)  # computes into the external cache ($HOME/.cache) if the map isn't cached yet
    if not os.path.exists(cp.EXTERNAL_CACHE_PATH):
        return 0
    with open(cp.EXTERNAL_CACHE_PATH, "rb") as f:
        external = pickle.load(f)
    with open(cp.INTERNAL_CACHE_PATH, "rb") as f:
        internal = pickle.load(f)
    if external.get("__version__") != internal.get("__version__"):
        raise RuntimeError("convoy cache versions differ")
    added = {k: v for k, v in external.items() if k != "__version__" and k not in internal}
    internal.update(added)
    with open(cp.INTERNAL_CACHE_PATH, "wb") as f:
        pickle.dump(internal, f)
    return len(added)


def new_game(map_name: str = "standard") -> EngineGame:
    ensure_map(map_name)
    return EngineGame(map_name=map_name, rules=list(RULES))


def load(state_json: str, map_name: Optional[str] = None) -> EngineGame:
    data = json.loads(state_json)
    if map_name:
        data["map"] = map_name  # generated maps live at a content-addressed path that may move
    ensure_map(data.get("map") or "standard")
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
            raise ValueError(f"Illegal order: {order}")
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


def process(game: EngineGame, orders_by_power: Dict[str, List[str]]) -> None:
    for power in powers(game):
        game.set_orders(power, orders_by_power.get(power, []))
    game.process()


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
        fresh = new_game(game.map_name)
        fresh.set_phase_data(data)
        return _trim(fresh)
    return _trim(load(dump(game), game.map_name))


def sandbox_load(state_json: str, map_name: str) -> EngineGame:
    data = json.loads(state_json)
    if not isinstance(data, dict) or not isinstance(data.get("phases"), list) or len(data["phases"]) != 1:
        raise ValueError("Bad sandbox state")
    data["map"] = map_name  # never trust the client's map or rules
    data["rules"] = list(RULES)
    ensure_map(map_name)
    return from_saved_game_format(data)


def sandbox_process(game: EngineGame, orders_by_power: Dict[str, List[str]]) -> dict:
    """Adjudicate one sandbox phase. Illegal orders are dropped (IGNORE_ERRORS)."""
    phase = game.get_current_phase()
    accepted = {}
    for p in powers(game):
        game.set_orders(p, [" ".join(str(o).upper().split()) for o in orders_by_power.get(p, [])[:60]])
        accepted[p] = list(game.get_orders(p))  # illegal orders were dropped by IGNORE_ERRORS
    game.process()
    results = game.result_history.get(phase, {}) if phase in game.result_history else {}
    last = {
        "phase": phase,
        "phase_label": phase_label(phase),
        "orders": {p: o for p, o in accepted.items() if o},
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
