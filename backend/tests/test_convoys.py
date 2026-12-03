"""Convoys are found when a phase needs them (engine.convoy_routes), not precomputed when a map loads: the engine's
precompute takes over 1 GB for a Westeros-sized map and OOM-killed the 512 MB server. Order entry offers convoys
from any coast to any coast; adjudication decides, and an order with no route of fleets is void."""
import os
import pickle
import random

import pytest

from app import engine
from app.variants import registry


def _shipped_table(map_name):
    """The convoy table diplomacy ships inside the package for one of its own maps (not ~/.cache, which differs
    from machine to machine)."""
    from diplomacy import settings
    from diplomacy.utils import convoy_paths as cp

    with open(cp.INTERNAL_CACHE_PATH, "rb") as f:
        shipped = pickle.load(f)
    key = cp._get_cache_key(os.path.join(settings.PACKAGE_DIR, "maps", map_name + ".map"))
    assert key in shipped, f"diplomacy doesn't ship a convoy table for {map_name}"
    return shipped[key]


def _expected(table, fleets):
    """What the engine's own Game._build_list_possible_convoys keeps from a precomputed table."""
    return {
        (start, frozenset(path), frozenset(dests))
        for n in range(1, len(fleets) + 1)
        for start, path, dests in table.get(n, [])
        if path <= fleets
    }


# The maps diplomacy 1.2.0 ships tables for (ancmed isn't one: it's computed on first load).
@pytest.mark.parametrize("map_name,trials", [("standard", 300), ("modern", 60), ("standard_age_of_empires", 60)])
def test_search_matches_the_engines_shipped_tables(map_name, trials):
    table = _shipped_table(map_name)
    m = engine.load_map(map_name)
    seas = sorted(loc.upper() for loc in m.locs if m.area_type(loc) in ("WATER", "PORT"))
    rng = random.Random(map_name)
    for _ in range(trials):
        fleets = set(rng.sample(seas, rng.randint(1, min(14, len(seas)))))
        got = {(s, p, frozenset(d)) for s, p, d in engine.convoy_routes(m, fleets)}
        assert got == _expected(table, fleets), sorted(fleets)


def test_loading_a_map_never_precomputes_convoys(monkeypatch):
    from diplomacy.utils import convoy_paths as cp

    def boom(*a, **k):
        raise AssertionError("precomputed convoy paths")

    monkeypatch.setattr(cp, "_build_convoy_paths_cache", boom)
    for slug in registry.builtin_slugs():  # the Westeros maps have no shipped table
        g = engine.new_game(registry._builtin(slug).engine_map)
        engine.possible_orders(g, sorted(g.powers)[0])
        g.process()


def _game(units):
    g = engine.new_game("standard")
    for power in g.powers:
        g.set_units(power, units.get(power, []), reset=True)
    return g


def test_convoy_options_and_validation():
    g = _game({"ENGLAND": ["A LON", "F NTH", "F EDI"], "FRANCE": ["A BRE"]})
    opts = engine.convoy_options(g)
    assert opts["fleets"] == ["F NTH"] and "A LON" in opts["armies"] and "A BRE" in opts["armies"]
    assert "NWY" in opts["coasts"] and "MUN" not in opts["coasts"]
    assert opts["near"]["F NTH"] == ["BEL", "DEN", "EDI", "HOL", "LON", "NWY", "YOR"]
    ok = ["A LON - SPA VIA", "F NTH C A BRE - NWY"]  # no route for either, but adjudication decides
    assert engine.validate_orders(g, "ENGLAND", ok) == ok
    for bad in (["F EDI C A LON - NWY"], ["A LON - MUN VIA"], ["A LON - LON VIA"], ["F NTH C A PAR - NWY"]):
        with pytest.raises(ValueError):
            engine.validate_orders(g, "ENGLAND", bad)


def test_split_coast_destinations():
    """Split-coast provinces (SPA, STP, BUL) are offered as one coast: an army lands in the province."""
    g = _game({"FRANCE": ["A GAS", "F MAO"]})
    assert {"SPA", "STP", "BUL"} <= set(engine.convoy_options(g)["coasts"])
    assert not any("/" in c for c in engine.convoy_options(g)["coasts"])
    assert engine.validate_orders(g, "FRANCE", ["A GAS - SPA VIA", "F MAO C A GAS - SPA"])
    with pytest.raises(ValueError):
        engine.validate_orders(g, "FRANCE", ["A GAS - SPA/NC VIA"])
    phase = g.get_current_phase()
    engine.process(g, {"FRANCE": ["A GAS - SPA VIA", "F MAO C A GAS - SPA"]})
    assert "A SPA" in g.powers["FRANCE"].units and phase in g.result_history


def test_convoys_resolve_and_routeless_orders_are_void():
    g = _game({"ENGLAND": ["A LON", "F NTH", "F NWG"], "FRANCE": ["A BRE"]})
    phase = g.get_current_phase()
    engine.process(g, {"ENGLAND": ["A LON - CLY VIA", "F NTH C A LON - CLY", "F NWG C A LON - CLY"],
                       "FRANCE": ["A BRE - NWY VIA"]})
    assert "A CLY" in g.powers["ENGLAND"].units  # a two-fleet chain convoy
    assert "A BRE" in g.powers["FRANCE"].units
    assert "A BRE - NWY VIA" in g.order_history[phase]["FRANCE"]
    assert [str(r) for r in g.result_history[phase]["A BRE"]] == ["void"]
    saved = engine.history_phase(engine.dump(g), phase)
    assert saved["results"]["A BRE"] == ["void"] and "A BRE - NWY VIA" in saved["orders"]["FRANCE"]


def test_sandbox_reports_void_orders():
    g = _game({"FRANCE": ["A BRE"]})
    last = engine.sandbox_process(g, {"FRANCE": ["A BRE - NWY VIA"]})
    assert last["orders"]["FRANCE"] == ["A BRE - NWY VIA"] and last["results"]["A BRE"] == ["void"]


def test_sandbox_lists_only_entered_orders():
    g = engine.new_game("standard")
    last = engine.sandbox_process(g, {"FRANCE": ["A PAR - BUR"]})
    assert last["orders"] == {"FRANCE": ["A PAR - BUR"]}  # powers that gave no orders aren't listed
