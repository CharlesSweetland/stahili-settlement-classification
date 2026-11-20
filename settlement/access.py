"""Access to services: distance from every cell to the nearest cell holding a service.

A multi-source breadth-first search over the H3 grid: every cell holding at
least one point of the category starts at ring 0, and each step out is one
ring of neighbours. Rings convert to kilometres at the mean distance between
neighbouring resolution-7 cell centres (sqrt(3) x mean edge length, ~2.44 km).

This is straight-line access on the grid, not travel time: it ignores roads,
rivers and terrain. It is a fair proxy for the question "is there a clinic, a
school, a bank or a shop nearby?", which is what the classification asks.
"""
from __future__ import annotations

from collections import deque

import h3
import numpy as np
import pandas as pd

from .config import H3_RES

KM_PER_RING = float(np.sqrt(3) * h3.average_hexagon_edge_length(H3_RES, unit="km"))
MAX_RINGS = 60  # ~146 km; beyond this, "far"


def ring_distance(cells: pd.Series, sources: set[str]) -> np.ndarray:
    """Rings from each of `cells` to the nearest cell in `sources` (np.inf past MAX_RINGS)."""
    universe = set(cells)
    dist: dict[str, int] = {}
    q: deque[str] = deque()
    for c in sources:
        if c in universe:
            dist[c] = 0
            q.append(c)
    while q:
        c = q.popleft()
        d = dist[c]
        if d >= MAX_RINGS:
            continue
        for n in h3.grid_ring(c, 1):
            if n in universe and n not in dist:
                dist[n] = d + 1
                q.append(n)
    return np.array([dist.get(c, np.inf) for c in cells], dtype=float)


def access_km(df: pd.DataFrame, categories: list[str]) -> pd.DataFrame:
    """Add `acc_<cat>_km` for each category, from the `svc_<cat>` counts on `df`."""
    out = df.copy()
    for cat in categories:
        col = f"svc_{cat}"
        src = set(out.loc[out[col] > 0, "h3"])
        out[f"acc_{cat}_km"] = ring_distance(out["h3"], src) * KM_PER_RING
    return out
