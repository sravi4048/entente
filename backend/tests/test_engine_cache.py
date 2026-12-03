"""The Docker build bakes built-in maps' convoy paths into the engine's internal cache (app/bake.py), so the live
server never computes them: computing a big map's paths needs over 1 GB and ran the 512 MB VM out of memory."""
import pickle

from app import engine
from app.variants import registry


def test_bake_merges_new_maps_into_the_internal_cache(tmp_path, monkeypatch):
    from diplomacy.utils import convoy_paths as cp

    internal, external = tmp_path / "internal.pkl", tmp_path / "external.pkl"
    pickle.dump({"__version__": "v1", "old": {1: []}}, internal.open("wb"))
    pickle.dump({"__version__": "v1", "old": {1: ["stale"]}, "new": {1: [("A", {"B"}, {"C"})]}}, external.open("wb"))
    monkeypatch.setattr(cp, "INTERNAL_CACHE_PATH", str(internal))
    monkeypatch.setattr(cp, "EXTERNAL_CACHE_PATH", str(external))
    assert engine.bake_convoy_cache([]) == 1
    merged = pickle.load(internal.open("rb"))
    assert merged == {"__version__": "v1", "old": {1: []}, "new": {1: [("A", {"B"}, {"C"})]}}
    assert engine.bake_convoy_cache([]) == 0  # nothing new the second time


def test_every_builtin_has_an_engine_map_to_bake():
    names = registry.engine_map_names()
    assert len(names) == len(registry.builtin_slugs())
    assert {"standard", "ancmed", "modern"} <= set(names)
    assert sum(n.endswith(".map") for n in names) == 4  # the Westeros engine.map files


def test_ensure_map_loads_once():
    from diplomacy.engine import map as engine_map

    engine.ensure_map("standard")
    first = engine_map.MAP_CACHE["standard"]
    engine.ensure_map("standard")
    assert engine_map.MAP_CACHE["standard"] is first
