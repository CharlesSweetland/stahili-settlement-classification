"""A static map for the README (GitHub does not render the interactive one): maps/kenya_settlement_h3r7.png."""
from __future__ import annotations

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from . import config as C  # noqa: E402
from .grid import ADM1, cell_polygon  # noqa: E402
from .webmap import COLORS, LABELS  # noqa: E402


def write(d: pd.DataFrame) -> None:
    keep = d[d["settlement_detail"] != "uninhabited"]
    g = gpd.GeoDataFrame(keep[["settlement_detail"]], geometry=[cell_polygon(c) for c in keep["h3"]], crs=4326)
    counties = gpd.read_file(ADM1).to_crs(4326)
    fig, axes = plt.subplots(1, 2, figsize=(14, 8), gridspec_kw={"width_ratios": [1.15, 1]})
    for ax, (bbox, title) in zip(axes, [((33.8, -4.8, 42.0, 5.1), "Kenya"), ((36.45, -1.75, 37.35, -0.85), "Nairobi metro")]):
        counties.boundary.plot(ax=ax, color="#bbbbbb", linewidth=0.3)
        for k in LABELS:
            if k == "uninhabited":
                continue
            sub = g[g["settlement_detail"] == k]
            if len(sub):
                sub.plot(ax=ax, color=[c / 255 for c in COLORS[k]], linewidth=0)
        ax.set_xlim(bbox[0], bbox[2])
        ax.set_ylim(bbox[1], bbox[3])
        ax.set_title(title, loc="left", fontsize=12)
        ax.set_axis_off()
    handles = [Patch(color=[c / 255 for c in COLORS[k]], label=LABELS[k]) for k in LABELS if k != "uninhabited"]
    axes[0].legend(handles=handles, loc="lower left", frameon=False, fontsize=9)
    pop = d.groupby("settlement")["pop"].sum()
    tot = pop.sum()
    fig.suptitle(
        f"Settlement type of every H3 resolution-7 cell: urban {pop.get('urban', 0) / tot:.0%}, "
        f"peri-urban {pop.get('peri_urban', 0) / tot:.0%}, rural {pop.get('rural', 0) / tot:.0%} of people",
        x=0.02, ha="left", fontsize=13,
    )
    fig.text(0.02, 0.02, "Sources: Overture Maps Foundation (buildings, places), OpenStreetMap contributors, WorldPop, "
             "Maina et al. 2019, geoBoundaries.", fontsize=8, color="#666666")
    C.MAPS.mkdir(parents=True, exist_ok=True)
    fig.savefig(C.MAPS / "kenya_settlement_h3r7.png", dpi=130, bbox_inches="tight")
    plt.close(fig)
