"""Overture Maps extracts for Kenya: building footprints and places.

Overture publishes GeoParquet on S3 with a STAC index giving each file's
bounding box, so only the files that touch Kenya are opened, and DuckDB's row
group pruning on the `bbox` columns reads only the parts inside it. Nothing
global is downloaded.

Buildings: Overture's footprints merge OpenStreetMap with the machine-learned
footprints Google (Open Buildings) and Microsoft (Global ML Building
Footprints) trace from satellite imagery. In Kenya most of them are the
machine-learned ones, so this layer is the satellite signal of the method.
"""
from __future__ import annotations

import time

import duckdb

from .config import INTERIM, KENYA_BBOX, OVERTURE_STAC_INDEX


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.sql("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    return con


def files_for(con: duckdb.DuckDBPyConnection, collection: str) -> list[str]:
    """The HTTPS paths of the release's files in `collection` whose bounding box touches Kenya."""
    x0, y0, x1, y1 = KENYA_BBOX
    rows = con.sql(
        f"""SELECT assets.aws.href FROM read_parquet('{OVERTURE_STAC_INDEX}')
            WHERE collection = '{collection}'
              AND bbox.xmax >= {x0} AND bbox.xmin <= {x1} AND bbox.ymax >= {y0} AND bbox.ymin <= {y1}
            ORDER BY 1"""
    ).fetchall()
    return [r[0] for r in rows]


def _bbox_where() -> str:
    x0, y0, x1, y1 = KENYA_BBOX
    return f"bbox.xmin >= {x0} AND bbox.xmax <= {x1} AND bbox.ymin >= {y0} AND bbox.ymax <= {y1}"


def extract_buildings(force: bool = False) -> list:
    """One parquet per Overture file: footprint centre, area (m2, on the ellipsoid), height, source."""
    out_dir = INTERIM / "buildings"
    out_dir.mkdir(parents=True, exist_ok=True)
    con = connect()
    files = files_for(con, "building")
    outs = []
    for i, href in enumerate(files):
        out = out_dir / f"part_{i:02d}.parquet"
        outs.append(out)
        if out.exists() and not force:
            continue
        t = time.time()
        tmp = out.with_suffix(".tmp")
        con.sql(
            f"""COPY (
                SELECT (bbox.xmin + bbox.xmax) / 2 AS lon,
                       (bbox.ymin + bbox.ymax) / 2 AS lat,
                       ST_Area_Spheroid(geometry) AS area_m2,
                       height, num_floors,
                       sources[1].dataset AS source
                FROM read_parquet('{href}')
                WHERE {_bbox_where()}
            ) TO '{tmp.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"""
        )
        tmp.replace(out)
        n = con.sql(f"SELECT count(*) FROM '{out.as_posix()}'").fetchall()[0][0]
        print(f"  buildings file {i + 1}/{len(files)}: {n:,} footprints in {time.time() - t:.0f}s", flush=True)
    return outs


def extract_places(force: bool = False):
    """Every Overture place in the Kenya envelope with its category fields and confidence."""
    out = INTERIM / "places.parquet"
    if out.exists() and not force:
        return out
    INTERIM.mkdir(parents=True, exist_ok=True)
    con = connect()
    files = files_for(con, "place")
    cols = {c[0] for c in con.sql(f"DESCRIBE SELECT * FROM read_parquet('{files[0]}')").fetchall()}
    extra = []
    if "basic_category" in cols:
        extra.append("basic_category")
    if "taxonomy" in cols:
        extra.append("taxonomy.primary AS taxonomy_primary")
        extra.append("array_to_string(taxonomy.hierarchy, '>') AS taxonomy_hierarchy")
    if "categories" in cols:
        extra.append("categories.primary AS category")
        extra.append("array_to_string(categories.alternate, '|') AS alternates")
    if "operating_status" in cols:
        extra.append("operating_status")
    sel = ", ".join(extra)
    con.sql(
        f"""COPY (
            SELECT id, names.primary AS name,
                   (bbox.xmin + bbox.xmax) / 2 AS lon, (bbox.ymin + bbox.ymax) / 2 AS lat,
                   confidence, {sel}
            FROM read_parquet({files!r})
            WHERE {_bbox_where()}
        ) TO '{out.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"""
    )
    return out


if __name__ == "__main__":
    import sys

    what = sys.argv[1] if len(sys.argv) > 1 else "buildings"
    if what == "buildings":
        extract_buildings()
    elif what == "places":
        print(extract_places())
    elif what == "schema":
        c = connect()
        f = files_for(c, sys.argv[2])
        for row in c.sql(f"DESCRIBE SELECT * FROM read_parquet('{f[0]}')").fetchall():
            print(row[0], row[1][:300])
