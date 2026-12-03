# Westeros map: license and credits

The geography in this variant (coastline, islands, kingdom borders, the Wall,
mountains, lakes, rivers, roads and castle positions) is derived from the
GOT-Inspired-Map GIS data compiled by **cadaei, theMountainGoat and Tear**,
based on the books by George R. R. Martin:
https://github.com/mapbox/GOT-Inspired-Map

That data is licensed under the Creative Commons Attribution-NonCommercial-ShareAlike
3.0 Unported License (https://creativecommons.org/licenses/by-nc-sa/3.0/).

Changes: cropped to Westeros, simplified, split into Diplomacy provinces and sea
zones, and given powers, supply centers and starting units. The Westeros files in
`backend/app/maps/westeros-*/`, `backend/map_sources/westeros-*/` and
`backend/scripts/westeros_data/` are distributed under the same license.
Non-commercial use only.

Regenerate with `python backend/scripts/make_westeros_map.py`.
