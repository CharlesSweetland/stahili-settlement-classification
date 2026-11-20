"""Three checks, written to docs/validation.md.

1. Against GHSL. The EU Joint Research Centre's GHS-SMOD applies the UN Degree
   of Urbanisation to a population grid built from Sentinel-2 and Landsat
   imagery: an independent, satellite-based answer to the same question. Its
   level-1 classes map onto ours (cities -> urban; towns and semi-dense areas
   -> peri-urban; rural areas -> rural). Agreement is reported over inhabited
   cells and weighted by population.
2. Against the census. KNBS's 2019 census counted 14.8 million of 47.6 million
   people (31.2%) in urban areas, a figure that includes the peri-urban areas
   inside urban centres' boundaries. Our urban and urban + peri-urban shares
   should bracket it, allowing for six years of urban growth.
3. Named places. A hand-made list of places whose character is well known,
   with the classes a Kenyan analyst would accept for each. Edge cases are
   listed and reported, not scored.
"""
from __future__ import annotations

import h3
import numpy as np
import pandas as pd

from . import config as C
from .features import SMOD_TO_3

KNBS_2019_URBAN_SHARE = 14_831_700 / 47_564_296

# name, lat, lon, accepted classes, note
PLACES = [
    ("Nairobi CBD", -1.2841, 36.8155, {"urban"}, ""),
    ("Westlands, Nairobi", -1.2676, 36.8108, {"urban"}, ""),
    ("Kibera, Nairobi", -1.3133, 36.7876, {"urban"}, "informal settlement"),
    ("Eastleigh, Nairobi", -1.2740, 36.8510, {"urban"}, ""),
    ("Mombasa Island", -4.0435, 39.6682, {"urban"}, ""),
    ("Kisumu CBD", -0.0917, 34.7680, {"urban"}, ""),
    ("Nakuru CBD", -0.2833, 36.0667, {"urban"}, ""),
    ("Eldoret CBD", 0.5143, 35.2698, {"urban"}, ""),
    ("Thika town", -1.0333, 37.0693, {"urban"}, ""),
    ("Ruiru", -1.1466, 36.9609, {"urban"}, ""),
    ("Machakos town", -1.5177, 37.2634, {"urban"}, ""),
    ("Nyeri town", -0.4201, 36.9476, {"urban"}, ""),
    ("Meru town", 0.0463, 37.6559, {"urban"}, ""),
    ("Kakamega town", 0.2827, 34.7519, {"urban"}, ""),
    ("Garissa town", -0.4532, 39.6461, {"urban"}, ""),
    ("Malindi", -3.2192, 40.1169, {"urban"}, ""),
    ("Kisii town", -0.6817, 34.7667, {"urban"}, ""),
    ("Lodwar", 3.1191, 35.5973, {"urban"}, ""),
    ("Kitengela", -1.4760, 36.9580, {"urban", "peri_urban"}, "satellite town of Nairobi"),
    ("Ongata Rongai", -1.3967, 36.7550, {"urban", "peri_urban"}, "satellite town of Nairobi"),
    ("Mlolongo", -1.3933, 36.9396, {"urban", "peri_urban"}, ""),
    ("Ngong town", -1.3623, 36.6569, {"urban", "peri_urban"}, ""),
    ("Juja", -1.1028, 37.0144, {"urban", "peri_urban"}, ""),
    ("Kikuyu town", -1.2464, 36.6630, {"urban", "peri_urban"}, ""),
    ("Kiserian", -1.4255, 36.6870, {"peri_urban", "urban"}, "satellite town on the edge of Nairobi"),
    ("Limuru town", -1.1136, 36.6427, {"peri_urban", "urban"}, ""),
    ("Kangundo", -1.3000, 37.3500, {"peri_urban", "urban"}, "small town"),
    ("Matuu", -1.1500, 37.5333, {"peri_urban", "urban"}, "small town"),
    ("Kimilili", 0.7869, 34.7183, {"peri_urban", "urban"}, "small town"),
    ("Isinya", -1.6667, 36.8333, {"peri_urban", "rural"}, "edge of the commuter belt"),
    ("Maasai Mara, Talek", -1.4900, 35.1500, {"rural"}, ""),
    ("Interior Turkana", 3.5000, 35.0000, {"rural"}, ""),
    ("Kerio Valley", 0.7500, 35.6200, {"rural"}, ""),
    ("Tana River interior", -1.5000, 39.8000, {"rural"}, ""),
    ("Rural Machakos, Kalama", -1.6500, 37.3000, {"rural"}, ""),
    ("Kinangop plateau farmland", -0.4500, 36.5500, {"rural"}, ""),
    ("Mount Kenya forest", -0.1500, 37.3000, {"rural"}, ""),
    ("Laikipia ranchland", 0.3000, 36.9000, {"rural"}, ""),
    ("Rural Kitui", -1.5500, 38.3000, {"rural"}, ""),
    ("Rural Vihiga farmland", 0.0500, 34.6800, {"rural", "peri_urban"}, "edge case: densely settled farmland"),
    ("Rural Kisii farmland", -0.7500, 34.8300, {"rural", "peri_urban"}, "edge case: densely settled farmland"),
    ("Kakuma refugee camp", 3.7300, 34.8600, None, "edge case: a dense camp far from any town"),
]


def kappa(ct: pd.DataFrame) -> float:
    m = ct.to_numpy(dtype=float)
    n = m.sum()
    po = np.trace(m) / n
    pe = (m.sum(0) * m.sum(1)).sum() / n**2
    return (po - pe) / (1 - pe)


def ghsl_section(d: pd.DataFrame) -> list[str]:
    inh = d[(d["pop"] > 0) & d["smod_centre"].isin(SMOD_TO_3.keys())].copy()
    inh["ghsl"] = inh["smod_centre"].map(SMOD_TO_3)
    order = ["urban", "peri_urban", "rural"]
    ct_cells = pd.crosstab(inh["settlement"], inh["ghsl"]).reindex(index=order, columns=order, fill_value=0)
    ct_pop = inh.pivot_table(index="settlement", columns="ghsl", values="pop", aggfunc="sum", fill_value=0).reindex(index=order, columns=order, fill_value=0)
    agree_cells = np.trace(ct_cells.to_numpy()) / ct_cells.to_numpy().sum()
    agree_pop = np.trace(ct_pop.to_numpy()) / ct_pop.to_numpy().sum()
    shares = inh.groupby("ghsl")["pop"].sum() / inh["pop"].sum()

    def table(ct, fmt):
        rows = ["| This method \\ GHSL | Urban | Peri-urban | Rural |", "|---|---:|---:|---:|"]
        for r in order:
            rows.append(f"| {r.replace('_', '-').capitalize()} | " + " | ".join(fmt(ct.loc[r, c]) for c in order) + " |")
        return rows

    lines = [
        "## 1. Against GHSL (GHS-SMOD 2025, satellite-derived)",
        "",
        f"Inhabited cells compared: {len(inh):,}. GHSL class taken at each cell's centre.",
        "",
        f"- Agreement, cells: **{agree_cells:.0%}** (Cohen's kappa {kappa(ct_cells):.2f})",
        f"- Agreement, population-weighted: **{agree_pop:.0%}** (kappa {kappa(ct_pop):.2f})",
        f"- GHSL's own population split over the same cells: urban {shares.get('urban', 0):.0%}, peri-urban {shares.get('peri_urban', 0):.0%}, rural {shares.get('rural', 0):.0%}",
        "",
        "Cells:",
        "",
        *table(ct_cells, lambda v: f"{int(v):,}"),
        "",
        "Population (millions):",
        "",
        *table(ct_pop, lambda v: f"{v / 1e6:.2f}"),
        "",
    ]
    return lines


def census_section(d: pd.DataFrame) -> list[str]:
    pop = d.groupby("settlement")["pop"].sum()
    tot = pop.sum()
    u = pop.get("urban", 0) / tot
    pu = pop.get("peri_urban", 0) / tot
    return [
        "## 2. Against the 2019 census",
        "",
        f"KNBS 2019: {KNBS_2019_URBAN_SHARE:.1%} of people in urban areas (core urban and peri-urban inside urban boundaries).",
        "",
        "| This method (WorldPop 2025 people) | Share |",
        "|---|---:|",
        f"| Urban | {u:.1%} |",
        f"| Peri-urban | {pu:.1%} |",
        f"| Urban + peri-urban | {u + pu:.1%} |",
        f"| Rural | {1 - u - pu:.1%} |",
        "",
        "The census urban figure sits between our urban share and our urban + peri-urban share when the",
        "two methods agree on the core and differ on where the edge is drawn; the census draws it at",
        "administrative urban boundaries, this method at the edge of the built-up, serviced area.",
        "",
    ]


def places_section(d: pd.DataFrame) -> list[str]:
    idx = d.set_index("h3")
    rows = ["| Place | Cell | Class | Detail | Buildings/km2 | Accepted | Result |", "|---|---|---|---|---:|---|---|"]
    scored = passed = 0
    for name, lat, lon, ok, note in PLACES:
        c = h3.latlng_to_cell(lat, lon, C.H3_RES)
        r = idx.loc[c] if c in idx.index else None
        cls = r["settlement"] if r is not None else "-"
        det = r["settlement_detail"] if r is not None else "-"
        bd = f"{r['bldg_per_km2']:.0f}" if r is not None else "-"
        if ok is None:
            res = "edge case"
        else:
            scored += 1
            good = cls in ok
            passed += good
            res = "pass" if good else "**miss**"
        acc = ", ".join(sorted(ok)) if ok else "any"
        rows.append(f"| {name}{' (' + note + ')' if note else ''} | `{c}` | {cls} | {det} | {bd} | {acc} | {res} |")
    return ["## 3. Named places", "", f"**{passed} of {scored}** scored places fall in an accepted class.", "", *rows, ""]


def run(d: pd.DataFrame) -> str:
    text = "\n".join([
        "# Validation",
        "",
        "Generated by `settlement/validate.py` on each run; do not edit by hand.",
        "",
        *ghsl_section(d),
        *census_section(d),
        *places_section(d),
    ])
    (C.DOCS / "validation.md").write_text(text)
    print(text[:3000])
    return text
