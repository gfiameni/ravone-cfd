"""Alternative OSM source when Overpass is unavailable: clip a Geofabrik PBF extract locally.

Downloads (resumable, to /tmp/ravone_data) https://download.geofabrik.de/europe/italy/nord-est-latest.osm.pbf
(Emilia-Romagna is part of the Geofabrik "Nord-Est" extract), then clips buildings / roads /
landuse ways to BBOX_STUDY and writes Overpass-style JSON ({"elements":[{"type":"way","id",
"tags","geometry":[{"lat","lon"}...]}]}) into data/osm_extract/, which terrain.build() reads
when `osm_dir="osm_extract"` is requested.  Existing data/ files are never touched.

    uv run --with osmium python -m ravone.fetch_osm_extract [path/to/extract.osm.pbf]

(`osmium` is only needed here, so it is added ad hoc with `--with` instead of changing pyproject.)
Data (c) OpenStreetMap contributors, ODbL.
"""
import json
import os
import sys
import time
from pathlib import Path

from .config import BBOX_STUDY, DATA, USER_AGENT

PBF_URL = "https://download.geofabrik.de/europe/italy/nord-est-latest.osm.pbf"
PBF = Path("/tmp/ravone_data/nord-est-latest.osm.pbf")
OUTDIR = DATA / "osm_extract"
PAD = 0.004  # deg padding around BBOX_STUDY so polygons crossing the edge are kept

ROAD_CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary", "residential",
                "unclassified", "service", "living_street", "motorway_link", "trunk_link",
                "primary_link", "secondary_link", "tertiary_link", "pedestrian"}
LANDUSE_NATURAL = {"water", "wood", "grassland", "scrub"}
LEISURE = {"park", "pitch", "garden", "playground", "sports_centre", "golf_course"}


def _write_safe(path, obj, tries=8):
    """JSON write with retries (workspace is in OneDrive: writes can fail transiently)."""
    tmp = path.with_suffix(".tmp")
    for k in range(tries):
        try:
            tmp.write_text(json.dumps(obj))
            os.replace(tmp, path)
            return
        except OSError as ex:
            print("  write retry", k, ex, flush=True)
            time.sleep(2 * (k + 1))
    raise RuntimeError(f"could not write {path}")


def clip(pbf=PBF):
    import osmium
    w, s, e, n = BBOX_STUDY
    w, s, e, n = w - PAD, s - PAD, e + PAD, n + PAD
    out = {"buildings": [], "roads": [], "landuse": []}
    t0 = time.time()
    fp = (osmium.FileProcessor(str(pbf), osmium.osm.NODE | osmium.osm.WAY)
          .with_locations()
          .with_filter(osmium.filter.KeyFilter("building", "highway", "landuse", "natural", "leisure")))
    nways = 0
    for o in fp:
        if not o.is_way():
            continue
        nways += 1
        if nways % 200000 == 0:
            print(f"  ... {nways} candidate ways ({time.time() - t0:.0f}s)", flush=True)
        tags = {t.k: t.v for t in o.tags}
        if "building" in tags and tags["building"] != "no":
            kind = "buildings"
        elif tags.get("highway") in ROAD_CLASSES and tags.get("area") != "yes":
            kind = "roads"
        elif (tags.get("landuse") or tags.get("natural") in LANDUSE_NATURAL
              or tags.get("leisure") in LEISURE):
            kind = "landuse"
        else:
            continue
        try:
            pts = [(nd.lon, nd.lat) for nd in o.nodes]
        except osmium.InvalidLocationError:
            continue
        if len(pts) < 2:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if max(xs) < w or min(xs) > e or max(ys) < s or min(ys) > n:
            continue
        keep = {k: v for k, v in tags.items()
                if k in ("building", "building:levels", "height", "highway", "landuse", "natural",
                         "leisure", "name", "tunnel", "bridge", "surface", "width", "lanes")}
        out[kind].append({"type": "way", "id": o.id, "tags": keep,
                          "geometry": [{"lat": y, "lon": x} for x, y in pts]})
    OUTDIR.mkdir(parents=True, exist_ok=True)
    for kind, els in out.items():
        p = OUTDIR / f"{kind}_osm.json"
        _write_safe(p, {"elements": els, "source": "Geofabrik nord-est extract, clipped",
                        "bbox_padded": [w, s, e, n]})
        print(f"saved {p} ({len(els)} ways, {p.stat().st_size / 1e6:.1f} MB)", flush=True)
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    clip(Path(sys.argv[1]) if len(sys.argv) > 1 else PBF)
