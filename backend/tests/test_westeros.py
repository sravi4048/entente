"""The committed Westeros data (app/maps/westeros-*/) loads in the engine, matches its scenario, and stays
within the balance guardrails. Nothing here builds a map: the site and the tests read the committed files."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from app import engine

ROOT = Path(__file__).resolve().parent.parent
MAPS = ROOT / "app" / "maps"
SOURCES = ROOT / "map_sources"
sys.path.insert(0, str(ROOT / "scripts"))
import westeros_balance as wb  # noqa: E402
import westeros_scenarios as ws  # noqa: E402
from make_westeros_map import RIVERS  # noqa: E402

KEYS = list(ws.SCENARIOS)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Each committed map: scenario key -> (source spec, data) with data.map_text/.geometry/.adjacency/.stats."""
    tmp = tmp_path_factory.mktemp("westeros")
    out = {}
    for k in KEYS:
        d = MAPS / f"westeros-{k}"
        meta = json.loads((d / "variant.json").read_text())
        path = tmp / f"{k}.map"
        path.write_text((d / meta["map_file"]).read_text())
        data = SimpleNamespace(
            meta=meta, path=str(path), map_text=path.read_text(),
            geometry=json.loads((d / "geometry.json").read_text()),
            adjacency=engine.adjacency(str(path)),
            stats={"supply_centers": meta["supply_centers"], "victory": meta["victory"]},
        )
        out[k] = (yaml.safe_load((SOURCES / f"westeros-{k}" / "spec.yaml").read_text()), data)
    return out


def graph_from(res):
    types = {}
    for line in res.map_text.splitlines():
        p = line.split()
        if len(p) > 2 and p[2] == "ABUTS":
            types[p[1].upper()] = p[0]
    # the harness applies the scenario's split coasts itself: fold "GOD/NC" links back into GOD
    rel = {}
    for e in res.adjacency:
        a, b = e["a"].split("/")[0], e["b"].split("/")[0]
        k = frozenset((a, b))
        rel[k] = e["type"] if rel.get(k, e["type"]) == e["type"] else "both"
    return {"adjacency": [{"a": a, "b": b, "type": t} for (a, b), t in ((tuple(sorted(k)), t) for k, t in rel.items())],
            "types": {c: t for c, t in types.items() if "/" not in c}}


@pytest.mark.parametrize("key", KEYS)
def test_loads_and_plays_a_turn(built, key):
    from diplomacy import Game
    _, data = built[key]
    g = Game(map_name=data.path, rules=["NO_DEADLINE", "ALWAYS_WAIT", "IGNORE_ERRORS"])
    assert data.meta["supply_centers"] == len(g.map.scs)
    assert data.meta["victory"] == len(g.map.scs) // 2 + 1 == g.victory[0]
    assert sorted(p["name"] for p in data.geometry["powers"]) == sorted(g.powers)
    g.process()  # one turn of holds
    assert g.get_current_phase().startswith("F")


@pytest.mark.parametrize("key", KEYS)
def test_data_matches_scenario(built, key):
    """engine.map was exported after the last edit to westeros_scenarios.yaml: powers, build sites, starting
    centers, units and supply centers all agree."""
    from diplomacy import Game
    _, data = built[key]
    sc = ws.SCENARIOS[key]
    g = Game(map_name=data.path, rules=["NO_DEADLINE", "ALWAYS_WAIT", "IGNORE_ERRORS"])
    for p in sc["powers"]:
        assert sorted(g.map.homes[p["name"]]) == sorted(p.get("builds", p["homes"])), p["name"]
        assert sorted(g.get_centers(p["name"])) == sorted(p["homes"]), p["name"]
        assert sorted(g.get_units(p["name"])) == sorted(p["units"]), p["name"]
    homes = {h for p in sc["powers"] for h in p["homes"] + p.get("builds", [])}
    assert set(g.map.scs) == homes | set(sc["neutrals"])


@pytest.mark.parametrize("key", KEYS)
def test_sources_match_scenario(built, key):
    """map_sources/westeros-<key>/spec.yaml was regenerated after the last edit to westeros_scenarios.yaml."""
    spec, _ = built[key]
    sc = ws.SCENARIOS[key]
    assert [(p["name"], p["homes"], p.get("centers", p["homes"]), p["units"]) for p in spec["powers"]] == \
        [(p["name"], p.get("builds", p["homes"]), p["homes"], p["units"]) for p in sc["powers"]]
    homes = {h for p in sc["powers"] for h in p["homes"] + p.get("builds", [])}
    assert {p["code"] for p in spec["provinces"] if p.get("sc")} == homes | set(sc["neutrals"])
    legs = [[a, b, "both"] for r in sc.get("rivers", []) for a, b in RIVERS[r][0]]
    assert spec["adjacency"]["add"] == [list(x) for x in sc.get("adj_add", [])] + legs


def test_build_sites_differ_from_starting_centers(built, tmp_path):
    """adwd: Euron starts owning DEE but builds at HAL; Griff may build at Lannister's KIN once it holds it."""
    from diplomacy import Game
    _, res = built["adwd-9p"]
    assert "CENTERS PYK WYK DEE" in res.map_text
    path = tmp_path / "w.map"
    path.write_text(res.map_text)
    g = Game(map_name=str(path), rules=["NO_DEADLINE", "ALWAYS_WAIT", "IGNORE_ERRORS"])
    assert set(g.get_centers("EURON")) == {"PYK", "WYK", "DEE"}
    assert "HAL" in g.map.homes["EURON"] and "DEE" not in g.map.homes["EURON"]
    assert "KIN" in g.map.homes["GRIFF"] and "KIN" in g.get_centers("LANNISTER")
    assert "HAL" in g.map.scs and "HAL" not in sum((g.get_centers(p) for p in g.powers), [])


@pytest.mark.parametrize("key", KEYS)
def test_island_centers_can_be_taken(built, key):
    """Island centers have more than one neighbour, so a dislodged unit there can retreat (and the holder can be
    wiped out): the Iron Islands are joined by straits, Fair Isle touches two seas, Dragonstone has a strait to
    Driftmark (no center), and the Stepstones are a sea. (Bear Island, a neutral in 298-7p/8p, still has one.)"""
    from diplomacy import Game
    _, res = built[key]
    nb = {}
    for e in res.adjacency:
        a, b = e["a"].split("/")[0], e["b"].split("/")[0]
        nb.setdefault(a, set()).add(b)
        nb.setdefault(b, set()).add(a)
    g = Game(map_name=res.path, rules=["NO_DEADLINE", "ALWAYS_WAIT", "IGNORE_ERRORS"])
    assert {c: len(nb[c]) for c in ("HAL", "ORK", "FAI", "DRA") if len(nb[c]) < 2} == {}
    assert "DRF" in nb["DRA"] and "DRF" not in g.map.scs
    assert g.map.area_type("STE") == "WATER" and "STE" in g.map.scs


def test_fleet_takes_the_stepstones(built):
    """The Stepstones are a sea center: a fleet that ends the year there owns it."""
    from diplomacy import Game
    _, res = built["adwd-9p"]
    g = Game(map_name=res.path, rules=["NO_DEADLINE", "ALWAYS_WAIT", "IGNORE_ERRORS"])
    g.set_orders("DORNE", ["F SUN - STE"])
    g.process()
    g.process()
    assert "STE" in g.get_centers("DORNE")


def test_home_rings_only_when_build_sites_differ(built):
    """The board rings home centers only where build sites differ from the starting centers (adwd)."""
    adwd = {p["name"]: p for p in built["adwd-9p"][1].geometry["powers"]}
    assert "HAL" in adwd["EURON"]["homes"] and "KIN" in adwd["GRIFF"]["homes"]
    for key in ("298-7p", "298-8p", "298-9p"):
        assert all("homes" not in p for p in built[key][1].geometry["powers"])


def test_river_fleets_can_sail(built, tmp_path):
    """Inland river provinces are coasts the engine lets fleets move through."""
    from diplomacy import Game
    _, res = built["298-8p"]
    path = tmp_path / "w.map"
    path.write_text(res.map_text)
    g = Game(map_name=str(path), rules=["NO_DEADLINE", "ALWAYS_WAIT", "IGNORE_ERRORS"])
    po = g.get_all_possible_orders()
    assert "F MAI - HRN" in po["MAI"]
    # Harrenhal is a Tully home on the river, so Tully may build fleets there (they sail the Trident)
    assert "HRN" in g.get_centers("TULLY") and "HRN" in g.map.homes["TULLY"]
    assert g.map.area_type("HRN") == "COAST"


@pytest.mark.parametrize("key", KEYS)
def test_balance_guardrails(built, key, monkeypatch):
    """Coarse static checks against gross breakage; real balance is tuned with westeros_balance.py --sim."""
    _, res = built[key]
    monkeypatch.setattr(wb, "_BASE", graph_from(res))
    sc = ws.SCENARIOS[key]
    assert wb.valid(sc), "each power: 3-5 homes, homes±1 units"
    rows = wb.metrics(sc)["rows"]
    mean_vor = sum(r["vor"] for r in rows.values()) / len(rows)
    powers = {p["name"]: p for p in sc["powers"]}
    for name, r in rows.items():
        # a power that starts with more centers than units already has a year-1 build without taking a neutral
        spare = len(powers[name]["homes"]) > len(powers[name]["units"])
        assert r["y1"] > 0 or spare, f"{name} can't reach any neutral center in the first year"
        assert r["nb"] >= 2, f"{name} has fewer than two neighbours"
        # loose: nearest-home territory is a weak proxy (adwd Brotherhood tops it but sims mid-table)
        assert abs(r["vor"] - mean_vor) <= 0.55 * mean_vor, f"{name} territory {r['vor']:.1f} vs mean {mean_vor:.1f}"


def test_alliance_bots(built, monkeypatch, tmp_path):
    """--allies pairs powers symmetrically, and a short allied self-play game runs on the real engine."""
    import random
    pairs = wb._pair_up([p["name"] for p in ws.SCENARIOS["298-7p"]["powers"]], random.Random(1))
    assert all(b in pairs[a] and a in pairs[b] for a in pairs for b in pairs[a])
    assert sorted(len(v) for v in pairs.values()) == [0, 1, 1, 1, 1, 1, 1]
    _, res = built["298-7p"]
    monkeypatch.setattr(wb, "_BASE", graph_from(res))
    path = tmp_path / "w.map"
    path.write_text(res.map_text)
    out = wb._play((str(path), ws.SCENARIOS["298-7p"], 0, 2, True))
    assert sum(out["final"].values()) <= res.stats["supply_centers"]
