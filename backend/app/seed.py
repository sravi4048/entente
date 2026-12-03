"""Maps that ship with the code (app/examples/westeros/<scenario>/) become uploaded variants automatically.

Each folder is built exactly like an upload (spec.yaml + map.png + mask.png) and stored under the spec's
slug, owned by the admin and approved. Runs at startup and when the first account is created (a variant
needs an owner). A variant is rebuilt only when its files in the repo changed; an admin's unpublish sticks.
Running games are unaffected either way: they snapshot the map when they start.
"""
import json
import logging
from pathlib import Path
from typing import List, Optional

import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import User, Variant
from .users import is_admin

log = logging.getLogger("entente")
SEED_DIRS = sorted((Path(__file__).resolve().parent / "examples" / "westeros").glob("*/spec.yaml"))


def _owner(db: Session) -> Optional[User]:
    users = db.execute(select(User).order_by(User.id)).scalars().all()
    return next((u for u in users if is_admin(db, u)), users[0] if users else None)


def seed_variants(db: Session) -> List[str]:
    """Create or refresh the shipped variants; returns the slugs written."""
    from .variants_api import build_from_upload  # late import: variants_api imports a lot

    if not SEED_DIRS:
        return []
    owner = _owner(db)
    if owner is None:
        log.info("seed: no accounts yet; shipped maps are added when the first one signs up")
        return []
    written = []
    for spec_path in SEED_DIRS:
        d = spec_path.parent
        spec = yaml.safe_load(spec_path.read_text())
        slug = spec.get("slug")
        if not slug:
            log.warning("seed: %s has no slug; skipped", d)
            continue
        image, mask = (d / "map.png").read_bytes(), (d / "mask.png").read_bytes()
        v = db.execute(select(Variant).where(Variant.slug == slug)).scalar_one_or_none()
        if v and v.mask_png == mask and v.image == image and json.loads(v.spec_json) == spec:
            continue
        built = build_from_upload(spec, image, mask)
        if not built["ok"]:
            log.error("seed: %s doesn't build: %s", slug, built["report"]["errors"])
            continue
        if v is None:
            v = Variant(slug=slug, author_id=owner.id, status="approved")
            db.add(v)
        else:
            v.version = (v.version or 1) + 1
        v.name = (built["spec"].get("name") or slug)[:60]
        v.description = built["spec"].get("description", "")
        v.source_format = built["source"]
        v.spec_json = json.dumps(built["spec"])
        v.map_text = built["map_text"]
        v.geometry_json = json.dumps(built["geometry"])
        v.report_json = json.dumps(built["report"])
        v.mask_png = built["mask"]
        v.image = built["image"]
        v.image_type = built["image_type"]
        v.ai_json = None
        db.commit()
        written.append(slug)
        log.info("seed: %s %s", "updated" if v.version > 1 else "added", slug)
    return written


def seed_on_startup(session_factory) -> None:
    db = session_factory()
    try:
        seed_variants(db)
    except Exception:  # a bad shipped map must never keep the site from starting
        log.exception("seed: failed")
        db.rollback()
    finally:
        db.close()


def first_user_created(db: Session) -> bool:
    return db.execute(select(func.count(User.id))).scalar() == 1
