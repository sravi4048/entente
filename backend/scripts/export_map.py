"""Turn a map's sources into the data files the site reads. Run by hand after editing a map; the site never builds.

    python scripts/export_map.py map_sources/<slug> [more source dirs...]

A source dir holds spec.yaml + mask.png (and optionally map.png/map.jpg/map.svg; otherwise the art already in
app/maps/<slug>/ is kept). Output, in app/maps/<slug>/ (slug = the source dir's name):

    variant.json    name, description, rules, engine map file, victory, supply_centers, and a fingerprint
                    of the sources (tests/test_variants.py checks it, so a forgotten export fails CI)
    geometry.json   what the browser draws (province outlines, unit spots, labels, colors)
    engine.map      the rules engine's map (provinces, adjacencies, powers, starting units)

The build is the same one uploads go through (app/mapbuild.py). It refuses to write anything if the map has errors,
and warns when the province shapes change: games already running on the map keep their own copy, and after the
deploy they're drawn without the artwork, which no longer lines up with it.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import mapbuild  # noqa: E402

MAPS_DIR = ROOT / "app" / "maps"
ART = ("map.png", "map.jpg", "map.svg")
LAYOUT_KEYS = ("width", "height", "provinces", "coasts", "decor")  # = registry._LAYOUT_KEYS


def source_hash(spec: dict, mask_png: bytes) -> str:
    """Fingerprint of a map's sources: the parsed spec and the mask's pixels (not its PNG encoding)."""
    from PIL import Image

    im = Image.open(io.BytesIO(mask_png)).convert("RGB")
    h = hashlib.sha1(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode())
    h.update(repr(im.size).encode())
    h.update(im.tobytes())
    return h.hexdigest()[:16]


def export(spec: dict, mask_png: bytes, out_dir: Path, art: Path | None = None) -> mapbuild.Result:
    """Build spec + mask and write variant.json, geometry.json and engine.map (and copy art) into out_dir."""
    slug = out_dir.name
    fingerprint = source_hash(spec, mask_png)
    if spec.setdefault("slug", slug) != slug:
        raise SystemExit(f"{slug}: spec.yaml says slug {spec['slug']!r}; it must match the folder name")
    has_art = art is not None or any((out_dir / n).exists() for n in ART)
    res = mapbuild.build(spec, mask_png, has_display=has_art)
    if res.ok:
        with tempfile.NamedTemporaryFile("w", suffix=".map") as f:
            f.write(res.map_text)
            f.flush()
            mapbuild.engine_check(f.name, res)
    if not res.ok:
        raise SystemExit(f"{slug}: the map doesn't build; nothing written. Errors: {res.errors}")
    old_geo = out_dir / "geometry.json"
    if old_geo.exists():
        before = json.loads(old_geo.read_text())
        changed = [k for k in LAYOUT_KEYS if before.get(k) != res.geometry.get(k)]
        if changed:
            print(f"{slug}: WARNING: the province shapes changed ({', '.join(changed)}). Games already running on "
                  f"this map keep the map they started with; after this deploys they're drawn without the artwork, "
                  f"which no longer lines up. Check for running games on {slug} before deploying.")
    out_dir.mkdir(parents=True, exist_ok=True)
    if art is not None and art.resolve() != (out_dir / art.name).resolve():
        for n in ART:  # one piece of art per map
            (out_dir / n).unlink(missing_ok=True)
        shutil.copyfile(art, out_dir / art.name)
    meta = {
        "name": (spec.get("name") or slug)[:60],
        "description": spec.get("description", ""),
        "map_file": "engine.map",
        "victory": res.stats["victory"],
        "supply_centers": res.stats["supply_centers"],
    }
    if (spec.get("rules") or "").strip():
        meta["rules"] = spec["rules"].strip()
    if "order" in spec:
        meta["order"] = spec["order"]
    meta["source_sha1"] = fingerprint
    (out_dir / "variant.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n")
    (out_dir / "geometry.json").write_text(json.dumps(res.geometry, separators=(",", ":")))
    (out_dir / "engine.map").write_text(res.map_text)
    for w in res.warnings:
        print(f"{slug}: warning: {w}")
    print(f"{slug}: wrote {out_dir} ({res.stats['provinces']} provinces, {res.stats['supply_centers']} centers)")
    return res


def export_dir(src: Path) -> mapbuild.Result:
    spec = yaml.safe_load((src / "spec.yaml").read_text()) or {}
    art = next((src / n for n in ART if (src / n).exists()), None)
    return export(spec, (src / "mask.png").read_bytes(), MAPS_DIR / src.name, art)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    for d in sys.argv[1:]:
        export_dir(Path(d).resolve())
