"""Generate the 'Westeros' variant as an upload-ready set (map.png + mask.png + spec.yaml).

    python scripts/make_westeros_map.py [out_dir]     # default: app/examples/westeros/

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

Powers are the original Seven Kingdoms as they stood in 298 AC; the Riverlands
and the Crownlands start neutral.
"""
from __future__ import annotations

import io
import json
import os
import sys

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import mapbuild  # noqa: E402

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
    "MAI": ("Maidenpool", at("Maidenpool", -0.2, 0.4), 0),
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
    "ASF": ("Ashford", at("Ashford"), 0),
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
    "VAI": ("Vaith", at("Vaith", -0.4, -0.1), 0),
    "GOD": ("Godsgrace", at("Godsgrace", 0.0, 0.5), 0),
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
    "TAR": ("Tarth", ["Tarth"], "storm"),
    "ARB": ("The Arbor", ["The Arbor"], "reach"),
    "SHD": ("Shield Islands", ["Shield Islands"], "reach"),
    "STE": ("The Stepstones", ["Stepstones"], "dorne"),
}
IMPASSABLE_ISLANDS = {"SKA"}
# Only part of a source island group belongs to the province: name -> test on the island's centre (lon, lat).
ISLAND_FILTER = {"Stepstones": lambda lon, lat: lat < -5.5}  # the southern Stepstones, nearest Sunspear
# Hand-placed names where the automatic spot collides with markers: code -> (lon, lat, font size).
LABEL_AT = {
    "FAI": (5.55, 7.0, 12),    # in open water west of the island
    "ROC": (4.65, 5.68, 12),   # just offshore of the headland, which the markers fill
    "GOL": (12.02, 6.3, 11),   # south-east of the unit, clear of the center marker
    "WAY": (13.08, 7.15, 10),  # below the unit in the narrow border province (two lines)
}
LABEL_LINES = {"WAY": ["Wayfarer's", "Rest"]}
BEYOND = ("BEY", "Beyond the Wall")
FIXED_NAMES = {"MOO": "Mountains of the Moon", "BLG": "The Bloody Gate", "RMO": "Red Mountains",
               "PRI": "Prince's Pass", "BON": "The Boneway"}
FIXED_REGION = {"MOO": "vale", "BLG": "vale", "RMO": "dorne", "PRI": "dorne", "BON": "dorne"}
IMPASSABLE_FIXED = {"MOO", "RMO"}
# Pairs of provinces whose shared border becomes part of the Mountains of the Moon.
MOUNTAIN_SEAMS = [("MAI", "HRN")]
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
    "GSO": ("Golden Sound", [(5.0, 7.5, 0)]),
    "SSS": ("South Sunset Sea", [(1.5, 3.0, 0), (3.0, -3.0, 0), (5.4, 4.6, 0)]),  # includes the waters off Lannisport
    "RED": ("Redwyne Straits", [(6.0, -8.6, 0)]),
    "WSU": ("West Summer Sea", [(9.0, -11.7, 0), (15.0, -11.7, 0)]),
    "ESU": ("East Summer Sea", [(21.0, -11.7, 0), (27.5, -9.5, 0), (27.8, -6.6, 0)]),
    "SOD": ("Sea of Dorne", [(20.5, -6.0, 10), (23.5, -6.0, 0)]),
    "SHB": ("Shipbreaker Bay", [(24.5, -1.0, 0), (27.8, -2.5, 0)]),
    "STT": ("Straits of Tarth", [(26.0, 2.6, 0)]),
    "GLT": ("The Gullet", [(25.2, 6.6, 0)]),
    "BLA": ("Blackwater Bay", [(22.0, 5.2, 10)]),
    "BOC": ("Bay of Crabs", [(22.5, 9.9, 10)]),
    "NAR": ("Narrow Sea", [(27.8, 9.5, 0), (27.8, 14.5, 0)]),
    "BTE": ("The Bite", [(19.0, 18.5, 0), (22.5, 18.8, 0)]),
    "SHI": ("Shivering Sea", [(27.5, 24.0, 0), (27.5, 29.0, 0)]),
    "BOS": ("Bay of Seals", [(23.5, 34.0, 0)]),
}

POWERS = [  # name, adjective, color, homes, units
    ("STARK", "Stark", "#7d8a96", ["WIN", "WHI", "DEE"], ["A WIN", "A DEE", "F WHI"]),
    ("GREYJOY", "Greyjoy", "#2b2b2b", ["PYK", "WYK", "HAL"], ["F PYK", "F WYK", "A HAL"]),
    ("LANNISTER", "Lannister", "#b52a2a", ["ROC", "LAN", "GOL", "ASM"], ["A ROC", "A GOL", "F LAN", "A ASM"]),
    ("ARRYN", "Arryn", "#3a7cc4", ["EYR", "RUN", "GTN"], ["A EYR", "F RUN", "F GTN"]),
    ("TYRELL", "Tyrell", "#4a9a3f", ["HIG", "OLD", "BIT", "GOG"], ["A HIG", "A BIT", "F OLD", "A GOG"]),
    ("BARATHEON", "Baratheon", "#e6b830", ["STO", "DRA", "BRO", "CWR"], ["F STO", "F DRA", "A BRO", "A CWR"]),
    ("MARTELL", "Martell", "#e07b39", ["SUN", "YRO", "STA"], ["F SUN", "A YRO", "A STA"]),
]
NEUTRAL_SCS = ["DRE", "ORK", "RIV", "MAI", "ARB", "TAR", "STE",          # one per house, close to home
               "NEC", "SEG", "FAI", "HRN", "KIN", "NIG", "GOD"]          # shared
HOMES = {h: p[0] for p in POWERS for h in p[3]}
ADJ_ADD: list = []
ADJ_REMOVE: list = []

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


WX, WY = warp_grid(7)


def voronoi(region: np.ndarray, seeds, labels: np.ndarray, ids) -> None:
    ys, xs = np.nonzero(region)
    if not len(ys):
        return
    pxs, pys = WX[ys, xs], WY[ys, xs]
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
    moo = mtn & vale & (xx < px(19.45, 0)[0])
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
    # The Mountains of the Moon run down to the Bay of Crabs: no overland route from Maidenpool to Harrenhal.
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


def make_spec(codes, colors):
    scs = set(HOMES) | set(NEUTRAL_SCS)
    provs = []
    for c in codes:
        p = {"code": c, "name": province_name(c), "type": "sea" if c in SEAS else "land", "color": colors[c]}
        if c in scs:
            p["sc"] = True
        if impassable(c):
            p["impassable"] = True
        provs.append(p)
    n_sc = len(scs)
    return {
        "name": "Westeros",
        "description": ("The Seven Kingdoms in 298 AC. Stark, Greyjoy, Lannister, Arryn, Tyrell, Baratheon and Martell "
                        "fight over a neutral Riverlands and Crownlands, with the Iron Throne at King's Landing. "
                        f"7 players, {n_sc} centers, {n_sc // 2 + 1} to win."),
        "start_year": 298,
        "victory": n_sc // 2 + 1,
        "build_anywhere": False,
        "color_tolerance": 8,
        "powers": [{"name": n, "adjective": a, "color": col, "homes": h, "units": u} for n, a, col, h, u in POWERS],
        "provinces": provs,
        "adjacency": {"add": ADJ_ADD, "remove": ADJ_REMOVE},
        "rules": ("Standard Diplomacy rules. Impassable: Beyond the Wall, Skagos, the Mountains of the Moon and the Red "
                  "Mountains. The Vale is entered overland only through the Bloody Gate, the North only through "
                  "Moat Cailin, and Dorne only through the Prince's Pass and the Boneway.\n\n"
                  "Map geography derived from the GOT-Inspired-Map GIS data compiled by cadaei, theMountainGoat and Tear "
                  "(github.com/mapbox/GOT-Inspired-Map), based on the books by George R. R. Martin. Licensed CC BY-NC-SA "
                  "3.0 (creativecommons.org/licenses/by-nc-sa/3.0/); province borders and game data added."),
    }


# ------------------------------------------------------------------ art
def hexrgb(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def font(size, bold=False, italic=False):
    base = "/usr/share/fonts/truetype/dejavu/DejaVuSerif"
    path = base + ("-BoldItalic" if bold and italic else "-Bold" if bold else "-Italic" if italic else "") + ".ttf"
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def region_of(c, region_of_code):
    if c == BEYOND[0]:
        return "beyond"
    if c in LAND:
        return region_of_code[c]
    if c in ISLANDS:
        return ISLANDS[c][2]
    return FIXED_REGION[c]


def draw_art(labels, codes, idx, land, region_of_code, geometry) -> Image.Image:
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
    wl = wall_line()
    d.line(wl, fill="#f8fcff", width=8)
    d.line([(x, y - 4) for x, y in wl], fill="#8ea6b8", width=1)
    d.line([(x, y + 4) for x, y in wl], fill="#62788a", width=1)

    # names: largest free spot inside the province, clear of the unit and center markers
    k = geometry["scale"]
    provs = geometry["provinces"]
    occupied = np.zeros((H, W), np.uint8)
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
    d.text((W - 26, H - 40), "WESTEROS", fill="#3e3528", font=font(34, bold=True), anchor="rb")
    d.text((W - 26, H - 80), "298 AC", fill="#5a4c3a", font=font(16, italic=True), anchor="rb")
    d.text((W - 26, H - 14), "Geography: GOT-Inspired-Map (cadaei, theMountainGoat, Tear), CC BY-NC-SA 3.0",
           fill="#4f6a7a", font=font(10, italic=True), anchor="rb")
    return img


# ------------------------------------------------------------------ main
def main(out_dir: str) -> None:
    labels, codes, idx, land, region_of_code = build_labels()
    colors = mask_colors(codes)
    mask = np.zeros((H, W, 3), np.uint8)
    for c in codes:
        mask[labels == idx[c]] = hexrgb(colors[c])
    buf = io.BytesIO()
    Image.fromarray(mask).save(buf, "PNG")
    spec = make_spec(codes, colors)
    res = mapbuild.build(spec, buf.getvalue(), has_display=True)
    os.makedirs(out_dir, exist_ok=True)
    debug = os.environ.get("WESTEROS_DEBUG")
    if res.ok:
        path = os.path.join(out_dir, "_engine.map")
        with open(path, "w") as f:
            f.write(res.map_text)
        mapbuild.engine_check(path, res)
        if not debug:
            os.remove(path)
    Image.fromarray(mask).save(os.path.join(out_dir, "mask.png"))
    if res.geometry:
        draw_art(labels, codes, idx, land, region_of_code, res.geometry).save(os.path.join(out_dir, "map.png"))
    if debug:
        with open(os.path.join(out_dir, "_report.json"), "w") as f:
            json.dump(res.report(), f, indent=1)
        if res.geometry:
            with open(os.path.join(out_dir, "_geometry.json"), "w") as f:
                json.dump(res.geometry, f)
    header = ("# Westeros, 298 AC: a 7-player Entente variant. Generated by scripts/make_westeros_map.py.\n"
              "# Upload this file with map.png + mask.png.\n"
              "# Geography derived from the GOT-Inspired-Map data (cadaei, theMountainGoat, Tear), CC BY-NC-SA 3.0.\n")
    with open(os.path.join(out_dir, "spec.yaml"), "w") as f:
        f.write(header + yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=120))
    print("errors:", res.errors)
    print("warnings:", res.warnings)
    print("stats:", res.stats)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "app", "examples", "westeros"))
