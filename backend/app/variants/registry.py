"""One place to look up a variant by slug, whether built-in or uploaded."""
from __future__ import annotations

import hashlib
import json
import logging
import threading
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import BASE_DIR, MAPS_CACHE_DIR
from ..db import Game, Variant

log = logging.getLogger("entente")

# Built-in variants: one folder per variant, named by its slug, all live on the site without review. Two kinds:
#   variant.json + geometry.json      the rules engine ships the .map (classic, ancmed, modern)
#   spec.yaml + mask.png [+ map.png]  built like an upload, once per process (warm() at startup)
# Maps people upload on the site live in the variants table instead and go through review.
MAPS_DIR = Path(__file__).resolve().parent.parent / "maps"
PREBUILT_DIR = BASE_DIR / "prebuilt"  # filled by the Docker build; see _spec_build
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
    map_text: Optional[str] = None  # generated .map (uploads and spec.yaml built-ins); games snapshot it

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


_BUILD_LOCK = threading.Lock()


def _spec_inputs(slug: str):
    """(spec, mask bytes, (art path, media type) or None, cache file name), or None (logged) if unusable.
    The cache name hashes the folder's files and the map builder's code, so any change rebuilds."""
    from .. import mapbuild

    d = MAPS_DIR / slug
    spec = yaml.safe_load((d / "spec.yaml").read_text()) or {}
    if spec.setdefault("slug", slug) != slug:  # mapbuild checks the slug's format
        log.error("maps/%s: spec.yaml says slug %r; it must match the folder name", slug, spec["slug"])
        return None
    if not (d / "mask.png").exists():
        log.error("maps/%s: mask.png is missing", slug)
        return None
    art = next(((d / n, t) for n, t in _ART.items() if (d / n).exists()), None)
    mask = (d / "mask.png").read_bytes()
    h = hashlib.sha1()
    for part in (json.dumps(spec, sort_keys=True).encode(), mask, art[0].read_bytes() if art else b"",
                 Path(mapbuild.__file__).read_bytes()):
        h.update(hashlib.sha1(part).digest())
    return spec, mask, art, f"built-{slug}-{h.hexdigest()[:16]}.json"


def _build_to(slug: str, out_dir: Path) -> Optional[dict]:
    """Build one map folder and write the result to out_dir; None (logged) if it doesn't build."""
    from .. import mapbuild

    inputs = _spec_inputs(slug)
    if inputs is None:
        return None
    spec, mask, art, name = inputs
    with _BUILD_LOCK:  # one big build at a time: a large map peaks around 600 MB
        res = mapbuild.build(spec, mask, has_display=art is not None)
        if res.ok:
            mapbuild.engine_check(ensure_map_file(res.map_text), res)
    if not res.ok:
        log.error("maps/%s doesn't build: %s", slug, res.errors)
        return None
    built = {"map_text": res.map_text, "geometry": res.geometry, "stats": res.stats}
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = (out_dir / name).with_suffix(".tmp")
    tmp.write_text(json.dumps(built))
    tmp.replace(out_dir / name)
    log.info("maps/%s built", slug)
    return built


@lru_cache(maxsize=None)
def _spec_build(slug: str) -> Optional[dict]:
    """app/maps/<slug>/spec.yaml built like an upload; None (logged) if it doesn't build.

    The Docker build prebuilds every folder into PREBUILT_DIR (`python -m app.variants.registry`), because
    building a big map needs more memory than the VM has. Otherwise (local dev, or a folder the image
    missed) it builds here once and caches the result under DATA_DIR."""
    inputs = _spec_inputs(slug)
    if inputs is None:
        return None
    spec, _mask, art, name = inputs
    out = {"spec": spec, "art": (str(art[0]), art[1]) if art else None}
    for d in (PREBUILT_DIR, MAPS_CACHE_DIR):
        if (d / name).exists():
            try:
                return {**out, **json.loads((d / name).read_text())}
            except ValueError:
                log.warning("maps/%s: unreadable %s; rebuilding", slug, d / name)
    log.warning("maps/%s isn't prebuilt; building it now", slug)
    built = _build_to(slug, MAPS_CACHE_DIR)
    return {**out, **built} if built else None


def prebuild(out_dir: Optional[Path] = None) -> List[str]:
    """Build every spec.yaml folder into out_dir (default PREBUILT_DIR); returns the slugs that failed."""
    out_dir = out_dir or PREBUILT_DIR
    slugs = sorted(p.parent.name for p in MAPS_DIR.glob("*/spec.yaml"))
    return [s for s in slugs if _build_to(s, out_dir) is None]


@lru_cache(maxsize=1)
def _builtin_meta() -> Dict[str, dict]:
    metas = []
    for d in sorted(p for p in MAPS_DIR.iterdir() if p.is_dir()):
        if (d / "variant.json").exists():
            metas.append((d.name, {**json.loads((d / "variant.json").read_text()), "kind": "engine"}))
        elif (d / "spec.yaml").exists():  # listing only reads the spec; building waits until it's needed
            spec = yaml.safe_load((d / "spec.yaml").read_text()) or {}
            metas.append((d.name, {"kind": "spec", "name": spec.get("name") or d.name,
                                   "description": spec.get("description", ""), "order": spec.get("order", 100)}))
    return dict(sorted(metas, key=lambda sm: (sm[1].get("order", 100), sm[0])))


def warm() -> None:
    """Build every map folder now rather than on the first request (main.py runs this in the background)."""
    try:
        for slug in _builtin_meta():
            _builtin(slug)
    except Exception:  # a broken map folder must never take the site down
        log.exception("building app/maps/ failed")


@lru_cache(maxsize=None)
def builtin_geometry(slug: str) -> dict:
    if _builtin_meta()[slug]["kind"] == "spec":
        return _spec_build(slug)["geometry"]
    return json.loads((MAPS_DIR / slug / "geometry.json").read_text())


def builtin_art(slug: str) -> Optional[Tuple[bytes, str]]:
    """(bytes, media type) of a spec.yaml built-in's map image, if it has one."""
    meta = _builtin_meta().get(slug)
    b = _spec_build(slug) if meta and meta["kind"] == "spec" else None
    if not b or not b["art"]:
        return None
    path, media = b["art"]
    return Path(path).read_bytes(), media


@lru_cache(maxsize=16)
def _engine_stats(map_name: str) -> tuple:
    from diplomacy import Game as EngineGame

    g = EngineGame(map_name=map_name)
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
    if meta["kind"] == "spec":
        b = _spec_build(slug)
        if b is None:  # doesn't build (logged): left out of the site
            return None
        return VariantRef(
            slug=slug, name=meta["name"], description=meta["description"], builtin=True, status="builtin",
            engine_map=ensure_map_file(b["map_text"]), powers=b["geometry"]["powers"], victory=int(b["stats"]["victory"]),
            supply_centers=int(b["stats"]["supply_centers"]), rules_text=b["spec"].get("rules", ""),
            map_text=b["map_text"],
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


if __name__ == "__main__":  # Docker build: python -m app.variants.registry
    import sys

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    failed = prebuild()
    if failed:
        sys.exit(f"these maps don't build: {failed}")
