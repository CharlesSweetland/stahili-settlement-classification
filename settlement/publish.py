"""Write the published outputs to data/output.

  kenya_h3r7_settlement.parquet / .csv.gz   one row per H3 resolution-7 cell (the main product)
  kenya_h3r7_settlement_lookup.csv.gz       just h3, settlement, settlement_detail, urbanity_score
  urban_areas.csv                           each urban centre and town, named, with its size
  county_summary.csv                        people and cells by class, per county
  kenya_h3r7_nonrural.json                  the urban and peri-urban cells only, for apps (any other Kenyan cell is rural)
"""
from __future__ import annotations

import json

import h3
import numpy as np
import pandas as pd

from . import config as C
from .osm import extract_place_names

COLUMNS = [
    "h3", "county", "lat", "lon", "area_km2", "kenya_share",
    "settlement", "settlement_detail", "urbanity_score", "density_class",
    "urban_area", "urban_cluster_id",
    "bldg_n", "bldg_per_km2", "footprint_share", "bldg_mean_m2", "bldg_n_ge_100", "bldg_n_ge_300",
    "pop", "pop_per_km2",
    "svc_health", "svc_education", "svc_finance", "svc_retail", "svc_transport_fuel", "svc_civic", "svc_any_poi",
    "acc_health_km", "acc_education_km", "acc_finance_km", "acc_retail_km", "acc_transport_fuel_km", "acc_civic_km",
    "core_services_in_cell", "core_services_within_5km",
    "smod_centre",
]

PLACE_RANK = {"city": 0, "town": 1, "suburb": 2, "village": 3}


def name_urban_areas(d: pd.DataFrame) -> pd.DataFrame:
    """One row per urban cluster, named after the most important OSM place in or next to it."""
    u = d[d["settlement"] == "urban"].copy()
    if u.empty:
        return pd.DataFrame(columns=["urban_cluster_id", "urban_area"])
    places = pd.read_parquet(extract_place_names())
    places["h3"] = [h3.latlng_to_cell(a, b, C.H3_RES) for a, b in zip(places["lat"], places["lon"])]
    places["rank"] = places["place"].map(PLACE_RANK)
    places["population"] = places["population"].fillna(0)
    rows = []
    for cid, g in u.groupby("urban_cluster_id"):
        cells = set(g["h3"])
        near = set().union(*(h3.grid_disk(c, 1) for c in cells))
        inside = places[places["h3"].isin(cells)]
        cand = inside if not inside.empty else places[places["h3"].isin(near)]
        if cand.empty:
            name = f"{g['county'].mode().iat[0]} (unnamed)"
        else:
            cand = cand.sort_values(["rank", "population"], ascending=[True, False])
            name = cand["name"].iat[0]
        w = g["bldg_n"].clip(lower=1)
        rows.append({
            "urban_cluster_id": cid,
            "urban_area": name,
            "type": "urban_centre" if (g["settlement_detail"] == "urban_centre").any() else "urban_town",
            "county": g["county"].mode().iat[0],
            "cells": len(g),
            "buildings": int(g["bldg_n"].sum()),
            "population": int(round(g["pop"].sum())),
            "lat": float(np.average(g["lat"], weights=w)),
            "lon": float(np.average(g["lon"], weights=w)),
        })
    out = pd.DataFrame(rows).sort_values("population", ascending=False)
    # Two clusters can share a nearest place; keep names unique.
    dup = out["urban_area"].duplicated(keep="first")
    out.loc[dup, "urban_area"] = out.loc[dup, "urban_area"] + " (" + out.loc[dup].groupby("urban_area").cumcount().add(2).astype(str) + ")"
    return out


def write(d: pd.DataFrame) -> pd.DataFrame:
    C.OUTPUT.mkdir(parents=True, exist_ok=True)
    areas = name_urban_areas(d)
    d = d.merge(areas[["urban_cluster_id", "urban_area"]], on="urban_cluster_id", how="left")
    out = d[COLUMNS].copy()
    for c in ["bldg_per_km2", "pop_per_km2", "bldg_mean_m2", "pop"]:
        out[c] = out[c].round(1)
    out["footprint_share"] = out["footprint_share"].round(5)
    out["area_km2"] = out["area_km2"].round(4)
    out["kenya_share"] = out["kenya_share"].round(4)
    for c in [c for c in out.columns if c.startswith("acc_")]:
        out[c] = out[c].replace(np.inf, np.nan).round(2)
    out = out.sort_values("h3").reset_index(drop=True)
    out.to_parquet(C.OUTPUT / "kenya_h3r7_settlement.parquet", index=False)
    out.to_csv(C.OUTPUT / "kenya_h3r7_settlement.csv.gz", index=False, compression="gzip")
    out[["h3", "settlement", "settlement_detail", "urbanity_score"]].to_csv(C.OUTPUT / "kenya_h3r7_settlement_lookup.csv.gz", index=False, compression="gzip")
    areas.round({"lat": 5, "lon": 5}).to_csv(C.OUTPUT / "urban_areas.csv", index=False)

    pop = out.pivot_table(index="county", columns="settlement", values="pop", aggfunc="sum", fill_value=0)
    cells = out.pivot_table(index="county", columns="settlement", values="h3", aggfunc="count", fill_value=0)
    summ = pd.DataFrame({
        "population": pop.sum(axis=1).round(),
        **{f"pop_share_{c}": (pop.get(c, 0) / pop.sum(axis=1)).round(4) for c in ["urban", "peri_urban", "rural"]},
        **{f"cells_{c}": cells.get(c, 0) for c in ["urban", "peri_urban", "rural"]},
    }).reset_index().sort_values("county")
    summ.to_csv(C.OUTPUT / "county_summary.csv", index=False)

    compact = {
        "about": "Urban and peri-urban H3 resolution-7 cells in Kenya. Any other cell inside Kenya is rural.",
        "method": "docs/method.md",
        "resolution": C.H3_RES,
        "overture_release": C.OVERTURE_RELEASE,
        "urban": sorted(out.loc[out["settlement"] == "urban", "h3"]),
        "peri_urban": sorted(out.loc[out["settlement"] == "peri_urban", "h3"]),
    }
    (C.OUTPUT / "kenya_h3r7_nonrural.json").write_text(json.dumps(compact, indent=1) + "\n")
    print(f"  wrote {len(out):,} cells, {len(areas)} urban areas, {len(summ)} counties to {C.OUTPUT}")
    return out
