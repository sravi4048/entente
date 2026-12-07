"""Generate the 'Westeros' variant as an upload-ready set (map.png + mask.png + spec.yaml).

    python scripts/make_westeros_map.py [--scenario K | --all] [--no-art] [--sources DIR] [maps_dir]
    # writes app/maps/westeros-<key>/ (the data the site reads) and map_sources/westeros-<key>/ (spec.yaml,
    # mask.png, start.png, adjacency.png). Run by hand; the site never builds maps.

Geography comes from westeros_data/westeros_ref.json, a cropped extract of the
fan-made GOT-Inspired-Map GIS data (cadaei, theMountainGoat and Tear; CC BY-NC-SA
3.0; github.com/mapbox/GOT-Inspired-Map): the real coastline, islands, kingdom
borders, the Wall, mountains, lakes, rivers, roads and castle locations. Because
it is derived from that data, the generated map is also CC BY-NC-SA 3.0.

Provinces are seeded at the castles they are named for and grown by a warped
Voronoi split inside each kingdom, so kingdom borders follow the source map.
Impassable ranges and passes: the Mountains of the Moon (with the Bloody Gate
on the High Road) and the Red Mountains along Dorne's border (with the Prince's
Pass and the Boneway).

Who starts where lives in westeros_scenarios.py; all scenarios share this geometry.
Geometry is cached under scripts/.westeros_cache/ keyed by a hash of the tables below.
"""
from __future__ import annotations

import functools
import io
import json
import os
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import mapbuild  # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
from westeros_scenarios import SCENARIOS  # noqa: E402

GEOM_VERSION = 3  # bump when geometry code (not just the tables below) changes
CACHE_DIR = os.path.join(os.path.dirname(__file__), ".westeros_cache")
MAPS_DIR = os.path.join(os.path.dirname(__file__), "..", "app", "maps")
SOURCES_DIR = os.path.join(os.path.dirname(__file__), "..", "map_sources")

REF = json.load(open(os.path.join(os.path.dirname(__file__), "westeros_data", "westeros_ref.json")))
LON0, LON1, LAT0, LAT1 = 0.0, 28.6, -12.2, 37.8
SC = 48.0  # pixels per map degree
W, H = int(round((LON1 - LON0) * SC)), int(round((LAT1 - LAT0) * SC))


def px(lon, lat):
    return ((lon - LON0) * SC, (LAT1 - lat) * SC)


def ring_px(ring):
    return [px(*c) for c in ring]


PLACES = REF["places"]


def at(name, dlon=0.0, dlat=0.0):
    lon, lat = PLACES[name]
    return lon + dlon, lat + dlat


# ------------------------------------------------------------------ provinces
# Land provinces: code -> (name, (lon, lat) seed, weight). The kingdom comes from the source map.
LAND = {
    # The North (and the Gift)
    "STW": ("Shadow Tower", (16.75, 34.35), 0),        # west end of the Wall, on the Bay of Ice
    "CBL": ("Castle Black", (18.85, 34.3), 0),
    "EWS": ("Eastwatch", (20.55, 34.25), 0),           # east end of the Wall, on the Bay of Seals
    "LAS": ("Last Hearth", at("Last Hearth"), 0),
    "KAR": ("Karhold", at("Karhold"), 0),
    "DEE": ("Deepwood Motte", at("Deepwood Motte", -0.8, -0.5), 0),
    "WIN": ("Winterfell", at("Winterfell"), 10),
    "DRE": ("The Dreadfort", at("The Dreadfort"), 0),
    "HOW": ("Hornwood", at("Hornwood"), 0),
    "WWA": ("Widow's Watch", at("Widow's Watch", -0.6, 0.6), 0),
    "WHI": ("White Harbor", at("White Harbor"), 0),
    "TOR": ("Torrhen's Square", at("Torrhen's Square"), 0),
    "BRW": ("Barrowlands", at("Barrowton"), 0),
    "FLI": ("Flint's Finger", at("Flint's Finger", 0.6, 0.4), 0),
    "MOA": ("Moat Cailin", at("Moat Cailin"), 0),
    "NEC": ("Greywater Watch", at("Greywater Watch"), 0),
    # The Riverlands
    "TWI": ("The Twins", at("The Twins", 0.4, 0.0), 0),
    "SEG": ("Seagard", at("Seagard", -0.2, -0.6), 12),
    "FMK": ("Fairmarket", at("Fairmarket", 0.6, 0.2), 0),
    "RIV": ("Riverrun", at("Riverrun", 0.45, 0.25), 0),
    "WAY": ("Wayfarer's Rest", (12.55, 8.75), 6),
    "HRN": ("Harrenhal", at("Harrenhal"), 0),
    "MAI": ("Maidenpool", at("Maidenpool", -0.5, -0.3), 0),   # Riverlands shore at the head of the Bay of Crabs
    "STY": ("Stoney Sept", at("Stoney Sept", 0.6, 0.4), 0),
    # The Vale
    "FIN": ("The Fingers", at("Coldwater", 0.4, 0.0), 0),
    "EYR": ("The Eyrie", at("The Eyrie", 0.5, 0.4), 0),
    "HHM": ("Heart's Home", at("Heart's Home", 0.6, 0.6), 0),
    "RUN": ("Runestone", at("Longbow Hall", 0.2, -1.0), 0),
    "GTN": ("Gulltown", at("Gulltown", -0.4, -0.5), 0),
    "RDF": ("Redfort", at("Redfort", -0.3, -0.7), 0),
    # The Westerlands
    "CRG": ("The Crag", at("Banefort", 0.0, -0.4), 6),
    "ASM": ("Ashemark", at("Ashemark", 0.3, 0.0), 0),
    "GOL": ("Golden Tooth", at("Golden Tooth", 0.4, -0.5), -6),
    "ROC": ("Casterly Rock", at("Faircastle", 0.6, -0.6), 0),
    "LAN": ("Lannisport", at("Lannisport", 0.4, -0.4), 0),
    "DDN": ("Deep Den", at("Deep Den", 0.0, 0.4), 0),
    "CRA": ("Crakehall", at("Crakehall", 0.8, -0.2), 0),
    # The Crownlands
    "KIN": ("King's Landing", at("King's Landing", -0.5, 0.3), 10),
    "DUS": ("Duskendale", at("Duskendale", -0.2, 0.4), 0),
    "ROS": ("Rosby", at("Antlers", -0.2, -0.6), 0),
    "CRK": ("Crackclaw Point", at("Dyre Den", -0.6, -0.4), 0),
    "MAS": ("Massey's Hook", at("Sharp Point", 0.0, -0.3), 0),
    # The Reach
    "GOG": ("Goldengrove", at("Goldengrove"), 0),
    "TUM": ("Tumbleton", at("Tumbleton"), 0),
    "BIT": ("Bitterbridge", at("Bitterbridge"), 0),
    "GRV": ("Grassy Vale", at("Grassy Vale"), 0),
    "OOK": ("Old Oak", at("Old Oak", 0.4, 0.0), 0),
    "HIG": ("Highgarden", at("Highgarden"), 0),
    "ASF": ("Ashford", at("Ashford", 0.15, 0.4), 0),  # lets Horn Hill reach Nightsong
    "BWK": ("Brightwater", at("Brightwater Keep", 0.0, 0.2), 0),
    "HOR": ("Horn Hill", at("Horn Hill", 0.4, 0.3), 0),
    "OLD": ("Oldtown", at("Oldtown", 0.4, 0.0), 0),
    # The Stormlands
    "KWO": ("Kingswood", at("Haystack Hall", -1.4, 0.8), 0),
    "BRO": ("Bronzegate", at("Bronzegate", 0.3, -0.3), 0),
    "STO": ("Storm's End", at("Storm's End", 0.2, -0.2), 8),
    "CWR": ("Cape Wrath", at("Rain House", -0.4, -0.3), 0),
    "SUM": ("Summerhall", at("Summerhall"), 0),
    "STH": ("Stonehelm", at("Stonehelm", 0.3, 0.0), 0),
    "MIS": ("Mistwood", at("Mistwood", 0.2, 0.0), 0),
    "NIG": ("Nightsong", at("Nightsong", 0.0, 0.5), 0),
    # Dorne
    "STA": ("Starfall", at("Starfall", 0.0, -0.3), 0),
    "SAN": ("Sandstone", at("Sandstone", 0.3, 0.0), 0),
    "KGV": ("Kingsgrave", at("Skyreach", 0.2, 0.0), 0),
    "YRO": ("Yronwood", at("Yronwood", 0.0, -0.3), 0),
    "HEL": ("Hellholt", at("Hellholt", -0.3, -0.2), 0),
    "VAI": ("Vaith", at("Vaith", -0.1, -0.7), 0),  # off the coast: Yronwood and Godsgrace share a border
    "GOD": ("Godsgrace", at("Godsgrace", 0.0, 0.2), 0),
    "GHO": ("Ghost Hill", at("Ghost Hill", -0.4, 0.3), 0),
    "SUN": ("Sunspear", at("Sunspear", 0.2, -0.3), 0),
}

# Island provinces: code -> (name, [source island names], region)
ISLANDS = {
    "BEA": ("Bear Island", ["Bear Island"], "north"),
    "SKA": ("Skagos", ["Skagos", "Skane"], "north"),
    "PYK": ("Pyke", ["Pyke", "Saltcliffe"], "iron"),
    "WYK": ("Great Wyk", ["Great Wyk", "Old Wyk"], "iron"),
    "HAL": ("Harlaw", ["Harlaw"], "iron"),
    "ORK": ("Orkmont", ["Orkmont", "Blacktyde"], "iron"),
    "FAI": ("Fair Isle", ["Fair Isle"], "west"),
    "SIS": ("The Three Sisters", ["Longsister", "Sweetsister", "Littlesister"], "vale"),
    "DRA": ("Dragonstone", ["Dragonstone"], "crown"),
    "DRF": ("Driftmark", ["Driftmark"], "crown"),  # no center; a strait to Dragonstone (scenario adj_add)
    "TAR": ("Tarth", ["Tarth"], "storm"),
    "ARB": ("The Arbor", ["The Arbor"], "reach"),
    "SHD": ("Shield Islands", ["Shield Islands"], "reach"),
}
IMPASSABLE_ISLANDS = {"SKA"}
# Only part of a source island group belongs to the province: name -> test on the island's centre (lon, lat).
ISLAND_FILTER = {}
# Source islands drawn as scenery inside a sea province: sea code -> island names (drawn when their centre lies in
# that sea). The Stepstones are a sea province holding a center, so only fleets go there and can always retreat.
DECOR_ISLANDS = {"STE": ["Stepstones", "Bloodstone", "Grey Gallows"]}
# Hand-placed names where the automatic spot collides with markers: code -> (lon, lat, font size).
LABEL_AT = {
    "FAI": (5.55, 7.0, 12),    # in open water west of the island
    "ROC": (4.65, 5.68, 12),   # just offshore of the headland, which the markers fill
    "MAS": (25.0, 4.78, 12),   # offshore in the Straits: the unit fills the hook, King's Landing is next door
    "GOL": (12.02, 6.3, 11),   # south-east of the unit, clear of the center marker
    "WAY": (13.08, 7.15, 10),  # below the unit in the narrow border province (two lines)
    "DRA": (25.3, 7.5, 12),    # Dragonstone and Driftmark: names clear of the strait between them
    "DRF": (23.55, 6.15, 12),
    "STE": (27.3, -9.0, 12),   # among the islets, clear of the title in the corner
    "LLT": (1.05, -1.0, 12),   # edge strips: the automatic spot lands in a corner
    "ESS": (28.05, 12.0, 10),
}
LABEL_LINES = {"WAY": ["Wayfarer's", "Rest"], "MAS": ["Massey's", "Hook"], "LLT": ["LONELY", "LIGHT"], "ESS": ["COAST", "OF", "ESSOS"]}
BEYOND = ("BEY", "Beyond the Wall")
FIXED_NAMES = {"MOO": "Mountains of the Moon", "BLG": "The Bloody Gate", "RMO": "Red Mountains",
               "PRI": "Prince's Pass", "BON": "The Boneway"}
FIXED_REGION = {"MOO": "vale", "BLG": "vale", "RMO": "dorne", "PRI": "dorne", "BON": "dorne"}
IMPASSABLE_FIXED = {"MOO", "RMO"}
# Pairs of provinces whose shared border becomes part of the Mountains of the Moon.
MOUNTAIN_SEAMS = []  # none: Maidenpool and Redfort meet below the southern end of the range
# Passes as (lon, lat) polylines and their width in pixels.
PASSES = {
    "BLG": ([(16.9, 11.0), (18.2, 11.4), (19.4, 11.7), (19.9, 12.0)], 30),
    "PRI": ([(13.5, -3.6), (13.9, -4.9), (14.25, -6.4)], 30),
    "BON": ([(18.7, -3.3), (17.9, -4.4), (17.2, -5.9), (16.9, -6.6)], 30),
}

SEAS = {  # code -> (name, [(lon, lat, weight), ...])
    "BOI": ("Bay of Ice", [(11.5, 33.0, 0), (6.0, 34.0, 0)]),
    "NSS": ("North Sunset Sea", [(2.0, 27.0, 0), (2.0, 21.0, 0), (2.0, 15.0, 0)]),
    "BLZ": ("Blazewater Bay", [(8.0, 20.0, 10)]),
    "IRB": ("Ironman's Bay", [(11.0, 12.6, 0), (11.5, 15.5, 0)]),
    # north and east of Fair Isle, and down Casterly Rock's shore to the South Sunset Sea
    "GSO": ("Golden Sound", [(5.0, 8.6, 0), (7.1, 7.9, 0), (6.55, 6.4, 10), (6.1, 5.95, 10)]),
    "SSS": ("South Sunset Sea", [(3.0, 1.5, 0), (3.0, -3.0, 0), (5.4, 4.6, 0)]),  # includes the waters off Lannisport
    # open ocean along the west edge, outside the Sunset seas; an arm reaches east to Fair Isle's western shore
    "LLT": ("Lonely Light", [(0.0, y, 0) for y in (13.0, 10.5, 8.0, 5.5, 3.0, 0.5, -2.0, -4.5, -7.0, -9.5)]
            + [(x, 7.3, -6) for x in (1.6, 2.8, 4.0, 5.0, 5.9)] + [(6.35, 7.05, -6), (6.6, 7.4, 0)]),
    "RED": ("Redwyne Straits", [(6.0, -8.6, 0)]),
    "WSU": ("West Summer Sea", [(4.0, -12.0, 0), (9.0, -11.7, 0), (15.0, -11.7, 0)]),  # reaches west to Lonely Light
    # the old East Summer Sea, named for the islets in it (scenery: see DECOR_ISLANDS)
    "STE": ("The Stepstones", [(21.0, -11.7, 0), (25.8, -10.0, 0), (26.2, -6.5, 0), (26.7, -3.4, 0),
                               (29.0, -6.0, 0), (29.0, -9.0, 0)]),
    "SOD": ("Sea of Dorne", [(20.5, -6.0, 10), (23.5, -6.0, 0)]),
    "SHB": ("Shipbreaker Bay", [(24.6, -1.0, 0), (25.3, -3.9, 0)]),
    "STT": ("Straits of Tarth", [(26.0, 2.6, 0), (25.8, -0.8, 0)]),
    # Driftmark lies in the Gullet (south and west of it), Blackwater Bay keeping its shore with Crackclaw Point
    "GLT": ("The Gullet", [(25.2, 6.6, 0), (25.9, 8.6, 0), (23.5, 6.3, 0), (23.0, 6.6, -6)]),
    "BLA": ("Blackwater Bay", [(22.0, 5.2, 10), (22.4, 7.05, 0)]),
    "BOC": ("Bay of Crabs", [(22.5, 9.9, 10)]),
    "NAR": ("Narrow Sea", [(27.0, 11.5, 0), (27.0, 15.5, 0), (27.2, 18.5, 0)]),
    # a strip along the east edge, Shivering Sea down to the East Summer Sea; STE/STT keep it off Shipbreaker Bay
    # and the Stepstones
    "ESS": ("Coast of Essos", [(29.4, y, 0) for y in (20.0, 18.0, 15.5, 13.0, 10.5, 8.0, 5.5, 3.0, 0.5)]
            + [(29.2, -2.0, 0)]),
    "BTE": ("The Bite", [(19.0, 18.5, 0), (22.5, 18.8, 0), (25.4, 16.5, 0)]),
    "SHI": ("Shivering Sea", [(27.5, 24.0, 0), (27.5, 29.0, 0)]),
    "BOS": ("Bay of Seals", [(23.5, 34.0, 0)]),
}

HOUSE_REGION = {"Stark": "north", "Night's Watch": "north", "Wildlings": "beyond", "Greyjoy": "iron",
                "Lannister": "west", "Tully": "river", "Arryn": "vale", "Targaryen": "crown",
                "Tyrell": "reach", "Baratheon": "storm", "Martell": "dorne"}
REGIONS = ["north", "river", "vale", "west", "crown", "reach", "storm", "dorne", "iron", "beyond"]
REGION_TINT = {
    "beyond": "#e9eef0", "north": "#d5dad6", "river": "#dcd5bb", "vale": "#d0dbe3", "west": "#ebcfae",
    "crown": "#e4cbc4", "reach": "#d0e0b0", "storm": "#e9daa6", "dorne": "#f0c890", "iron": "#c4c1bb",
}
ART_RIVERS = {"Blackwater Rush", "Green Fork", "Blue Fork", "Red Fork", "Fever", "White Knife", "Last River",
              "Weeping Water", "Mander", "Blueburn", "Cockleswent", "Honeywine", "Torentine", "Brimstone",
              "Greenblood", "The Vaith", "The Scourge", "Wendwater", "Antler", "Milkwater", None}


# Navigable rivers: a scenario lists the routes it enables in `rivers`. Each leg becomes a fleet+army link
# and every province on it is marked coastal, so fleets can sail upriver (they can't convoy from there).
RIVERS = {  # route -> ([legs], [REF river indices drawn as navigable, clipped to the stretch between route provinces])
    # Only these waterways are navigable, and scenarios enable them in this order (a prefix of the list).
    # Greywater Watch (NEC) needs no entry: it already borders both the Bite and Ironman's Bay.
    "trident": ([("MAI", "HRN"), ("HRN", "FMK"), ("FMK", "TWI")], [15, 5]),  # lower Trident, Green Fork
    "blackwater": ([("KIN", "ROS"), ("ROS", "HRN")], [3, 4]),  # Blackwater Rush
    "mander": ([("BWK", "HIG"), ("HIG", "ASF"), ("ASF", "BIT")], [38]),  # Mander
}


def river_legs(sc) -> list:
    return [leg for r in (sc or {}).get("rivers", []) for leg in RIVERS[r][0]]


# ------------------------------------------------------------------ geometry
def poly_mask(pts) -> np.ndarray:
    img = Image.new("L", (W, H), 0)
    ImageDraw.Draw(img).polygon([(float(x), float(y)) for x, y in pts], fill=255)
    return np.array(img) > 0


def line_mask(pts, width) -> np.ndarray:
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    d.line([(float(x), float(y)) for x, y in pts], fill=255, width=int(width), joint="curve")
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=255)
    return np.array(img) > 0


def noise(scale: int, amp: float, seed: int) -> np.ndarray:
    r = np.random.default_rng(seed)
    gw, gh = max(2, W // scale + 2), max(2, H // scale + 2)
    g = r.uniform(-1, 1, (gh, gw)).astype(np.float32)
    up = cv2.resize(g, (gw * scale, gh * scale), interpolation=cv2.INTER_CUBIC)[:H, :W]
    return up * amp


def warp_grid(seed: int):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx = noise(160, 22, seed) + noise(45, 7, seed + 1) + noise(14, 2.5, seed + 2)
    dy = noise(160, 22, seed + 3) + noise(45, 7, seed + 4) + noise(14, 2.5, seed + 5)
    return xx + dx, yy + dy


_WARP = []


def warp():
    if not _WARP:
        _WARP.extend(warp_grid(7))
    return _WARP


def voronoi(region: np.ndarray, seeds, labels: np.ndarray, ids) -> None:
    ys, xs = np.nonzero(region)
    if not len(ys):
        return
    wx, wy = warp()
    pxs, pys = wx[ys, xs], wy[ys, xs]
    best = np.full(len(ys), np.inf, dtype=np.float32)
    lab = np.zeros(len(ys), dtype=np.int32)
    for (sx, sy, w), i in zip(seeds, ids):
        dd = np.hypot(pxs - sx, pys - sy) - w
        hit = dd < best
        best[hit] = dd[hit]
        lab[hit] = i
    labels[ys, xs] = lab


def cleanup(labels: np.ndarray, region: np.ndarray, ids) -> None:
    """Keep each label's largest piece; hand stray fragments to the neighbour they touch most."""
    for _ in range(3):
        changed = False
        for i in ids:
            m = ((labels == i) & region).astype(np.uint8)
            n, comp, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=4)
            if n <= 2:
                continue
            keep = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
            for c in range(1, n):
                if c == keep:
                    continue
                frag = comp == c
                ring = cv2.dilate(frag.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
                ring &= ~frag & region & (labels != i)
                vals = labels[ring]
                if len(vals):
                    labels[frag] = np.bincount(vals).argmax()
                    changed = True
        if not changed:
            break


def fill_nearest(lab: np.ndarray, where: np.ndarray, allowed=None) -> None:
    """Give unlabelled pixels in `where` the label of the nearest labelled pixel (optionally only `allowed` labels)."""
    src = lab.copy()
    if allowed is not None:
        src[~np.isin(src, list(allowed))] = 0
    for _ in range(600):
        empty = where & (lab == 0)
        if not empty.any():
            return
        grown = cv2.dilate(src.astype(np.float32), np.ones((3, 3), np.uint8)).astype(np.int32)
        take = empty & (grown > 0)
        if not take.any():
            return
        lab[take] = grown[take]
        src[take] = grown[take]


_DIST_CACHE = {}


def snap_inland(pt, free, reach=60, inward=9):
    """Castles often sit on the coastline; move a seed to solid land nearby, a little away from the edge."""
    key = id(free)
    if key not in _DIST_CACHE:
        _DIST_CACHE.clear()
        _DIST_CACHE[key] = cv2.distanceTransform(np.pad(free.astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    dist = _DIST_CACHE[key]
    x, y = int(pt[0]), int(pt[1])
    y0, y1, x0, x1 = max(0, y - reach), min(H, y + reach + 1), max(0, x - reach), min(W, x + reach + 1)
    win = dist[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0:y1, x0:x1]
    far = np.hypot(xx - x, yy - y)
    if dist[min(max(y, 0), H - 1), min(max(x, 0), W - 1)] >= 4:
        return pt
    # prefer close pixels that are at least `inward` px from the edge (or as deep as available)
    depth = np.minimum(win, inward)
    score = depth * 3 - far
    score[win <= 0] = -1e9
    j = int(np.argmax(score))
    return float(xx.ravel()[j]), float(yy.ravel()[j])


def all_codes():
    return [BEYOND[0]] + list(LAND) + list(FIXED_NAMES) + list(ISLANDS) + list(SEAS)


def region_map(land: np.ndarray):
    reg = np.zeros((H, W), np.int32)
    for k in REF["kingdoms"]:
        m = poly_mask(ring_px(k["ring"])) & land
        reg[m & (reg == 0)] = REGIONS.index(HOUSE_REGION[k["house"]]) + 1
    fill_nearest(reg, land)
    # The source borders are straight-edged polygons; give them the same organic wobble as province borders.
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    wx = xx + noise(90, 9, 31) + noise(28, 3.5, 32)
    wy = yy + noise(90, 9, 33) + noise(28, 3.5, 34)
    xi = np.clip(np.rint(wx), 0, W - 1).astype(np.int32)
    yi = np.clip(np.rint(wy), 0, H - 1).astype(np.int32)
    warped = reg[yi, xi]
    warped[~land] = 0
    fill_nearest(warped, land)
    return warped


def wall_line():
    return [px(*c) for c in sorted(REF["wall"], key=lambda c: c[0])]


def build_labels():
    land = np.zeros((H, W), bool)
    for ring in REF["coast"]:
        land |= poly_mask(ring_px(ring))
    island_px = {}
    for isl in REF["islands"]:
        keep = ISLAND_FILTER.get(isl["name"])
        if keep:
            clon = sum(c[0] for c in isl["ring"]) / len(isl["ring"])
            clat = sum(c[1] for c in isl["ring"]) / len(isl["ring"])
            if not keep(clon, clat):
                continue
        island_px.setdefault(isl["name"], []).append(ring_px(isl["ring"]))
    codes = all_codes()
    idx = {c: i + 1 for i, c in enumerate(codes)}
    labels = np.zeros((H, W), dtype=np.int32)

    # Beyond the Wall: land north of the Wall, extended flat to both coasts.
    wl = wall_line()
    north_poly = [(-5, wl[0][1]), *wl, (W + 5, wl[-1][1]), (W + 5, -5), (-5, -5)]
    beyond = land & poly_mask(north_poly)
    labels[beyond] = idx[BEYOND[0]]
    fixed = beyond.copy()

    reg = region_map(land)
    rid = {r: REGIONS.index(r) + 1 for r in REGIONS}
    reg[(reg == rid["beyond"]) & ~beyond] = rid["north"]  # wildling-claimed land south of the Wall
    xx = np.arange(W)[None, :]

    # Mountains of the Moon: the source range inside the Vale, west of the Eyrie, minus the Bloody Gate.
    mtn = np.zeros((H, W), bool)
    for ring in REF["mountains"]:
        mtn |= poly_mask(ring_px(ring))
    vale = (reg == rid["vale"]) & land
    passes = {c: line_mask([px(*p) for p in pts], w) & land for c, (pts, w) in PASSES.items()}
    moo_full = mtn & vale & (xx < px(19.45, 0)[0])
    # Taper the northern end and roughen the eastern edge, so the range doesn't read as a rectangle.
    yy = np.arange(H)[:, None]
    ytop = np.nonzero(moo_full.any(1))[0].min()
    taper = (1 - np.clip((yy - ytop) / 190.0, 0, 1)) ** 1.6 * 80
    wobble = 8 * np.sin(yy / 23.0) + 5 * np.sin(yy / 8.7 + 1.3) + 3 * np.sin(yy / 4.1 + 0.4)
    ridge = 14 + 9 * np.sin(xx / 15.0 + 0.7) + 4 * np.sin(xx / 6.3)  # ragged northern tip instead of a flat edge
    moo = mtn & vale & (xx < px(19.45, 0)[0] - taper + wobble) & (yy > ytop + ridge)
    # keep the Vale sealed overland: always keep a strip along its land border with the Riverlands
    outside = (land & ~vale & ~beyond).astype(np.uint8)
    near = cv2.dilate(outside, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (41, 41))) > 0
    moo |= moo_full & near
    blg = passes["BLG"] & vale & (xx < px(19.6, 0)[0])
    moo &= ~passes["BLG"]

    # Red Mountains: a band along Dorne's land border, minus the Prince's Pass and the Boneway.
    dorne = (reg == rid["dorne"]) & land
    other = land & ~dorne & ~beyond
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    border = ((cv2.dilate(dorne.astype(np.uint8), k5) > 0) & other) | ((cv2.dilate(other.astype(np.uint8), k5) > 0) & dorne)
    band = (cv2.dilate(border.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (34, 34))) > 0) & land
    pri = passes["PRI"] & band
    bon = passes["BON"] & band
    rmo = band & ~passes["PRI"] & ~passes["BON"]
    for c, m in (("MOO", moo), ("BLG", blg), ("RMO", rmo), ("PRI", pri), ("BON", bon)):
        m = m & ~fixed
        labels[m] = idx[c]
        fixed |= m

    island_any = np.zeros((H, W), bool)
    for c, (_, names, _) in ISLANDS.items():
        m = np.zeros((H, W), bool)
        for n in names:
            for ring in island_px.get(n, []):
                m |= poly_mask(ring)
        m &= ~land
        labels[m] = idx[c]
        island_any |= m

    # Voronoi inside each kingdom's connected pieces.
    free = land & ~fixed
    seeds_px = {c: snap_inland(px(*v[1]), free) for c, v in LAND.items()}
    for r in REGIONS:
        n, comp = cv2.connectedComponents((free & (reg == rid[r])).astype(np.uint8), connectivity=4)
        for kk in range(1, n):
            zone = comp == kk
            items = []
            for c, (x, y) in seeds_px.items():
                xi, yi = int(x), int(y)
                if 0 <= xi < W and 0 <= yi < H and zone[yi, xi]:
                    items.append((c, x, y, LAND[c][2]))
            if not items:
                continue
            ids = [idx[c] for c, *_ in items]
            voronoi(zone, [(x, y, w) for _, x, y, w in items], labels, ids)
            cleanup(labels, zone, ids)
    # land no seed reached (small kingdom fragments) joins the nearest ordinary land province
    fill_nearest(labels, land & (labels == 0), allowed={idx[c] for c in LAND})
    fill_nearest(labels, land & (labels == 0))
    # The Mountains of the Moon run down to the Bay of Crabs: no overland route from Maidenpool into the Vale.
    for a, b in MOUNTAIN_SEAMS:
        ma, mb = (labels == idx[a]).astype(np.uint8), (labels == idx[b]).astype(np.uint8)
        kk = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (23, 23))
        seam = ((cv2.dilate(ma, kk) > 0) & (mb > 0)) | ((cv2.dilate(mb, kk) > 0) & (ma > 0))
        labels[seam & land] = idx["MOO"]

    sea = ~land & ~island_any
    sea_seeds, sea_ids = [], []
    for c, (_, pts) in SEAS.items():
        for lon, lat, w in pts:
            x, y = px(lon, lat)
            sea_seeds.append((x, y, w))
            sea_ids.append(idx[c])
    voronoi(sea, sea_seeds, labels, sea_ids)
    cleanup(labels, sea, [idx[c] for c in SEAS])
    missing = [c for c in codes if not (labels == idx[c]).any()]
    if missing:
        raise SystemExit(f"provinces with no pixels (seed outside its kingdom?): {missing}")
    region_of_code = {}
    for c in LAND:
        m = labels == idx[c]
        region_of_code[c] = REGIONS[int(np.bincount(reg[m]).argmax()) - 1]
    return labels, codes, idx, land, region_of_code


# ------------------------------------------------------------------ spec
def mask_colors(codes):
    rng = np.random.default_rng(99)
    used, out = [], {}
    for c in codes:
        for _ in range(20000):
            rgb = tuple(int(v) for v in rng.integers(30, 250, size=3))
            if all(max(abs(rgb[i] - u[i]) for i in range(3)) > 20 for u in used):
                break
        used.append(rgb)
        out[c] = "#%02x%02x%02x" % rgb
    return out


def province_name(c):
    if c == BEYOND[0]:
        return BEYOND[1]
    if c in LAND:
        return LAND[c][0]
    if c in SEAS:
        return SEAS[c][0]
    if c in ISLANDS:
        return ISLANDS[c][0]
    return FIXED_NAMES[c]


def impassable(c):
    return c == BEYOND[0] or c in IMPASSABLE_ISLANDS or c in IMPASSABLE_FIXED


def spec_power(p):
    """Scenario power -> upload spec power. The scenario's `homes` are the centers it starts with and `builds`
    (optional) its build sites; the spec calls build sites `homes` and starting centers `centers`."""
    out = {"name": p["name"], "adjective": p["adjective"], "color": p["color"], "homes": list(p.get("builds", p["homes"]))}
    if "builds" in p:
        out["centers"] = list(p["homes"])
    out["units"] = list(p["units"])
    return out


def split_rule(scen) -> str:
    cs = list(scen.get("coasts", {}))
    if not cs:
        return ""
    names = [province_name(c) for c in cs]
    listed = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]
    return (f" {listed} have two coasts, like Spain: a fleet there is on one coast and can't sail straight "
            "through from one side to the other.")


def coast_removals(scen) -> list:
    """Coast-to-coast fleet links follow from shared seas, so a sea that washes two coasts of a split province would
    link a neighbour to both. Drop the links the scenario's coast lists leave out, e.g. [MIS/SC, STO]."""
    out = []
    if not scen.get("coasts"):
        return out
    fleet = {}
    for e in base_graph()["adjacency"]:
        if e["type"] in ("fleet", "both"):
            fleet.setdefault(e["a"], set()).add(e["b"])
            fleet.setdefault(e["b"], set()).add(e["a"])
    for c, coasts in scen["coasts"].items():
        lands = {x for xs in coasts.values() for x in xs if x not in SEAS}
        for cn, xs in coasts.items():  # only seas this coast shares with another coast can leak a link across
            shared = {x for x in xs if x in SEAS and any(x in ys for o, ys in coasts.items() if o != cn)}
            out += [[f"{c}/{cn}", x] for x in sorted(lands - set(xs)) if fleet.get(x, set()) & shared]
    return out


def make_spec(codes, colors, scen):
    homes = {h for p in scen["powers"] for h in p["homes"] + p.get("builds", [])}
    scs = homes | set(scen["neutrals"])
    legs = river_legs(scen)
    on_river = {c for leg in legs for c in leg}
    provs = []
    for c in codes:
        p = {"code": c, "name": province_name(c), "type": "sea" if c in SEAS else ("coast" if c in on_river else "land"),
             "color": colors[c]}
        if c in scs:
            p["sc"] = True
        if impassable(c):
            p["impassable"] = True
        if c in scen.get("coasts", {}):  # the spec lists seas only; land links per coast follow from shared seas
            p["coasts"] = [{"name": n, "seas": [x for x in xs if x in SEAS]} for n, xs in scen["coasts"][c].items()]
        provs.append(p)
    n_sc = len(scs)
    n_pw = len(scen["powers"])
    return {
        # each scenario is its own variant on the site: distinct name, stable slug (westeros-298-7p, ...)
        "name": f"Westeros ({scen.get('variant_name', scen['subtitle'])})",
        "slug": f"westeros-{scen['key']}",
        "description": f"{scen['blurb']} {n_pw} players, {n_sc} centers, {n_sc // 2 + 1} to win.",
        "start_year": scen["year"],
        "victory": n_sc // 2 + 1,
        "build_anywhere": False,
        "color_tolerance": 8,
        "tokens": "heraldic",
        "powers": [spec_power(p) for p in scen["powers"]],
        "provinces": provs,
        "adjacency": {"add": [list(x) for x in scen.get("adj_add", [])] + [[a, b, "both"] for a, b in legs],
                      "remove": [list(x) for x in scen.get("adj_remove", [])] + coast_removals(scen)},
        "rules": ("Standard Diplomacy rules. Impassable: Beyond the Wall, Skagos, the Mountains of the Moon and the Red "
                  "Mountains. The Vale is entered overland only through the Bloody Gate, the North only through "
                  "Moat Cailin, and Dorne only through the Prince's Pass and the Boneway." + split_rule(scen) + "\n\n"
                  "Map geography derived from the GOT-Inspired-Map GIS data compiled by cadaei, theMountainGoat and Tear "
                  "(github.com/mapbox/GOT-Inspired-Map), based on the books by George R. R. Martin. Licensed CC BY-NC-SA "
                  "3.0 (creativecommons.org/licenses/by-nc-sa/3.0/); province borders and game data added."),
    }


# ------------------------------------------------------------------ art
def hexrgb(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


@functools.lru_cache(None)
def font_dir() -> str:
    """DejaVu Serif is the art's typeface. Linux has it in /usr/share/fonts; elsewhere point WESTEROS_FONT_DIR at a
    folder holding DejaVuSerif*.ttf (matplotlib ships them in mpl-data/fonts/ttf)."""
    dirs = [os.environ.get("WESTEROS_FONT_DIR", ""), "/usr/share/fonts/truetype/dejavu"]
    try:
        import matplotlib
        dirs.append(os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf"))
    except ImportError:
        pass
    for d in dirs:
        if d and os.path.exists(os.path.join(d, "DejaVuSerif-Bold.ttf")):
            return d
    sys.exit("DejaVu Serif fonts not found: set WESTEROS_FONT_DIR (the art would otherwise fall back to a tiny font)")


@functools.lru_cache(None)
def font(size, bold=False, italic=False):
    style = "-BoldItalic" if bold and italic else "-Bold" if bold else "-Italic" if italic else ""
    return ImageFont.truetype(os.path.join(font_dir(), f"DejaVuSerif{style}.ttf"), size)


def crossing(labels, ia, ib, touch=4):
    """Closest pixel pair between two provinces, or (None, None) if they already share a border."""
    pts = []
    for i in (ia, ib):
        m = (labels == i).astype(np.uint8)
        edge = m & ~(cv2.erode(m, np.ones((3, 3), np.uint8)) > 0)
        ys, xs = np.nonzero(edge)
        k = max(1, len(xs) // 1500)
        pts.append(np.stack([xs[::k], ys[::k]], 1).astype(np.float32))
    dd = np.hypot(pts[0][:, None, 0] - pts[1][None, :, 0], pts[0][:, None, 1] - pts[1][None, :, 1])
    i, j = np.unravel_index(int(dd.argmin()), dd.shape)
    if dd[i, j] <= touch:
        return None, None
    return tuple(pts[0][i]), tuple(pts[1][j])


def region_of(c, region_of_code):
    if c == BEYOND[0]:
        return "beyond"
    if c in LAND:
        return region_of_code[c]
    if c in ISLANDS:
        return ISLANDS[c][2]
    return FIXED_REGION[c]


def draw_art(labels, codes, idx, land, region_of_code, geometry, sc=None) -> Image.Image:
    is_sea = np.isin(labels, [idx[c] for c in SEAS])
    rgb = np.zeros((H, W, 3), np.float32)
    rgb[:] = hexrgb("#a9c6d6")
    for c in codes:
        if c in SEAS:
            continue
        col = REGION_TINT[region_of(c, region_of_code)]
        if c in IMPASSABLE_FIXED:
            col = "#b39a86"
        elif c in IMPASSABLE_ISLANDS:
            col = "#b9b6ae"
        rgb[labels == idx[c]] = hexrgb(col)
    rgb += (noise(60, 6, 21) + noise(12, 3, 22))[..., None]
    rgb = np.clip(rgb, 0, 255).astype(np.uint8)

    edge = np.zeros((H, W), bool)
    edge[:, 1:] |= labels[:, 1:] != labels[:, :-1]
    edge[1:, :] |= labels[1:, :] != labels[:-1, :]
    landish = ~is_sea
    coast = np.zeros((H, W), bool)
    coast[:, 1:] |= landish[:, 1:] != landish[:, :-1]
    coast[1:, :] |= landish[1:, :] != landish[:-1, :]
    k2 = np.ones((2, 2), np.uint8)
    sea_edge = cv2.dilate((edge & is_sea & ~coast).astype(np.uint8), k2) > 0
    land_edge = cv2.dilate((edge & ~is_sea & ~coast).astype(np.uint8), k2) > 0
    coast_w = cv2.dilate(coast.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    halo = cv2.dilate(landish.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))) > 0
    halo &= is_sea
    rgb[halo] = (rgb[halo] * 0.85 + np.array(hexrgb("#d3e3ea")) * 0.15).astype(np.uint8)
    img = Image.fromarray(rgb)

    # forests (faint), rivers, lakes, roads; borders are drawn on top afterwards
    ov = Image.new("L", (W, H), 0)
    for f in REF["forests"]:
        ImageDraw.Draw(ov).polygon(ring_px(f["ring"]), fill=34)
    img.paste(Image.new("RGB", (W, H), "#6f8f5a"), (0, 0), ov)
    d = ImageDraw.Draw(img)
    for r in REF["rivers"]:
        if r["name"] in ART_RIVERS:
            d.line(ring_px(r["line"]), fill="#6f9ab3", width=2, joint="curve")
    for route in (sc or {}).get("rivers", []):  # navigable stretch: first to last point inside the route's provinces
        legs, rivers = RIVERS[route]
        ids = {idx[c] for leg in legs for c in leg}
        for i in rivers:
            pts = ring_px(REF["rivers"][i]["line"])
            on = [k for k, (x, y) in enumerate(pts) if 0 <= x < W and 0 <= y < H and labels[int(y), int(x)] in ids]
            if on:
                d.line(pts[on[0]:on[-1] + 1], fill="#4f86a8", width=5, joint="curve")
    for lk in REF["lakes"]:
        d.polygon(ring_px(lk["ring"]), fill="#8fb4c9", outline="#6f9ab3")
    for rd in REF["roads"]:
        pts = ring_px(rd["line"])
        for i in range(0, len(pts) - 1, 2):
            d.line([pts[i], pts[i + 1]], fill="#9b876b", width=1)

    arr = np.array(img)
    arr[sea_edge] = hexrgb("#7d9fb4")
    arr[land_edge] = hexrgb("#7a6a55")
    arr[coast_w] = hexrgb("#3e3528")
    img = Image.fromarray(arr)
    d = ImageDraw.Draw(img)
    for sea_code, names in DECOR_ISLANDS.items():  # islets that are scenery, not provinces
        tint = REGION_TINT["dorne"]
        for isl in REF["islands"]:
            if isl["name"] not in names:
                continue
            ring = ring_px(isl["ring"])
            cx, cy = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
            if 0 <= cx < W and 0 <= cy < H and labels[int(cy), int(cx)] == idx[sea_code]:
                d.polygon(ring, fill=tint, outline="#3e3528", width=2)
    wl = wall_line()
    d.line(wl, fill="#f8fcff", width=8)
    d.line([(x, y - 4) for x, y in wl], fill="#8ea6b8", width=1)
    d.line([(x, y + 4) for x, y in wl], fill="#62788a", width=1)

    # added adjacencies between provinces that don't visibly touch: a dotted strait at the narrowest gap
    straits = []
    for a_, b_, *_ in (sc or {}).get("adj_add", []):
        pa, pb = crossing(labels, idx[a_], idx[b_])
        if pa is None:
            continue
        gap = float(np.hypot(pb[0] - pa[0], pb[1] - pa[1]))
        if gap < 40:  # a few-pixel gap would vanish under the coast lines: stretch the marker to stay visible
            ux, uy = (pb[0] - pa[0]) / gap, (pb[1] - pa[1]) / gap
            mx, my = (pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2
            pa, pb = (mx - ux * 20, my - uy * 20), (mx + ux * 20, my + uy * 20)
        straits.append((pa, pb))
        n = max(2, int(np.hypot(pb[0] - pa[0], pb[1] - pa[1]) // 6))
        for i in range(n + 1):
            x, y = pa[0] + (pb[0] - pa[0]) * i / n, pa[1] + (pb[1] - pa[1]) * i / n
            d.ellipse([x - 3.5, y - 3.5, x + 3.5, y + 3.5], fill="#f4efe4")
        for i in range(n + 1):
            x, y = pa[0] + (pb[0] - pa[0]) * i / n, pa[1] + (pb[1] - pa[1]) * i / n
            d.ellipse([x - 2.2, y - 2.2, x + 2.2, y + 2.2], fill="#3e3528")

    # names: largest free spot inside the province, clear of the unit and center markers
    k = geometry["scale"]
    provs = geometry["provinces"]
    occupied = np.zeros((H, W), np.uint8)
    for pa, pb in straits:  # keep names off the strait markers
        cv2.line(occupied, (int(pa[0]), int(pa[1])), (int(pb[0]), int(pb[1])), 1, 14)
    texts = []
    order = list(ISLANDS) + [c for c in codes if c not in ISLANDS and c not in SEAS] + list(SEAS)
    for c, (lon, lat, size) in LABEL_AT.items():  # pinned names claim their space first
        x, y = (int(v) for v in px(lon, lat))
        f = font(size, bold=c not in SEAS, italic=c in SEAS)
        lines = LABEL_LINES.get(c, [province_name(c)])
        bw = max(int(d.textlength(ln, font=f)) for ln in lines) + 10
        bh = (size + 2) * len(lines) + 16
        cv2.rectangle(occupied, (x - bw // 2, y - bh // 2), (x + bw // 2, y + bh // 2), 1, -1)
        texts.append((c, c in SEAS, x, y, f, lines, size + 2))
    for c in order:
        if c in LABEL_AT:
            continue
        name = province_name(c)
        sea = c in SEAS
        m = (labels == idx[c]).astype(np.uint8)
        g = provs.get(c)
        block, ublock = np.zeros_like(m), np.zeros_like(m)
        if g:
            cv2.circle(ublock, (int(g["unit"][0]), int(g["unit"][1])), int(19 * k) + 2, 1, -1)
            block |= ublock
            if "scpos" in g:
                cv2.circle(block, (int(g["scpos"][0]), int(g["scpos"][1])), int(12 * k) + 3, 1, -1)
        free_strict = m & (1 - block) & (1 - occupied)
        free_loose = m & (1 - ublock) & (1 - occupied) if c not in ISLANDS else np.zeros_like(m)
        words = name.split(" ")
        options = [[name]]
        if len(words) > 1:
            cut = (len(words) + 1) // 2
            options.append([" ".join(words[:cut]), " ".join(words[cut:])])
        placed = None
        for free, sizes in ((free_strict, (15, 14, 13, 12, 11, 10)), (free_loose, (12, 11, 10))):
            for size, lines in ((sz, ln) for sz in sizes for ln in options):
                f = font(size, bold=not sea, italic=sea)
                shown = [ln.upper() if sea else ln for ln in lines]
                tw = max(int(d.textlength(ln, font=f)) for ln in shown) + 6
                lh = size + 2
                ker = cv2.getStructuringElement(cv2.MORPH_RECT, (tw | 1, (lh * len(lines) + 12) | 1))
                fit = cv2.erode(free, ker, borderValue=0)
                if fit.any():
                    dist = cv2.distanceTransform(np.pad(fit, 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
                    y, x = divmod(int(dist.argmax()), W)
                    placed = (x, y, f, shown, lh)
                    break
            if placed:
                break
        if not placed:
            f = font(12, bold=not sea, italic=sea)
            ys, xs_ = np.nonzero(m)
            if c in ISLANDS:
                x, y = int(xs_.mean()), int(ys.max()) + 13
            else:
                src = m & (1 - ublock) if (m & (1 - ublock)).any() else m
                dist = cv2.distanceTransform(np.pad(src, 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
                y, x = divmod(int(dist.argmax()), W)
            placed = (x, y, f, [name], 14)
        x, y, f, shown, lh = placed
        bw = max(int(d.textlength(ln, font=f)) for ln in shown) + 10
        bh = lh * len(shown) + 16
        cv2.rectangle(occupied, (x - bw // 2, y - bh // 2), (x + bw // 2, y + bh // 2), 1, -1)
        texts.append((c, sea, x, y, f, shown, lh))

    # mountain peaks: full peaks on impassable ranges, small hills on the source map's other ranges
    mtn = np.zeros((H, W), bool)
    for ring in REF["mountains"]:
        mtn |= poly_mask(ring_px(ring))
    imp = np.isin(labels, [idx[c] for c in IMPASSABLE_FIXED])
    for mask_, size, n, fill, line in ((imp, (6, 10), 1600, "#a3826a", "#5e4a3a"),
                                       (mtn & ~imp & land & ~is_sea, (3, 5), 1100, "#b8a58f", "#8a7660")):
        ys, xs_ = np.nonzero(mask_)
        if not len(ys):
            continue
        r = np.random.default_rng(size[0] * 17)
        dist = cv2.distanceTransform(np.pad(mask_.astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
        for _ in range(n):
            j = r.integers(len(xs_))
            x, y = xs_[j], ys[j]
            if dist[y, x] < size[0] + 2 or occupied[max(0, y - 9):y + 9, max(0, x - 11):x + 11].any():
                continue
            s = r.uniform(*size)
            d.polygon([(x - s, y + s * 0.6), (x, y - s * 0.8), (x + s, y + s * 0.6)], fill=fill, outline=line)
            if size[0] > 4:
                d.line([(x, y - s * 0.8), (x + s * 0.3, y - s * 0.1)], fill="#f2ece2", width=2)
    m = labels == idx[BEYOND[0]]
    ys, xs_ = np.nonzero(m)
    r = np.random.default_rng(5)
    dist = cv2.distanceTransform(np.pad(m.astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
    for _ in range(300):
        j = r.integers(len(xs_))
        x, y = xs_[j], ys[j]
        if dist[y, x] < 10 or occupied[max(0, y - 9):y + 9, max(0, x - 8):x + 8].any():
            continue
        d.polygon([(x - 5, y + 6), (x, y - 7), (x + 5, y + 6)], fill="#9db0a8", outline="#6f8580")

    for c, sea, x, y, f, shown, lh in texts:
        col = "#2f5e7b" if sea else "#2b241a"
        halo_c = "#c2d8e3" if sea else "#f4efe3"
        y0 = y - len(shown) * lh / 2 + lh / 2 - 5
        for i, ln in enumerate(shown):
            d.text((x, y0 + i * lh), ln, fill=col, font=f, anchor="mm", stroke_width=2, stroke_fill=halo_c)
        if not impassable(c):
            d.text((x, y0 + len(shown) * lh - 3), c, fill="#6b5c48" if not sea else "#4f7a94", font=font(11),
                   anchor="mm", stroke_width=1, stroke_fill=halo_c)
    draw_coasts(d, labels, idx, geometry, sc)
    d.text((W - 26, H - 40), "WESTEROS", fill="#3e3528", font=font(34, bold=True), anchor="rb")
    d.text((W - 26, H - 80), (sc or {}).get("subtitle", "298 AC"), fill="#5a4c3a", font=font(16, italic=True), anchor="rb")
    d.text((W - 26, H - 14), "Geography: GOT-Inspired-Map (cadaei, theMountainGoat, Tear), CC BY-NC-SA 3.0",
           fill="#4f6a7a", font=font(10, italic=True), anchor="rb")
    return img


COAST_INK = ("#b5541c", "#6a3d9a", "#1d7a5a")  # one per coast of a split province
COAST_TAG_NUDGE = {"GOD/SC": (-24, 6)}  # keep the tag clear of the title text


def draw_coasts(d, labels, idx, geometry, sc) -> None:
    """Split coasts: trace each coast's shoreline in its own color and tag it (NC, SC, ...) just offshore, so players
    can see which seas each coast reaches. A fleet there sits on one coast and moves only along that coast's links.
    A sea that washes two coasts is split along the shore: each stretch goes to the coast whose own seas and
    neighbours lie nearest."""
    for c, coasts in (sc or {}).get("coasts", {}).items():
        m = (labels == idx[c]).astype(np.uint8)
        near = cv2.dilate(m, np.ones((3, 3), np.uint8)) > 0
        rim = near & ~m.astype(bool) & np.isin(labels, [idx[x] for x in SEAS])
        names = list(coasts)
        dist = []
        for cn in names:  # distance to what only this coast touches
            mine = set(coasts[cn]) - {x for o in names if o != cn for x in coasts[o]}
            anchor = (near & np.isin(labels, [idx[x] for x in mine])).astype(np.uint8)
            dist.append(cv2.distanceTransform(1 - anchor, cv2.DIST_L2, 5) if anchor.any() else np.full(m.shape, 1e9, np.float32))
        owner = np.full(m.shape, -1, np.int8)
        for s_ in {x for xs in coasts.values() for x in xs if x in SEAS}:
            who = [k for k, cn in enumerate(names) if s_ in coasts[cn]]
            px_ = rim & (labels == idx[s_])
            if len(who) == 1:
                owner[px_] = who[0]
            else:
                best = np.argmin(np.stack([dist[k] for k in who]), axis=0)
                owner[px_] = np.array(who, np.int8)[best][px_]
        ys0, xs0 = np.nonzero(m)
        cx0, cy0 = xs0.mean(), ys0.mean()
        for k, cn in enumerate(names):
            ink = COAST_INK[k % len(COAST_INK)]
            band = owner == k
            if not band.any():
                continue
            ys, xs_ = np.nonzero(cv2.dilate(band.astype(np.uint8), np.ones((4, 4), np.uint8)))
            for x, y in zip(xs_, ys):
                d.point((int(x), int(y)), fill=ink)
            ys, xs_ = np.nonzero(band)
            j = int(np.argmin((xs_ - xs_.mean()) ** 2 + (ys - ys.mean()) ** 2))  # middle of this stretch of shore
            bx, by = float(xs_[j]), float(ys[j])
            dx, dy = bx - cx0, by - cy0
            n = max(1.0, float(np.hypot(dx, dy)))
            nx, ny = COAST_TAG_NUDGE.get(f"{c}/{cn}", (0, 0))
            d.text((bx + dx / n * 16 + nx, by + dy / n * 16 + ny), cn, fill=ink, font=font(13, bold=True), anchor="mm",
                   stroke_width=3, stroke_fill="#f4efe3")


def draw_start(art: Image.Image, labels, idx, geometry, sc) -> Image.Image:
    """The art plus the scenario's opening: provinces owned at the start tinted in their power's color, every supply
    center (fill = owner at the start, white with a dot = neutral; when build sites differ from the starting centers,
    one ring per power that may build there, in that power's color), the starting armies (circles) and fleets (squares), and a legend.
    A preview for players; the upload uses the plain art, since the site draws units and centers itself."""
    img = art.convert("RGB")
    arr = np.array(img).astype(np.float32)
    for p in sc["powers"]:
        m = np.isin(labels, [idx[h] for h in p["homes"]])
        arr[m] = arr[m] * 0.55 + np.array(hexrgb(p["color"])) * 0.45
    img = Image.fromarray(arr.astype(np.uint8))
    d = ImageDraw.Draw(img)
    k = geometry["scale"]
    provs = geometry["provinces"]
    owner = {h: p for p in sc["powers"] for h in p["homes"]}
    builders = {}  # center -> powers that build there, owner first
    for p in sc["powers"]:
        for h in p.get("builds", p["homes"]):
            builders.setdefault(h, []).append(p)
    for h, bs in builders.items():
        bs.sort(key=lambda p: owner.get(h) is not p)
    rings = any(set(p.get("builds", p["homes"])) != set(p["homes"]) for p in sc["powers"])
    if not rings:  # homes are the starting centers: the fill says it all
        builders = {}

    def ink(col):  # readable letter color on a power's fill
        r, g, b = hexrgb(col)
        return "#111111" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#ffffff"

    def center(x, y, r, fill, rings, dot):
        """A center marker: dark-edged rings (innermost first) around a filled disc."""
        for i in reversed(range(len(rings))):
            ro = r + 3 + 5 * (i + 1)
            d.ellipse([x - ro - 1, y - ro - 1, x + ro + 1, y + ro + 1], fill="#2b241a")
            d.ellipse([x - ro, y - ro, x + ro, y + ro], fill=rings[i])
        d.ellipse([x - r - 3, y - r - 3, x + r + 3, y + r + 3], fill="#2b241a")
        d.ellipse([x - r, y - r, x + r, y + r], fill=fill, outline="#f4efe3", width=2)
        if dot:
            d.ellipse([x - r / 3, y - r / 3, x + r / 3, y + r / 3], fill="#2b241a")

    for c in sorted(set(owner) | set(sc["neutrals"])):
        g = provs[c]
        x, y = g.get("scpos", g["unit"])
        center(x, y, 8 * k + 2, owner[c]["color"] if c in owner else "#ffffff",
               [b["color"] for b in builders.get(c, [])], c not in owner)
    for p in sc["powers"]:
        for u in p["units"]:
            kind, loc = u.split()
            x, y = geometry["coasts"][loc]["unit"] if loc in geometry.get("coasts", {}) else provs[loc.split("/")[0]]["unit"]
            r = 14 * k + 2
            box = [x - r, y - r, x + r, y + r]
            if kind == "A":
                d.ellipse([b + o for b, o in zip(box, (-2, -2, 2, 2))], fill="#2b241a")
                d.ellipse(box, fill=p["color"], outline="#f4efe3", width=2)
            else:
                d.rounded_rectangle([b + o for b, o in zip(box, (-2, -2, 2, 2))], radius=5, fill="#2b241a")
                d.rounded_rectangle(box, radius=4, fill=p["color"], outline="#f4efe3", width=2)
            d.text((x, y + 1), kind, fill=ink(p["color"]), font=font(int(r * 1.15), bold=True), anchor="mm")

    # legend, bottom left: narrow enough to stay in the Sunset Sea, clear of the Arbor and the Shield Islands
    n_sc = len(set(owner) | set(sc["neutrals"]))
    lh, w, x0 = 24, 236, 14
    hgt = (len(sc["powers"]) + (6 if rings else 4)) * lh + 28
    y0 = H - 50 - hgt
    fs = font(13)
    d.rounded_rectangle([x0, y0, x0 + w, y0 + hgt], radius=8, fill="#f4efe3", outline="#3e3528", width=2)
    d.text((x0 + 12, y0 + 8), "Opening position", fill="#2b241a", font=font(16, bold=True))
    cols = (x0 + 154, x0 + w - 12)
    for cx_, t, an in zip(cols, ("homes", "units"), ("mt", "rt")):
        d.text((cx_, y0 + 8 + lh), t, fill="#4a3f30", font=fs, anchor=an)
    for i, p in enumerate(sc["powers"]):
        yy = y0 + 12 + (i + 2) * lh
        na = sum(u[0] == "A" for u in p["units"])
        d.rounded_rectangle([x0 + 12, yy, x0 + 30, yy + 16], radius=3, fill=p["color"], outline="#3e3528")
        d.text((x0 + 38, yy + 8), p["adjective"], fill="#2b241a", font=font(13, bold=True), anchor="lm")
        d.text((cols[0], yy + 8), str(len(p.get("builds", p["homes"]))), fill="#2b241a", font=fs, anchor="mm")
        d.text((cols[1], yy + 8), f"{na}A {len(p['units']) - na}F", fill="#2b241a", font=fs, anchor="rm")
    yy = y0 + 12 + (len(sc["powers"]) + 2) * lh + 10
    cx = x0 + 23
    grey = "#8a7a60"
    if rings:
        center(cx, yy, 6, grey, [grey], False)
        d.text((x0 + 42, yy), "ring: a home (build site)", fill="#2b241a", font=fs, anchor="lm")
        yy += lh + 4
        center(cx, yy, 6, grey, [], False)
        d.text((x0 + 42, yy), "fill: owner at the start", fill="#2b241a", font=fs, anchor="lm")
        yy += lh + 4
    center(cx, yy, 6, "#ffffff", [], True)
    d.text((x0 + 42, yy), f"{len(sc['neutrals'])} neutral centers", fill="#2b241a", font=fs, anchor="lm")
    d.text((x0 + 42, yy + lh), f"{n_sc} centers, {n_sc // 2 + 1} to win", fill="#2b241a", font=fs, anchor="lm")
    return img


ADJ_INK = {"army": "#c0392b", "fleet": "#1f6fd1", "both": "#16a34a"}


def draw_adjacency(art: Image.Image, geometry, adjacency, sc) -> Image.Image:
    """The art, faded, with every engine link drawn between unit spots: red army only, blue fleet only, green both.
    Fleet links to a split-coast province end at that coast's own spot (tagged NC, SC, ...); army links end at the
    province's spot. A dotted grey line ties each coast spot to its province."""
    img = Image.blend(art.convert("RGB"), Image.new("RGB", art.size, "white"), 0.35)
    d = ImageDraw.Draw(img)
    provs, coasts = geometry["provinces"], geometry.get("coasts", {})

    def pos(loc):
        return coasts[loc]["unit"] if loc in coasts else provs[loc.split("/")[0]]["unit"]

    order = {"fleet": 0, "army": 1, "both": 2}
    edges = sorted(adjacency, key=lambda e: order[e["type"]])
    for loc, cg in coasts.items():  # coast spot -> province spot
        (x1, y1), (x2, y2) = cg["unit"], provs[loc.split("/")[0]]["unit"]
        n = max(2, int(np.hypot(x2 - x1, y2 - y1) // 5))
        for i in range(0, n, 2):
            t0, t1 = i / n, (i + 1) / n
            d.line([x1 + (x2 - x1) * t0, y1 + (y2 - y1) * t0, x1 + (x2 - x1) * t1, y1 + (y2 - y1) * t1],
                   fill="#555555", width=2)
    for width, ink in ((6, lambda t: "#1b1b1b"), (3, ADJ_INK.get)):
        for e in edges:
            d.line([*pos(e["a"]), *pos(e["b"])], fill=ink(e["type"]), width=width)
    used = {x for e in edges for x in (e["a"], e["b"])}
    for c, p in provs.items():
        if c in used or any(u.startswith(c + "/") for u in used):
            x, y = p["unit"]
            d.ellipse([x - 5, y - 5, x + 5, y + 5], fill="#f4efe3", outline="#1b1b1b", width=2)
    split = {c: list(cs) for c, cs in (sc or {}).get("coasts", {}).items()}
    for loc, cg in coasts.items():
        c, cn = loc.split("/")
        ink = COAST_INK[split.get(c, [cn]).index(cn) % len(COAST_INK)] if cn in split.get(c, []) else COAST_INK[0]
        x, y = cg["unit"]
        d.rounded_rectangle([x - 13, y - 9, x + 13, y + 9], radius=4, fill="#f4efe3", outline=ink, width=2)
        d.text((x, y), cn, fill=ink, font=font(11, bold=True), anchor="mm")
    cnt = {t: sum(e["type"] == t for e in edges) for t in ADJ_INK}
    x0, y0, w, lh = 14, 14, 270, 26
    rows = [("army", "army only"), ("fleet", "fleet only"), ("both", "army and fleet")]
    hgt = 40 + (len(rows) + (1 if coasts else 0)) * lh
    d.rounded_rectangle([x0, y0, x0 + w, y0 + hgt], radius=8, fill="#f4efe3", outline="#3e3528", width=2)
    d.text((x0 + 12, y0 + 8), "Adjacency", fill="#2b241a", font=font(17, bold=True))
    for i, (t, lab) in enumerate(rows):
        yy = y0 + 46 + i * lh
        d.line([x0 + 12, yy, x0 + 50, yy], fill="#1b1b1b", width=6)
        d.line([x0 + 12, yy, x0 + 50, yy], fill=ADJ_INK[t], width=3)
        d.text((x0 + 60, yy), f"{lab} ({cnt[t]})", fill="#2b241a", font=font(14), anchor="lm")
    if coasts:
        yy = y0 + 46 + len(rows) * lh
        d.rounded_rectangle([x0 + 18, yy - 9, x0 + 44, yy + 9], radius=4, fill="#f4efe3", outline=COAST_INK[0], width=2)
        d.text((x0 + 31, yy), "NC", fill=COAST_INK[0], font=font(11, bold=True), anchor="mm")
        d.text((x0 + 60, yy), "split coast (fleets only)", fill="#2b241a", font=font(14), anchor="lm")
    return img


# ------------------------------------------------------------------ cache + main
def geom_key() -> str:
    import hashlib
    tables = repr((GEOM_VERSION, LAND, ISLANDS, sorted(IMPASSABLE_ISLANDS), BEYOND, FIXED_NAMES, sorted(IMPASSABLE_FIXED),
                   MOUNTAIN_SEAMS, PASSES, SEAS, LON0, LON1, LAT0, LAT1, SC))
    ref = os.path.join(os.path.dirname(__file__), "westeros_data", "westeros_ref.json")
    return hashlib.sha1((tables + str(os.path.getsize(ref))).encode()).hexdigest()[:12]


def geometry():
    """Province labels + mask, cached on disk by a hash of the geometry tables."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, f"geom-{geom_key()}.npz")
    if os.path.exists(path):
        z = np.load(path, allow_pickle=False)
        codes = [str(c) for c in z["codes"]]
        roc = json.loads(str(z["region_of_code"]))
        labels, land = z["labels"], z["land"]
    else:
        labels, codes, _, land, roc = build_labels()
        np.savez_compressed(path, labels=labels, land=land, codes=np.array(codes), region_of_code=json.dumps(roc))
    idx = {c: i + 1 for i, c in enumerate(codes)}
    colors = mask_colors(codes)
    mask = np.zeros((H, W, 3), np.uint8)
    for c in codes:
        mask[labels == idx[c]] = hexrgb(colors[c])
    buf = io.BytesIO()
    Image.fromarray(mask).save(buf, "PNG")
    return {"labels": labels, "codes": codes, "idx": idx, "land": land, "region_of_code": roc,
            "colors": colors, "mask": mask, "mask_png": buf.getvalue()}


def scenario(key: str, data=None) -> dict:
    sc = dict((data or SCENARIOS)[key])
    sc["key"] = key
    return sc


def base_graph(g=None) -> dict:
    """Adjacency of the bare geometry (no overrides), cached as JSON: {"adjacency": [...], "types": {...}}."""
    path = os.path.join(CACHE_DIR, f"graph-{geom_key()}.json")
    if os.path.exists(path):
        return json.load(open(path))
    g = g or geometry()
    sc = scenario("298-7p")
    sc["adj_add"], sc["adj_remove"] = [], []
    res = mapbuild.build(make_spec(g["codes"], g["colors"], sc), g["mask_png"], has_display=True)
    if not res.ok:
        raise SystemExit(f"base geometry doesn't build: {res.errors}")
    types = {}
    for line in res.map_text.splitlines():
        parts = line.split()
        if len(parts) > 2 and parts[1].upper() in g["idx"] and parts[2] == "ABUTS":
            types[parts[1].upper()] = parts[0]
    out = {"adjacency": res.adjacency, "types": types, "units": {k: v["unit"] for k, v in res.geometry["provinces"].items()}}
    with open(path, "w") as f:
        json.dump(out, f)
    return out


def build_scenario(key: str, maps_dir: str, src_dir: str, art: bool = True, g=None) -> mapbuild.Result:
    """Sources (spec.yaml, mask.png, previews) go to src_dir/westeros-<key>/; the data the site reads
    (variant.json, geometry.json, engine.map, map.png) to maps_dir/westeros-<key>/ via export_map."""
    from export_map import export

    g = g or geometry()
    sc = scenario(key)
    slug = f"westeros-{key}"
    out, src = os.path.join(maps_dir, slug), os.path.join(src_dir, slug)
    spec = make_spec(g["codes"], g["colors"], sc)
    res = mapbuild.build(spec, g["mask_png"], has_display=True)
    debug = os.environ.get("WESTEROS_DEBUG")
    if res.errors:
        # don't overwrite the committed files with a map that doesn't build
        print(f"[{key}] errors: {res.errors}")
        raise SystemExit(f"[{key}] the map doesn't build; {out} and {src} left unchanged")
    os.makedirs(out, exist_ok=True)
    os.makedirs(src, exist_ok=True)
    Image.fromarray(g["mask"]).save(os.path.join(src, "mask.png"))
    if art and res.geometry:
        img = draw_art(g["labels"], g["codes"], g["idx"], g["land"], g["region_of_code"], res.geometry, sc)
        img.save(os.path.join(out, "map.png"))
        draw_start(img, g["labels"], g["idx"], res.geometry, sc).save(os.path.join(src, "start.png"))
        draw_adjacency(img, res.geometry, res.adjacency, sc).save(os.path.join(src, "adjacency.png"))
    if debug:
        with open(os.path.join(src, "_report.json"), "w") as f:
            json.dump(res.report(), f, indent=1)
    header = (f"# Westeros, {sc['subtitle']}: a {len(sc['powers'])}-player Entente variant. "
              f"Generated by scripts/make_westeros_map.py --scenario {key}.\n"
              f"# Source for app/maps/{slug}/ (variant.json, geometry.json, engine.map); the site never reads this.\n"
              "# Geography derived from the GOT-Inspired-Map data (cadaei, theMountainGoat, Tear), CC BY-NC-SA 3.0.\n")
    with open(os.path.join(src, "spec.yaml"), "w") as f:
        f.write(header + yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=120))
    lic = os.path.join(os.path.dirname(__file__), "westeros_data", "LICENSE.md")
    for d in (out, src):
        shutil.copyfile(lic, os.path.join(d, "LICENSE.md"))
    export(spec, g["mask_png"], Path(out))
    print(f"[{key}] stats: {res.stats}")
    return res


def main(argv) -> None:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--scenario", "-s", action="append", help=f"one of {list(SCENARIOS)} (repeatable)")
    ap.add_argument("--all", action="store_true", help="build every scenario")
    ap.add_argument("--no-art", action="store_true", help="skip map.png (fast check)")
    ap.add_argument("maps_dir", nargs="?", default=MAPS_DIR, help="site data: <maps_dir>/westeros-<key>/")
    ap.add_argument("--sources", default=SOURCES_DIR, help="spec.yaml, mask.png, previews: <sources>/westeros-<key>/")
    a = ap.parse_args(argv)
    keys = list(SCENARIOS) if a.all else (a.scenario or ["298-7p"])
    g = geometry()
    base_graph(g)
    for k in keys:
        build_scenario(k, a.maps_dir, a.sources, art=not a.no_art, g=g)


if __name__ == "__main__":
    main(sys.argv[1:])
