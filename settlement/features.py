"""Per-cell measures, one function per source. Each writes data/interim/<name>.parquet keyed on `h3`.

  buildings   count, footprint area, size mix and source of the Overture footprints
  population  WorldPop 2025 (constrained, 100 m) summed into the cell
  ghsl        the GHSL Degree of Urbanisation class (GHS-SMOD 2025, 1 km) at the cell centre
  services    points of service by category, from Overture places, OpenStreetMap and
              the public health facility list for sub-Saharan Africa (Maina et al. 2019)
"""
from __future__ import annotations

import zipfile

import duckdb
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import rasterio
from pyproj import Transformer
from rasterio.windows import Window

from .config import INTERIM, KENYA_BBOX, RAW
from .grid import points_to_cells

# Footprints below this are mostly artefacts of the ML tracing (or latrines and
# granaries); above the upper bound they are warehouses, airports, greenhouse
# blocks, which say little about settlement. Both are kept in the footprint
# area measure but not counted as buildings.
MIN_BUILDING_M2 = 10.0
MAX_BUILDING_M2 = 20_000.0


def _in_bbox(lat, lon):
    x0, y0, x1, y1 = KENYA_BBOX
    return (lon >= x0) & (lon <= x1) & (lat >= y0) & (lat <= y1)


# --------------------------------------------------------------------------- buildings
def buildings(force: bool = False) -> pd.DataFrame:
    out = INTERIM / "f_buildings.parquet"
    if out.exists() and not force:
        return pd.read_parquet(out)
    parts = sorted((INTERIM / "buildings").glob("part_*.parquet"))
    acc = []
    for p in parts:
        t = pq.read_table(p, columns=["lon", "lat", "area_m2", "source"]).to_pandas()
        t = t[_in_bbox(t["lat"], t["lon"]) & t["area_m2"].notna()]
        if t.empty:
            continue
        t["h3"] = points_to_cells(t["lat"].to_numpy(), t["lon"].to_numpy())
        a = t["area_m2"]
        counted = (a >= MIN_BUILDING_M2) & (a <= MAX_BUILDING_M2)
        t = t.assign(
            n=counted.astype(np.int64),
            fp=a.clip(upper=MAX_BUILDING_M2 * 5),
            n_ge_100=(counted & (a >= 100)).astype(np.int64),
            n_ge_300=(counted & (a >= 300)).astype(np.int64),
            n_osm=(counted & (t["source"] == "OpenStreetMap")).astype(np.int64),
            fp_counted=a.where(counted, 0.0),
        )
        acc.append(t.groupby("h3")[["n", "fp", "n_ge_100", "n_ge_300", "n_osm", "fp_counted"]].sum())
        print(f"  {p.name}: {int(t['n'].sum()):,} buildings", flush=True)
    b = pd.concat(acc).groupby(level=0).sum().reset_index()
    b = b.rename(columns={"n": "bldg_n", "fp": "bldg_fp_m2", "n_ge_100": "bldg_n_ge_100", "n_ge_300": "bldg_n_ge_300", "n_osm": "bldg_n_osm"})
    b["bldg_mean_m2"] = np.where(b["bldg_n"] > 0, b["fp_counted"] / b["bldg_n"].clip(lower=1), np.nan)
    b = b.drop(columns="fp_counted")
    b.to_parquet(out, index=False)
    return b


# --------------------------------------------------------------------------- population
def _worldpop_path():
    for p in sorted(RAW.glob("ken_pop_*.tif")) + sorted(RAW.glob("ken_ppp_*.tif")):
        return p
    raise FileNotFoundError("No WorldPop raster in data/raw (run scripts/download.py)")


def population(force: bool = False) -> pd.DataFrame:
    """Sum WorldPop people per cell: each 100 m pixel goes to the cell holding its centre."""
    out = INTERIM / "f_population.parquet"
    if out.exists() and not force:
        return pd.read_parquet(out)
    acc = []
    with rasterio.open(_worldpop_path()) as src:
        nodata = src.nodata
        step = 2048
        for r0 in range(0, src.height, step):
            win = Window(0, r0, src.width, min(step, src.height - r0))
            a = src.read(1, window=win)
            ok = np.isfinite(a) & (a > 0)
            if nodata is not None:
                ok &= a != nodata
            if not ok.any():
                continue
            rows, cols = np.nonzero(ok)
            xs, ys = rasterio.transform.xy(src.transform, rows + r0, cols, offset="center")
            xs, ys = np.asarray(xs), np.asarray(ys)
            df = pd.DataFrame({"h3": points_to_cells(ys, xs), "pop": a[ok].astype(np.float64)})
            acc.append(df.groupby("h3")["pop"].sum())
    p = pd.concat(acc).groupby(level=0).sum().rename("pop").reset_index()
    p.to_parquet(out, index=False)
    return p


# --------------------------------------------------------------------------- GHSL
SMOD_CLASSES = {
    30: "urban_centre", 23: "dense_urban_cluster", 22: "semi_dense_urban_cluster", 21: "suburban_or_peri_urban",
    13: "rural_cluster", 12: "low_density_rural", 11: "very_low_density_rural", 10: "water",
}
# Level 1 of the Degree of Urbanisation, mapped onto this repo's three classes.
SMOD_TO_3 = {30: "urban", 23: "peri_urban", 22: "peri_urban", 21: "peri_urban", 13: "rural", 12: "rural", 11: "rural", 10: "rural"}


def ghsl(grid: pd.DataFrame, force: bool = False) -> pd.DataFrame:
    """GHS-SMOD class of the 1 km pixel at each cell's centre, and the most urban class of the pixels in the cell."""
    out = INTERIM / "f_ghsl.parquet"
    if out.exists() and not force:
        return pd.read_parquet(out)
    z = next(RAW.glob("GHS_SMOD_*.zip"))
    tif_dir = INTERIM / "ghsl"
    tif_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(z) as zf:
        name = next(n for n in zf.namelist() if n.endswith(".tif"))
        tif = tif_dir / name
        if not tif.exists():
            zf.extract(name, tif_dir)
    with rasterio.open(tif) as src:
        to_moll = Transformer.from_crs(4326, src.crs, always_xy=True)
        x0, y0, x1, y1 = KENYA_BBOX
        mx, my = to_moll.transform([x0, x1, x0, x1], [y0, y0, y1, y1])
        win = rasterio.windows.from_bounds(min(mx), min(my), max(mx), max(my), src.transform).round_offsets().round_lengths()
        a = src.read(1, window=win)
        tr = src.window_transform(win)
        # Centre sample.
        cx, cy = to_moll.transform(grid["lon"].to_numpy(), grid["lat"].to_numpy())
        rr, cc = rasterio.transform.rowcol(tr, cx, cy)
        rr, cc = np.asarray(rr), np.asarray(cc)
        okc = (rr >= 0) & (rr < a.shape[0]) & (cc >= 0) & (cc < a.shape[1])
        centre = np.full(len(grid), -1, dtype=np.int32)
        centre[okc] = a[rr[okc], cc[okc]]
        # Every pixel centre -> cell, keep the most urban class per cell.
        rows, cols = np.nonzero(a > 0)
        xs, ys = rasterio.transform.xy(tr, rows, cols, offset="center")
        to_ll = Transformer.from_crs(src.crs, 4326, always_xy=True)
        lon, lat = to_ll.transform(np.asarray(xs), np.asarray(ys))
        px = pd.DataFrame({"h3": points_to_cells(np.asarray(lat), np.asarray(lon)), "v": a[rows, cols]})
        px = px[px["v"] != 10]
        mx_cls = px.groupby("h3")["v"].max().rename("smod_max")
    g = pd.DataFrame({"h3": grid["h3"].to_numpy(), "smod_centre": centre}).merge(mx_cls, on="h3", how="left")
    g.to_parquet(out, index=False)
    return g


# --------------------------------------------------------------------------- services
# Each service category, from each source. Overture's `basic_category` and
# OSM tag values are matched exactly; the health list is all health.
SERVICE_CATEGORIES = ["health", "education", "finance", "retail", "transport_fuel", "civic"]

OVERTURE_MAP = {
    "health": {"hospital", "health_care", "outpatient_care_facility", "pharmacy_and_drug_store", "dental_clinic", "medical_service",
               "diagnostics_imaging_or_lab_service", "specialized_medical_facility", "specialized_health_care", "behavioral_or_mental_health_clinic",
               "vision_or_eye_care_clinic", "physical_medicine_and_rehabilitation"},
    "education": {"place_of_learning", "elementary_school", "high_school", "middle_school", "preschool", "college_university", "education",
                  "specialty_school", "educational_service"},
    "finance": {"bank_or_credit_union", "atm", "financial_service"},
    "retail": {"food_and_beverage_store", "shopping", "shopping_mall", "convenience_store", "farmers_market", "wholesaler", "department_store",
               "warehouse_club_store", "hardware_home_and_garden_store", "fashion_and_apparel_store", "electronics_store", "specialty_store",
               "personal_care_and_beauty_store", "vehicle_parts_store"},
    "transport_fuel": {"gas_station", "public_transit_facility_or_service", "train_station", "airport", "taxi_or_ride_share_service"},
    "civic": {"government_office", "police_station", "courthouse", "post_office", "community_center", "library"},
}
OSM_SQL = {
    "health": "amenity IN ('hospital','clinic','doctors','pharmacy','dentist') OR healthcare IS NOT NULL OR shop = 'chemist'",
    "education": "amenity IN ('school','kindergarten','college','university') OR office = 'educational_institution'",
    "finance": "amenity IN ('bank','atm','bureau_de_change','money_transfer','mobile_money_agent','microfinance') OR office IN ('financial','insurance') OR shop = 'money_lender'",
    "retail": "shop IS NOT NULL OR amenity = 'marketplace'",
    "transport_fuel": "amenity IN ('fuel','bus_station','taxi') OR public_transport IN ('station','platform')",
    "civic": "amenity IN ('police','townhall','courthouse','post_office','community_centre','library') OR office IN ('government','administrative')",
}


def services(force: bool = False) -> pd.DataFrame:
    out = INTERIM / "f_services.parquet"
    if out.exists() and not force:
        return pd.read_parquet(out)
    con = duckdb.connect()
    frames = []
    # Overture places: keep confident records (Overture's own guidance treats < 0.5 as doubtful).
    pl = (INTERIM / "places.parquet").as_posix()
    for cat, vals in OVERTURE_MAP.items():
        v = ",".join(f"'{x}'" for x in sorted(vals))
        d = con.sql(f"SELECT lat, lon FROM '{pl}' WHERE confidence >= 0.5 AND basic_category IN ({v})").df()
        d["cat"], d["src"] = cat, "overture"
        frames.append(d)
    d = con.sql(f"SELECT lat, lon FROM '{pl}' WHERE confidence >= 0.5").df()
    d["cat"], d["src"] = "any_poi", "overture"
    frames.append(d)
    osm = (INTERIM / "osm_pois.parquet").as_posix()
    for cat, where in OSM_SQL.items():
        d = con.sql(f"SELECT lat, lon FROM '{osm}' WHERE {where}").df()
        d["cat"], d["src"] = cat, "osm"
        frames.append(d)
    d = con.sql(f"SELECT lat, lon FROM '{osm}' WHERE amenity NOT IN ('toilets','water_point','drinking_water','parking','bench','shelter','waste_disposal','waste_basket') OR amenity IS NULL").df()
    d["cat"], d["src"] = "any_poi", "osm"
    frames.append(d)
    hf = pd.read_excel(RAW / "sub-saharan_health_facilities.xlsx")
    hf = hf[hf["Country"] == "Kenya"].rename(columns={"Lat": "lat", "Long": "lon"})[["lat", "lon"]].dropna()
    hf["cat"], hf["src"] = "health", "health_list"
    frames.append(hf)
    allp = pd.concat(frames, ignore_index=True)
    allp = allp[_in_bbox(allp["lat"], allp["lon"])]
    allp["h3"] = points_to_cells(allp["lat"].to_numpy(), allp["lon"].to_numpy())
    wide = allp.pivot_table(index="h3", columns="cat", values="src", aggfunc="size", fill_value=0)
    wide.columns = [f"svc_{c}" for c in wide.columns]
    src = allp.pivot_table(index="h3", columns="src", values="cat", aggfunc="size", fill_value=0)
    src.columns = [f"pts_{c}" for c in src.columns]
    s = wide.join(src, how="outer").fillna(0).astype(np.int64).reset_index()
    s.to_parquet(out, index=False)
    return s


if __name__ == "__main__":
    import sys

    from .grid import build

    which = sys.argv[1:] or ["buildings", "population", "ghsl", "services"]
    if "buildings" in which:
        b = buildings(force=True)
        print("buildings:", len(b), "cells,", int(b["bldg_n"].sum()), "buildings")
    if "population" in which:
        p = population(force=True)
        print("population:", len(p), "cells,", round(p["pop"].sum()), "people")
    if "ghsl" in which:
        g = ghsl(build(), force=True)
        print("ghsl:", g["smod_centre"].value_counts().to_dict())
    if "services" in which:
        s = services(force=True)
        print("services:", len(s), "cells;", s.drop(columns="h3").sum().to_dict())
