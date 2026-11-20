"""The rules: every cell becomes urban, peri-urban or rural, with a finer detail class.

Read top to bottom; each step only looks at cells the earlier steps left.

1. Density. A cell is *dense* or *moderate* by its buildings: the measure and
   threshold for each come from calibrate.py, as the building test that best
   reproduces the UN's 1,500 and 300 people/km2 on Kenya's own cells.
2. Urban cells. A dense cell is an *urban cell* when it also holds at least
   three of the four core services (health, education, finance, retail)
   inside it. Density alone cannot tell a town from densely settled farmland
   (Kisii, Vihiga); a town is where the services are.
3. Urban centres. Neighbouring urban cells form clusters. A cluster with at
   least the urban-centre building count (~50,000 people) is an urban centre;
   holes in it (a park, an airport, an estate with no mapped services) are
   filled when four of a cell's six neighbours are in the centre.
                                                                 -> urban / urban_centre
4. Towns. Any other urban cell is a town when the contiguous settlement it
   sits in (its cluster of moderate-or-denser cells) holds at least the town
   building count (~5,000 people). A small town's dense core often fills only
   one cell; the people it serves live in the cells around it.  -> urban / urban_town
5. Urban fringe. Around every urban cell, within one ring (three for an urban
   centre of 250,000 people, five for a metropolis of a million), a cell with
   at least half the moderate density and three core services within 5 km is
   the fringe.
                                                                 -> peri_urban / peri_urban_fringe
6. Settlements. Other dense cells, and moderate cells in a town-sized
   moderate cluster that hold three core services themselves, one of them
   commercial (trading centres), are peri-urban when three core services are
   within 5 km.
                                                                 -> peri_urban / peri_urban_settlement
7. The rest is rural: moderate or dense cells are villages, cells with any
   meaningful building density are dispersed rural, and cells with almost
   none are uninhabited.              -> rural / rural_village, rural_dispersed, uninhabited

Alongside the class, `urbanity_score` (0-100) ranks every cell on a continuous
scale for anyone who wants a gradient rather than three boxes.
"""
from __future__ import annotations

from collections import deque

import h3
import numpy as np
import pandas as pd

from . import config as C
from .calibrate import density_frame

CLASSES = ["urban", "peri_urban", "rural"]
DETAIL = [
    "urban_centre", "urban_town",
    "peri_urban_fringe", "peri_urban_settlement",
    "rural_village", "rural_dispersed", "uninhabited",
]
DETAIL_TO_CLASS = {
    "urban_centre": "urban", "urban_town": "urban",
    "peri_urban_fringe": "peri_urban", "peri_urban_settlement": "peri_urban",
    "rural_village": "rural", "rural_dispersed": "rural", "uninhabited": "rural",
}


def components(cells: set[str]) -> dict[str, int]:
    """Connected components of `cells` under H3 adjacency (six neighbours)."""
    comp: dict[str, int] = {}
    cid = 0
    for start in sorted(cells):
        if start in comp:
            continue
        comp[start] = cid
        q = deque([start])
        while q:
            c = q.popleft()
            for n in h3.grid_ring(c, 1):
                if n in cells and n not in comp:
                    comp[n] = cid
                    q.append(n)
        cid += 1
    return comp


def within_rings(seeds: set[str], rings: int, universe: set[str]) -> set[str]:
    """Cells of `universe` within `rings` steps of any seed (seeds included)."""
    seen = {s for s in seeds if s in universe}
    frontier = set(seen)
    for _ in range(rings):
        nxt = set()
        for c in frontier:
            for n in h3.grid_ring(c, 1):
                if n in universe and n not in seen:
                    seen.add(n)
                    nxt.add(n)
        frontier = nxt
    return seen


def classify(df: pd.DataFrame, cal: dict) -> pd.DataFrame:
    d = density_frame(df).set_index("h3", drop=False)
    universe = set(d.index)
    c_urban = cal["urban_centre_min_buildings"]
    c_town = cal["town_min_buildings"]
    ppb_dense = cal["people_per_building"]["dense"]

    core_in_cell = sum((d[f"svc_{s}"] > 0).astype(int) for s in C.CORE_SERVICES)
    core_access = sum((d[f"acc_{s}_km"] <= C.ACCESS_KM).astype(int) for s in C.CORE_SERVICES)
    d["core_services_in_cell"] = core_in_cell
    d["core_services_within_5km"] = core_access
    served = core_access >= C.FRINGE_MIN_CORE_ACCESS
    commercial = sum((d[f"svc_{s}"] > 0).astype(int) for s in C.COMMERCIAL_SERVICES) > 0

    # 1. Density.
    dm, dt = cal["dense"]["measure"], cal["dense"]["threshold"]
    mm, mt = cal["moderate"]["measure"], cal["moderate"]["threshold"]
    is_dense = d[dm] >= dt
    is_mod = (d[mm] >= mt) | is_dense
    d["density_class"] = np.where(is_dense, "dense", np.where(is_mod, "moderate", "low"))
    dense = set(d.index[is_dense])
    moderate = set(d.index[is_mod])

    detail = pd.Series(index=d.index, dtype=object)

    # 2-3. Urban cells, clustered into urban centres.
    urban_cells = set(d.index[is_dense & (core_in_cell >= C.URBAN_CELL_MIN_CORE_SERVICES)])
    comp = components(urban_cells)
    cs = pd.Series(comp, dtype="Int64")
    cl_bldg = d.loc[cs.index, "bldg_n"].groupby(cs.to_numpy()).sum() if len(cs) else pd.Series(dtype=float)
    centre_ids = set(cl_bldg.index[cl_bldg >= c_urban])
    centre_of = {c: i for c, i in comp.items() if i in centre_ids}
    for _ in range(3):  # gap filling
        add = {}
        for c in universe - set(centre_of):
            ids = [centre_of[n] for n in h3.grid_ring(c, 1) if n in centre_of]
            if ids:
                top = max(set(ids), key=ids.count)
                if ids.count(top) >= C.GAP_FILL_NEIGHBOURS:
                    add[c] = top
        if not add:
            break
        centre_of.update(add)
    for c in centre_of:
        detail[c] = "urban_centre"
    co = pd.Series(centre_of, dtype="Int64")
    centre_bldg = d.loc[co.index, "bldg_n"].groupby(co.to_numpy()).sum() if len(co) else pd.Series(dtype=float)
    large_centres = set(centre_bldg.index[centre_bldg * ppb_dense >= C.LARGE_CENTRE_MIN_POP])
    metros = set(centre_bldg.index[centre_bldg * ppb_dense >= C.METRO_MIN_POP])

    # 4. Towns: other urban cells in a town-sized contiguous settlement.
    mcomp = components(moderate)
    ms = pd.Series(mcomp)
    m_bldg = d.loc[ms.index, "bldg_n"].groupby(ms.to_numpy()).sum()
    big_m = set(m_bldg.index[m_bldg >= c_town])
    for c in urban_cells:
        if pd.isna(detail[c]) and mcomp[c] in big_m:
            detail[c] = "urban_town"

    # 5. Urban fringe.
    urban_now = set(detail.index[detail.isin(["urban_centre", "urban_town"])])
    large_seed = {c for c, i in centre_of.items() if i in large_centres}
    metro_seed = {c for c, i in centre_of.items() if i in metros}
    belt = (within_rings(urban_now, C.FRINGE_RINGS, universe)
            | within_rings(large_seed, C.FRINGE_RINGS_LARGE, universe)
            | within_rings(metro_seed, C.FRINGE_RINGS_METRO, universe))
    fringe_ok = (d[mm] >= C.FRINGE_MIN_DENSITY_SHARE * mt) & served
    for c in belt:
        if pd.isna(detail[c]) and fringe_ok[c]:
            detail[c] = "peri_urban_fringe"

    # 6. Settlements: other dense cells, and trading centres.
    for c in dense:
        if pd.isna(detail[c]) and served[c]:
            detail[c] = "peri_urban_settlement"
    for c, i in mcomp.items():
        if i in big_m and pd.isna(detail[c]) and core_in_cell[c] >= C.TRADING_CENTRE_MIN_CORE_SERVICES and commercial[c] and served[c]:
            detail[c] = "peri_urban_settlement"

    # 7. Rural.
    rest = detail.isna()
    detail[rest & is_mod] = "rural_village"
    rest = detail.isna()
    detail[rest & (d["bldg_per_km2"] >= C.UNINHABITED_BLDG_PER_KM2)] = "rural_dispersed"
    detail[detail.isna()] = "uninhabited"

    d["settlement_detail"] = detail
    d["settlement"] = d["settlement_detail"].map(DETAIL_TO_CLASS)
    urban_id = pd.Series({**{c: i for c, i in comp.items()}, **centre_of})
    d["urban_cluster_id"] = urban_id.reindex(d.index).where(d["settlement"] == "urban")
    d["urban_cluster_buildings"] = d["urban_cluster_id"].map(
        d.groupby("urban_cluster_id")["bldg_n"].sum()
    )
    d["urbanity_score"] = urbanity_score(d)
    return d.reset_index(drop=True)


def urbanity_score(d: pd.DataFrame) -> pd.Series:
    """0-100: the mean percentile rank of five measures, over all cells.

    Building density, share of land under roofs, population density, points of
    service in the cell, and core services within 5 km. Uninhabited cells score
    near 0, a city core near 100. Ties share their mean rank.
    """
    parts = [
        d["bldg_per_km2"], d["footprint_share"], d["pop_per_km2"],
        d.get("svc_any_poi", pd.Series(0, index=d.index)), d["core_services_within_5km"],
    ]
    ranks = pd.concat([p.rank(pct=True, method="average") for p in parts], axis=1)
    lo = ranks.mean(axis=1)
    return ((lo - lo.min()) / (lo.max() - lo.min()) * 100).round(1)
