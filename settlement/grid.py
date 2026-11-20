"""The H3 grid over Kenya, and a fast point -> cell helper.

Every resolution-7 cell that touches Kenya's land boundary (geoBoundaries
ADM0) is kept, not only those whose centre is inside, so a pin dropped on a
border town always finds its cell. Each cell carries its county (geoBoundaries
ADM1, by the cell centre; border cells whose centre is outside take the
nearest county) and the share of its area inside Kenya.
"""
from __future__ import annotations

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
from shapely.geometry import Polygon

from .config import H3_RES, INTERIM, RAW

ADM0 = RAW / "geoBoundaries-KEN-ADM0.geojson"
ADM1 = RAW / "geoBoundaries-KEN-ADM1.geojson"
OUT = INTERIM / "grid.parquet"


def cell_polygon(cell: str) -> Polygon:
    return Polygon([(lng, lat) for lat, lng in h3.cell_to_boundary(cell)])


def points_to_cells(lat: np.ndarray, lon: np.ndarray, res: int = H3_RES) -> np.ndarray:
    """H3 cell ids (as str) for arrays of points. h3-py has no vector call; this is a tight loop."""
    f = h3.latlng_to_cell
    return np.fromiter((f(a, b, res) for a, b in zip(lat.tolist(), lon.tolist())), dtype=object, count=len(lat))


def build(force: bool = False) -> pd.DataFrame:
    if OUT.exists() and not force:
        return pd.read_parquet(OUT)
    INTERIM.mkdir(parents=True, exist_ok=True)
    kenya = gpd.read_file(ADM0).to_crs(4326)
    shape = h3.geo_to_h3shape(kenya.geometry.union_all().__geo_interface__)
    cells = sorted(h3.h3shape_to_cells_experimental(shape, H3_RES, contain="overlap"))
    inside = set(h3.h3shape_to_cells_experimental(shape, H3_RES, contain="full"))
    df = pd.DataFrame({"h3": cells})
    df["area_km2"] = [h3.cell_area(c, unit="km^2") for c in cells]

    # Share of each border cell inside Kenya, on an equal-area projection. Cells
    # wholly inside are 1 by construction, so only the border ring is intersected.
    ea = "ESRI:54009"
    border = [c for c in cells if c not in inside]
    b = gpd.GeoDataFrame({"h3": border}, geometry=[cell_polygon(c) for c in border], crs=4326).to_crs(ea)
    k_ea = kenya.to_crs(ea).geometry.union_all()
    b["kenya_share"] = (b.intersection(k_ea).area / b.area).clip(0, 1)
    df = df.merge(b[["h3", "kenya_share"]], on="h3", how="left")
    df["kenya_share"] = df["kenya_share"].fillna(1.0)
    df = df[df["kenya_share"] > 0].reset_index(drop=True)

    lat, lng = zip(*(h3.cell_to_latlng(c) for c in df["h3"]))
    df["lat"], df["lon"] = lat, lng
    counties = gpd.read_file(ADM1).to_crs(4326)[["shapeName", "geometry"]].rename(columns={"shapeName": "county"})
    pts = gpd.GeoDataFrame(df[["h3"]], geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs=4326)
    j = gpd.sjoin(pts, counties, how="left", predicate="within")[["h3", "county"]].drop_duplicates("h3")
    miss = j["county"].isna()
    if miss.any():  # border cells whose centre is outside Kenya: nearest county
        near = gpd.sjoin_nearest(pts[pts["h3"].isin(j.loc[miss, "h3"])].to_crs(ea), counties.to_crs(ea), how="left")
        j = pd.concat([j[~miss], near[["h3", "county"]].drop_duplicates("h3")])
    df = df.merge(j, on="h3", how="left")
    df.to_parquet(OUT, index=False)
    return df


if __name__ == "__main__":
    d = build(force=True)
    print(len(d), "cells;", d["area_km2"].sum().round(), "km2;", (d["area_km2"] * d["kenya_share"]).sum().round(), "km2 in Kenya")
    print(d["county"].value_counts().head())
