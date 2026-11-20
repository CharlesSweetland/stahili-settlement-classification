"""OpenStreetMap points of service for Kenya, from the Geofabrik extract.

DuckDB's spatial extension reads the .osm.pbf directly. Amenities mapped as a
node keep their own coordinates; amenities mapped as a way (a school's
compound, a hospital's outline) are placed at the mean of their nodes, which
is inside or very near the shape at H3 resolution 7 (cells ~2.4 km across).
Relations (rare for amenities) are skipped.

Only tags that say a service is there are kept: amenity, shop, healthcare,
office, craft and public_transport. One row per feature.
"""
from __future__ import annotations

import duckdb

from .config import INTERIM, RAW

PBF = RAW / "kenya-latest.osm.pbf"
OUT = INTERIM / "osm_pois.parquet"

KEYS = ["amenity", "shop", "healthcare", "office", "craft", "public_transport"]


def extract(force: bool = False):
    if OUT.exists() and not force:
        return OUT
    con = duckdb.connect()
    con.sql("INSTALL spatial; LOAD spatial;")
    pbf = PBF.as_posix()
    has_key = " OR ".join(f"tags['{k}'] IS NOT NULL" for k in KEYS)
    cols = ", ".join(f"tags['{k}'] AS {k}" for k in KEYS)
    con.sql(f"CREATE TABLE osm AS SELECT kind, id, tags, refs, lat, lon FROM ST_ReadOSM('{pbf}') WHERE kind IN ('node', 'way')")
    con.sql(
        f"""CREATE TABLE tagged AS
            SELECT kind, id, tags, refs, lat, lon FROM osm
            WHERE ({has_key})"""
    )
    con.sql(
        """CREATE TABLE way_xy AS
           SELECT w.id, avg(n.lat) AS lat, avg(n.lon) AS lon
           FROM (SELECT id, unnest(refs) AS ref FROM tagged WHERE kind = 'way') w
           JOIN osm n ON n.kind = 'node' AND n.id = w.ref
           GROUP BY w.id"""
    )
    con.sql(
        f"""COPY (
            SELECT t.kind, t.id, t.tags['name'] AS name,
                   COALESCE(t.lat, w.lat) AS lat, COALESCE(t.lon, w.lon) AS lon, {cols}
            FROM tagged t LEFT JOIN way_xy w ON t.kind = 'way' AND w.id = t.id
            WHERE COALESCE(t.lat, w.lat) IS NOT NULL
        ) TO '{OUT.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"""
    )
    return OUT


PLACES_OUT = INTERIM / "osm_places.parquet"


def extract_place_names(force: bool = False):
    """OSM place nodes (city, town, suburb, village), used only to name urban areas in the outputs."""
    if PLACES_OUT.exists() and not force:
        return PLACES_OUT
    con = duckdb.connect()
    con.sql("INSTALL spatial; LOAD spatial;")
    con.sql(
        f"""COPY (
            SELECT id, tags['name'] AS name, tags['place'] AS place, lat, lon,
                   TRY_CAST(tags['population'] AS BIGINT) AS population
            FROM ST_ReadOSM('{PBF.as_posix()}')
            WHERE kind = 'node' AND tags['place'] IN ('city', 'town', 'suburb', 'village') AND tags['name'] IS NOT NULL
        ) TO '{PLACES_OUT.as_posix()}' (FORMAT parquet)"""
    )
    return PLACES_OUT


if __name__ == "__main__":
    p = extract()
    c = duckdb.connect()
    print(c.sql(f"SELECT kind, count(*) FROM '{p.as_posix()}' GROUP BY 1").fetchall())
    for k in KEYS:
        print(k, c.sql(f"SELECT {k}, count(*) n FROM '{p.as_posix()}' WHERE {k} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 25").fetchall())
