"""Run the whole pipeline: download, extract, measure, calibrate, classify, validate, map.

    python -m scripts.run_all            # reuse anything already in data/raw and data/interim
    python -m scripts.run_all --fresh    # rebuild the per-cell measures (downloads are still reused)

Each step caches its result in data/interim, so a re-run after changing a
threshold in settlement/config.py takes about a minute.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from settlement import calibrate, classify, config as C, features, figure, grid, osm, overture, publish, sensitivity, sources, validate, webmap  # noqa: E402
from settlement.access import access_km  # noqa: E402


def step(name: str):
    print(f"\n== {name}", flush=True)
    return time.time()


def download_all() -> None:
    for level in ("ADM0", "ADM1"):
        dest = C.RAW / f"geoBoundaries-KEN-{level}.geojson"
        if not dest.exists():
            meta = sources.fetch_json(C.GEOBOUNDARIES_API.format(level=level))
            sources.download(meta["gjDownloadURL"], dest)
    if not list(C.RAW.glob("ken_pop_*.tif")) and not list(C.RAW.glob("ken_ppp_*.tif")):
        for url in C.WORLDPOP_URLS:
            try:
                sources.download(url)
                break
            except Exception as e:  # noqa: BLE001
                print(f"  WorldPop not at {url}: {e}")
    if not list(C.RAW.glob("GHS_SMOD_*.zip")):
        sources.download(C.GHSL_SMOD_URL)
    sources.download(C.OSM_PBF_URL)
    sources.download(C.HEALTH_FACILITIES_URL)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true", help="rebuild the per-cell measures")
    a = ap.parse_args()
    f = a.fresh

    t = step("download")
    download_all()
    t = step("Overture extracts (buildings, places)")
    overture.extract_buildings()
    overture.extract_places()
    t = step("OpenStreetMap services and place names")
    osm.extract()
    osm.extract_place_names()
    t = step("H3 grid")
    g = grid.build(force=f)
    t = step("per-cell measures")
    b = features.buildings(force=f)
    p = features.population(force=f)
    s = features.services(force=f)
    gh = features.ghsl(g, force=f)
    df = g.merge(b, on="h3", how="left").merge(p, on="h3", how="left").merge(s, on="h3", how="left").merge(gh, on="h3", how="left")
    num = [c for c in df.columns if c.startswith(("bldg_", "svc_", "pts_")) or c == "pop"]
    df[num] = df[num].fillna(0)
    df = access_km(df, features.SERVICE_CATEGORIES)
    t = step("calibrate")
    cal = calibrate.calibrate(df)
    calibrate.write(cal)
    print(f"  dense: {calibrate.describe(cal['dense'])}; moderate: {calibrate.describe(cal['moderate'])}; "
          f"urban centre >= {cal['urban_centre_min_buildings']:,} buildings, town >= {cal['town_min_buildings']:,}")
    t = step("classify")
    cls = classify.classify(df, cal)
    pub = publish.write(cls)
    t = step("validate")
    validate.run(cls)
    t = step("sensitivity")
    sensitivity.run(df, cal)
    t = step("map")
    webmap.write(pub)
    figure.write(pub)
    print("\ndone.")


if __name__ == "__main__":
    main()
