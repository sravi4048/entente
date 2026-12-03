"""Docker build step: `python -m app.bake`. Heavy, one-off engine work for the built-in maps happens here,
in the image build, so the live server (512 MB) only reads the results."""
import logging

from . import engine
from .variants import registry

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    names = registry.engine_map_names()
    added = engine.bake_convoy_cache(names)
    logging.info("convoy paths: %d built-in maps loaded, %d added to the engine's cache", len(names), added)
