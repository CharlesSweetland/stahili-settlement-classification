"""Break any H3-keyed data down by settlement type.

    python -m scripts.breakdown points.csv                    # one row per point, an `h3` column
    python -m scripts.breakdown cells.csv --weight people     # one row per cell, with a count column
    python -m scripts.breakdown pins.csv --by report_id       # a breakdown per group

Cells finer than resolution 7 are walked up to their resolution-7 parent;
coarser cells, and cells outside Kenya, count as "unknown". Prints the counts
and shares; `--out` also writes them to CSV.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import h3
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from settlement import config as C  # noqa: E402

ORDER = ["urban", "peri_urban", "rural", "unknown"]


def to_res7(cell: str) -> str | None:
    try:
        r = h3.get_resolution(cell)
    except Exception:  # noqa: BLE001
        return None
    if r < C.H3_RES:
        return None
    return cell if r == C.H3_RES else h3.cell_to_parent(cell, C.H3_RES)


def breakdown(df: pd.DataFrame, weight: str | None = None, by: str | None = None) -> pd.DataFrame:
    lookup = pd.read_csv(C.OUTPUT / "kenya_h3r7_settlement_lookup.csv.gz", usecols=["h3", "settlement"])
    d = df.copy()
    d["h3_r7"] = [to_res7(str(c)) for c in d["h3"]]
    d = d.merge(lookup.rename(columns={"h3": "h3_r7"}), on="h3_r7", how="left")
    d["settlement"] = d["settlement"].fillna("unknown")
    d["_w"] = d[weight] if weight else 1
    keys = [by, "settlement"] if by else ["settlement"]
    out = d.groupby(keys)["_w"].sum().rename("count").reset_index()
    tot = out.groupby(by)["count"].transform("sum") if by else out["count"].sum()
    out["share"] = (out["count"] / tot).round(4)
    out["settlement"] = pd.Categorical(out["settlement"], ORDER, ordered=True)
    return out.sort_values(keys).reset_index(drop=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--weight")
    ap.add_argument("--by")
    ap.add_argument("--out")
    a = ap.parse_args()
    out = breakdown(pd.read_csv(a.csv, dtype={"h3": str}), a.weight, a.by)
    print(out.to_string(index=False))
    if a.out:
        out.to_csv(a.out, index=False)


if __name__ == "__main__":
    main()
