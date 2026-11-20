"""The rules on a synthetic grid, so they can be checked without downloading anything.

    python -m pytest -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import h3
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from settlement import config as C  # noqa: E402
from settlement.calibrate import _best_threshold  # noqa: E402
from settlement.classify import classify, components, within_rings  # noqa: E402

CENTRE = h3.latlng_to_cell(-1.2841, 36.8155, 7)
FAR = h3.latlng_to_cell(0.5, 38.5, 7)  # ~250 km away
CAL = {
    "dense": {"measure": "footprint_share", "threshold": 0.05},
    "moderate": {"measure": "bldg_per_km2", "threshold": 185.0},
    "people_per_building": {"dense": 4.0, "moderate": 2.0, "all": 2.3},
    "urban_centre_min_buildings": 12_000,
    "town_min_buildings": 2_800,
}
CATS = ["health", "education", "finance", "retail", "transport_fuel", "civic"]


def cell_row(c: str, bldg: int, fp_share: float, services: int, pop_per_bldg: float = 3.0) -> dict:
    area = h3.cell_area(c, unit="km^2")
    r = {"h3": c, "area_km2": area, "kenya_share": 1.0, "county": "Test", "lat": 0.0, "lon": 0.0,
         "bldg_n": bldg, "bldg_fp_m2": fp_share * area * 1e6, "pop": bldg * pop_per_bldg, "svc_any_poi": services * 3}
    for i, cat in enumerate(CATS):
        r[f"svc_{cat}"] = 1 if i < services else 0
    return r


def frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    # Access: 0 km where the service is in the cell, else 2.4 km if any neighbour has it, else far.
    have = {cat: set(df.loc[df[f"svc_{cat}"] > 0, "h3"]) for cat in CATS}
    for cat in CATS:
        df[f"acc_{cat}_km"] = [
            0.0 if c in have[cat] else (2.44 if any(n in have[cat] for n in h3.grid_ring(c, 1)) else np.inf)
            for c in df["h3"]
        ]
    return df


def city_rows(bldg_per_cell: int = 3_000) -> list[dict]:
    """A seven-cell dense, fully serviced city (21,000 buildings) with a moderate, serviced ring around it."""
    rows = [cell_row(c, bldg_per_cell, 0.12, 4) for c in h3.grid_disk(CENTRE, 1)]
    rows += [cell_row(c, 1_200, 0.02, 2) for c in h3.grid_ring(CENTRE, 2)]
    rows += [cell_row(c, 30, 0.001, 0) for c in h3.grid_ring(CENTRE, 3)]
    return rows


def classes(df: pd.DataFrame) -> dict[str, str]:
    return dict(zip(df["h3"], df["settlement_detail"]))


def test_components_and_rings():
    disk = set(h3.grid_disk(CENTRE, 1))
    comp = components(disk | {FAR})
    assert len(set(comp.values())) == 2
    assert within_rings({CENTRE}, 1, disk) == disk


def test_dense_serviced_cluster_is_an_urban_centre_with_a_fringe():
    out = classes(classify(frame(city_rows()), CAL))
    assert all(out[c] == "urban_centre" for c in h3.grid_disk(CENTRE, 1))
    assert all(out[c] == "peri_urban_fringe" for c in h3.grid_ring(CENTRE, 2))
    assert all(out[c] == "rural_dispersed" for c in h3.grid_ring(CENTRE, 3))


def test_dense_cells_without_services_are_not_urban():
    """Densely settled farmland: as built-up as a town from space, but no centre."""
    rows = [cell_row(c, 3_000, 0.12, 1) for c in h3.grid_disk(FAR, 1)]
    out = classify(frame(rows), CAL)
    assert (out["settlement"] != "urban").all()


def test_small_town_core_counts_its_surrounding_settlement():
    """One dense serviced cell (1,500 buildings) inside a moderate cluster of 6 x 1,200: a town."""
    rows = [cell_row(FAR, 1_500, 0.08, 4)] + [cell_row(c, 1_200, 0.02, 1) for c in h3.grid_ring(FAR, 1)]
    out = classes(classify(frame(rows), CAL))
    assert out[FAR] == "urban_town"
    alone = classes(classify(frame([cell_row(FAR, 1_500, 0.08, 4)]), CAL))
    assert alone[FAR] != "urban_town"  # 1,500 buildings alone is below the town size


def test_metro_pulls_a_wider_fringe(monkeypatch):
    """A centre past METRO_MIN_POP gets a FRINGE_RINGS_METRO belt (regression: the belt was once always empty)."""
    rows = city_rows(bldg_per_cell=40_000)  # 280,000 buildings x 4 people = 1.12 million
    ring4 = list(h3.grid_ring(CENTRE, 4))
    rows = [r for r in rows if r["h3"] not in set(h3.grid_ring(CENTRE, 3))]
    rows += [cell_row(c, 30, 0.001, 0) for c in h3.grid_ring(CENTRE, 3)]
    rows += [cell_row(c, 600, 0.01, 0) for c in ring4]
    df = frame(rows)
    for cat in C.CORE_SERVICES:  # everyone is within 5 km of services
        df[f"acc_{cat}_km"] = 0.0
    out = classes(classify(df, CAL))
    assert all(out[c] == "peri_urban_fringe" for c in ring4)
    monkeypatch.setattr(C, "METRO_MIN_POP", 10_000_000)
    monkeypatch.setattr(C, "LARGE_CENTRE_MIN_POP", 10_000_000)
    out = classes(classify(df, CAL))
    assert all(out[c] == "rural_dispersed" for c in ring4)  # 116 buildings/km2: below moderate


def test_uninhabited():
    out = classes(classify(frame([cell_row(FAR, 0, 0.0, 0)]), CAL))
    assert out[FAR] == "uninhabited"


def test_best_threshold_recovers_a_clean_split():
    x = np.r_[np.linspace(0, 99, 100), np.linspace(200, 299, 100)]
    truth = x >= 150
    best = _best_threshold(x, truth)
    assert 99 < best["threshold"] <= 200
    assert best["f1"] == pytest.approx(1.0)


def test_urbanity_score_orders_city_above_countryside():
    out = classify(frame(city_rows()), CAL).set_index("h3")
    ring3 = list(h3.grid_ring(CENTRE, 3))
    assert out.loc[CENTRE, "urbanity_score"] > out.loc[ring3, "urbanity_score"].max()
