"""One place to look up a variant by slug, whether built-in or uploaded."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import MAPS_CACHE_DIR
from ..db import Game, Variant

# Built-in variants: one folder per variant, named by its slug, all live on the site without review. Each holds
# finished data, read as is (nothing is built at runtime):
#   variant.json     name, description; either "map" (a map the rules engine ships: classic, ancmed, modern) or
#                    "map_file" (an engine .map in the folder) with victory, supply_centers and optional rules
#   geometry.json    what the browser draws
#   map.png          optional art (geometry "style": "image")
# scripts/export_map.py writes the map_file kind from sources in backend/map_sources/<slug>/.
# Maps people upload on the site live in the variants table instead and go through review.
MAPS_DIR = Path(__file__).resolve().parent.parent / "maps"
DEFAULT_SLUG = "classic"


@dataclass
class VariantRef:
    slug: str
    name: str
    description: str
    builtin: bool
    status: str  # builtin | approved | pending | rejected
    engine_map: str  # engine map name, or path to a generated .map file
    powers: List[dict] = field(default_factory=list)  # [{name, adjective, color}]
    victory: int = 18
    supply_centers: int = 34
    author: Optional[dict] = None
    rules_text: str = ""
    db_id: Optional[int] = None
    map_text: Optional[str] = None  # the .map text, for uploads and map_file built-ins; games snapshot it

    def brief(self) -> dict:
        return {
            "slug": self.slug,
            "name": self.name,
            "description": self.description,
            "builtin": self.builtin,
            "status": self.status,
            "players": len(self.powers),
            "powers": self.powers,
            "victory": self.victory,
            "supply_centers": self.supply_centers,
            "author": self.author,
            "rules_text": self.rules_text,
        }


_ART = {"map.png": "image/png", "map.jpg": "image/jpeg", "map.svg": "image/svg+xml"}


@lru_cache(maxsize=1)
def _builtin_meta() -> Dict[str, dict]:
    metas = [(p.parent.name, json.loads(p.read_text())) for p in MAPS_DIR.glob("*/variant.json")]
    return dict(sorted(metas, key=lambda sm: (sm[1].get("order", 100), sm[0])))


@lru_cache(maxsize=None)
def builtin_geometry(slug: str) -> dict:
    return json.loads((MAPS_DIR / slug / "geometry.json").read_text())


@lru_cache(maxsize=None)
def _builtin_map_text(slug: str) -> str:
    return (MAPS_DIR / slug / _builtin_meta()[slug]["map_file"]).read_text()


@lru_cache(maxsize=None)
def builtin_art(slug: str) -> Optional[Tuple[bytes, str, str]]:
    """(bytes, media type, ETag) of a built-in's map image, if it has one. Read once per process."""
    if slug not in _builtin_meta():
        return None
    for name, media in _ART.items():
        if (MAPS_DIR / slug / name).exists():
            data = (MAPS_DIR / slug / name).read_bytes()
            return data, media, f'"{slug}-{hashlib.sha1(data).hexdigest()[:12]}"'
    return None


# What has to match for a game's saved map to line up with a built-in's current art: the canvas and the outlines.
# Marker spots (units, centers, coasts) don't count: the site draws those itself, so moving one keeps the art.
_LAYOUT_KEYS = ("width", "height", "decor")
MAP_CHANGED_NOTICE = ("This map was updated after the game started. The game keeps the map it started with, drawn "
                      "here without the artwork, which no longer lines up with it.")


def layout_changed(old: dict, new: dict) -> List[str]:
    """The parts of the layout that differ between two geometries (empty when the art still lines up)."""
    def outlines(geo: dict) -> dict:
        return {c: p.get("d") for c, p in (geo.get("provinces") or {}).items()}

    changed = [k for k in _LAYOUT_KEYS if old.get(k) != new.get(k)]
    return changed + (["provinces"] if outlines(old) != outlines(new) else [])


def _art_lines_up(db: Session, geo: dict, slug: str) -> bool:
    """Whether the art served at /variants/<slug>/image still matches a game's saved geometry."""
    meta = _builtin_meta().get(slug)
    if meta is not None:
        return "map_file" not in meta or not layout_changed(geo, builtin_geometry(slug))
    # an upload keeps its own art; a built-in whose folder was removed has none left
    return db.execute(select(Variant.id).where(Variant.slug == slug)).first() is not None


def games_on_changed_maps(db: Session) -> List[Game]:
    """Running games whose built-in map has changed since they started (their art no longer lines up)."""
    out = []
    for g in db.execute(select(Game).where(Game.status == "active", Game.geometry_json.is_not(None))).scalars():
        geo = json.loads(g.geometry_json)
        if geo.get("style") == "image" and not _art_lines_up(db, geo, g.variant or DEFAULT_SLUG):
            out.append(g)
    return out


@lru_cache(maxsize=16)
def _engine_stats(map_name: str) -> tuple:
    from .. import engine

    g = engine.new_game(map_name)
    return int(g.victory[0]), len(g.map.scs), tuple(sorted(g.powers))


def ensure_map_file(map_text: str) -> str:
    """Content-addressed copy of a generated map on disk (the engine loads maps by path)."""
    MAPS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(map_text.encode()).hexdigest()[:16]
    path = MAPS_CACHE_DIR / f"{digest}.map"
    if not path.exists():
        tmp = path.with_suffix(".tmp")
        tmp.write_text(map_text)
        tmp.replace(path)
    return str(path)


def _builtin(slug: str) -> Optional[VariantRef]:
    meta = _builtin_meta().get(slug)
    if not meta:
        return None
    if "map_file" in meta:  # an engine map in the folder; games snapshot it, like uploads
        text = _builtin_map_text(slug)
        return VariantRef(
            slug=slug, name=meta["name"], description=meta["description"], builtin=True, status="builtin",
            engine_map=ensure_map_file(text), powers=builtin_geometry(slug)["powers"], victory=int(meta["victory"]),
            supply_centers=int(meta["supply_centers"]), rules_text=meta.get("rules", ""), map_text=text,
        )
    geo = builtin_geometry(slug)
    victory, scs, _ = _engine_stats(meta["map"])
    return VariantRef(
        slug=slug, name=meta["name"], description=meta["description"], builtin=True, status="builtin",
        engine_map=meta["map"], powers=geo["powers"], victory=victory, supply_centers=scs,
    )


def _custom(v: Variant) -> VariantRef:
    geo = json.loads(v.geometry_json)
    report = json.loads(v.report_json)
    spec = json.loads(v.spec_json)
    return VariantRef(
        slug=v.slug, name=v.name, description=v.description, builtin=False, status=v.status,
        engine_map=ensure_map_file(v.map_text), powers=geo.get("powers", []),
        victory=int(report.get("stats", {}).get("victory") or 0),
        supply_centers=int(report.get("stats", {}).get("supply_centers") or 0),
        author={"id": v.author.id, "username": v.author.username, "display_name": v.author.display_name},
        rules_text=spec.get("rules", ""), db_id=v.id, map_text=v.map_text,
    )


def builtin_slugs() -> List[str]:
    return list(_builtin_meta().keys())


def resolve(db: Session, slug: str) -> Optional[VariantRef]:
    ref = _builtin(slug)
    if ref:
        return ref
    v = db.execute(select(Variant).where(Variant.slug == slug)).scalar_one_or_none()
    return _custom(v) if v else None


def can_play(ref: VariantRef, user_id: int, is_admin: bool) -> bool:
    if ref.builtin or ref.status == "approved":
        return True
    # Authors and admins may playtest a map that's still waiting for review.
    return ref.status == "pending" and (is_admin or (ref.author and ref.author["id"] == user_id))


def geometry_for_game(db: Session, game: Game) -> Optional[dict]:
    if game.geometry_json:
        geo = json.loads(game.geometry_json)
        if geo.get("style") == "image" and not _art_lines_up(db, geo, game.variant or DEFAULT_SLUG):
            geo = {**geo, "style": "flat", "notice": MAP_CHANGED_NOTICE}
        # The token style is only how units are drawn: games that started before a built-in got one pick it up.
        slug = game.variant or DEFAULT_SLUG
        if "tokens" not in geo and slug in _builtin_meta() and builtin_geometry(slug).get("tokens"):
            geo = {**geo, "tokens": builtin_geometry(slug)["tokens"]}
    else:
        ref = resolve(db, game.variant or DEFAULT_SLUG)
        if not ref:
            return None
        geo = builtin_geometry(ref.slug) if ref.builtin else json.loads(
            db.execute(select(Variant.geometry_json).where(Variant.slug == ref.slug)).scalar_one()
        )
    return with_image_url(geo, game.variant or DEFAULT_SLUG)


def with_image_url(geo: dict, slug: str) -> dict:
    if geo.get("style") == "image":
        geo = {**geo, "image": f"/api/variants/{slug}/image"}
    return geo


def engine_map_for_game(db: Session, game: Game) -> str:
    if game.map_text:
        return ensure_map_file(game.map_text)
    ref = resolve(db, game.variant or DEFAULT_SLUG)
    if not ref:
        raise LookupError(f"Unknown variant {game.variant}")
    return ref.engine_map


def list_all(db: Session, user_id: int, is_admin: bool) -> Dict[str, list]:
    builtin = [r.brief() for r in (_builtin(s) for s in builtin_slugs()) if r]
    rows = list(db.execute(select(Variant).order_by(Variant.created_at.desc())).scalars())
    approved, mine, queue = [], [], []
    for v in rows:
        ref = _custom(v)
        b = {**ref.brief(), "updated_at": v.updated_at, "review_note": v.review_note}
        if v.status == "approved":
            approved.append(b)
        if v.author_id == user_id and v.status != "approved":
            mine.append(b)
        if is_admin and v.status == "pending":
            queue.append(b)
    return {"builtin": builtin, "approved": approved, "mine": mine, "queue": queue}

