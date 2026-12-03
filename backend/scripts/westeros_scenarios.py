"""Game layers for the Westeros map: who starts where, which provinces are centers, adjacency overrides.

The data lives in westeros_scenarios.yaml. All scenarios share one province geometry
(make_westeros_map.py); westeros_balance.py scores and tunes them without touching any pixels.

Each scenario:
    title, year, subtitle, blurb   art title, start year, art subtitle, one-line description
    variant_name                   (optional) text in the site name "Westeros (...)"; default = subtitle.
                                   Each scenario uploads as its own variant, slug westeros-<key>
    powers                         [{name, adjective, color, homes, units, builds?}]: homes = centers owned at the
                                   start; builds (optional, default = homes) = build sites, may be shared.
                                   NOTE: the generated upload spec.yaml names these the other way round:
                                   there `homes` = build sites (our `builds`) and `centers` = our `homes`.
    neutrals                       neutral supply centers
    adj_add / adj_remove           [[A, B, kind]] / [[A, B]] in the upload spec's format
    rivers                         (optional) navigable river routes (make_westeros_map.RIVERS)
    coasts                         (optional) {PROV: {NC: [fleet neighbours]}}: split coasts, so a fleet can't sail
                                   through a narrow province from one sea to the other
    keep_neutral                   (optional) centers the balance search must leave neutral
    keep_home                      (optional) {center: POWER} homes the balance search must not move
"""
from __future__ import annotations

import os

import yaml

PATH = os.path.join(os.path.dirname(__file__), "westeros_scenarios.yaml")
HEADER = ("# Game layers for the Westeros map (see westeros_scenarios.py). Edited by hand or by\n"
          "# `westeros_balance.py --apply`; regenerate the upload files with make_westeros_map.py.\n"
          "# Careful: here `homes` = centers owned at the start and `builds` = build sites. The upload spec.yaml\n"
          "# uses `homes` for build sites and `centers` for starting centers.\n")


def load() -> dict:
    with open(PATH) as f:
        return yaml.safe_load(f)


def save(data: dict) -> None:
    with open(PATH, "w") as f:
        f.write(HEADER + yaml.safe_dump(data, sort_keys=False, width=120, default_flow_style=None))


SCENARIOS = load()
