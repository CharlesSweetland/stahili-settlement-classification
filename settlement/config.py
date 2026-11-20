"""Every source version, path and threshold in one place.

Change a number here, re-run `python -m scripts.run_all`, and the outputs, the
validation report and the map are rebuilt from it. Nothing else holds a magic
number.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"          # downloads; gitignored
INTERIM = ROOT / "data" / "interim"  # per-step caches; gitignored
OUTPUT = ROOT / "data" / "output"    # published results; committed
MAPS = ROOT / "maps"
DOCS = ROOT / "docs"

# --- Grid -------------------------------------------------------------------
H3_RES = 7  # ~5.16 km2 per cell; the resolution Stahili's Location pins use

# Rough Kenya envelope used only to cut the global files before the exact
# boundary test (lon_min, lat_min, lon_max, lat_max).
KENYA_BBOX = (33.89, -4.72, 41.95, 5.06)

# --- Sources ----------------------------------------------------------------
OVERTURE_RELEASE = "2026-11-18.0"
OVERTURE_STAC_INDEX = f"https://stac.overturemaps.org/{OVERTURE_RELEASE}/collections.parquet"

GEOBOUNDARIES_API = "https://www.geoboundaries.org/api/current/gbOpen/KEN/{level}/"

WORLDPOP_URLS = [
    # Newest first; the first one that downloads is used and recorded in the run log.
    "https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2025/KEN/v1/100m/constrained/ken_pop_2025_CN_100m_R2025A_v1.tif",
    "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/BSGM/KEN/ken_ppp_2020_constrained.tif",
]

HEALTH_FACILITIES_URL = (
    "https://data.humdata.org/dataset/eb1ba830-9464-43c8-9370-28cee0c99f5d/resource/"
    "758d5c17-88f4-42b2-9d4b-4bfe32d4acf7/download/sub-saharan_health_facilities.xlsx"
)
OSM_PBF_URL = "https://download.geofabrik.de/africa/kenya-latest.osm.pbf"

GHSL_SMOD_URL = (
    "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_SMOD_GLOBE_R2023A/"
    "GHS_SMOD_E2025_GLOBE_R2023A_54009_1000/V2-0/GHS_SMOD_E2025_GLOBE_R2023A_54009_1000_V2_0.zip"
)

# --- Classification ---------------------------------------------------------
# The method borrows the shape of the UN Degree of Urbanisation (Dijkstra et
# al. 2021, endorsed by the UN Statistical Commission in 2020): a density test
# per cell, a contiguity test over clusters of cells, a size test per cluster.
# Building footprints stand in for population as the density measure, so the
# test runs on what can be seen from space. The UN's population thresholds are
# the targets; calibrate.py turns them into building thresholds and records
# the result in data/output/calibration.json and docs/calibration.md.
DENSE_POP_PER_KM2 = 1500      # UN "high-density" cell
MODERATE_POP_PER_KM2 = 300    # UN "moderate-density" cell
URBAN_CENTRE_MIN_POP = 50_000 # UN urban centre
TOWN_MIN_POP = 5_000          # UN urban cluster (a town)

# Gap filling: a cell with at least this many of its six neighbours in one
# urban centre joins it (the UN method fills holes the same way).
GAP_FILL_NEIGHBOURS = 4

# Services. The four "core" categories that make a place function as a
# centre; the access test counts how many are within ACCESS_KM.
CORE_SERVICES = ["health", "education", "finance", "retail"]
ACCESS_KM = 5.0
# A dense cell is an urban cell only when it holds at least this many of the
# core categories itself. This is what separates a town from densely settled
# farmland (Kisii, Vihiga): both are dense from space, only one is a centre.
URBAN_CELL_MIN_CORE_SERVICES = 3
# A trading centre: a moderate-density cell holding this many core categories
# itself, at least one of them commercial (finance or retail). Schools and
# clinics alone do not make a centre: in the highlands they are in nearly
# every rural cell.
TRADING_CENTRE_MIN_CORE_SERVICES = 3
COMMERCIAL_SERVICES = ["finance", "retail"]

# The urban fringe: rings of cells around urban cells where built-up, serviced
# cells count as peri-urban. Bigger places pull a wider belt: one ring (~2.4 km)
# around a town, three (~7 km) around an urban centre of 250,000 people, five
# (~12 km) around a metropolis of a million.
FRINGE_RINGS = 1
FRINGE_RINGS_LARGE = 3
LARGE_CENTRE_MIN_POP = 250_000
FRINGE_RINGS_METRO = 5
METRO_MIN_POP = 1_000_000
# A fringe cell needs at least this share of the moderate-density building threshold.
FRINGE_MIN_DENSITY_SHARE = 0.5
# A fringe cell must also reach this many core services within ACCESS_KM.
FRINGE_MIN_CORE_ACCESS = 3

# Below this many buildings per km2 a cell is "uninhabited" (rangeland, forest, water).
UNINHABITED_BLDG_PER_KM2 = 2.0
