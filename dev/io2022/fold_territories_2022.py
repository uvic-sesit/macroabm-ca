"""Fold the three territories (YT/NT/NU) of the 2022 provincial IO table into ROW.

The production CER-MacroABM workflow is a 10-province structure end to end (region maps,
labour-force index, per-province linkage artefacts, policy tables). Rather than threading
CAN_YT/CAN_NT/CAN_NU through every one of those, this script produces a 10-province
variant of the 13-region 2022 table by AGGREGATING the territory rows and columns into
ROW. Folding is a pure aggregation -- every accounting identity (row/column sums, VA,
Output) is preserved by construction; territory-province trade simply becomes external
trade, which mirrors how the CER linkage already treats the territories (dropped from
every linkage channel by design).

Input : <raw-data root>/icio/icio_2022_can_provinces.csv (13 regions x OECD-50). The root is
        $MACROABM_RAW_DATA, else <repo>/raw_data, else <repo>/dev/raw_data (see household_prototype/_paths.py).
Output: dev/io2022/_build/icio_2022_can_provinces_10prov.csv (same layout, 10 CAN regions). The shared
        raw-data folder is only read, never written.

build_2022_datawrapper_10prov.py calls fold() itself, so running this script by hand is optional.

Usage:
    uv run python dev/io2022/fold_territories_2022.py [--input PATH] [--output PATH]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent / "household_prototype"))
from _paths import raw_data_root  # $MACROABM_RAW_DATA / <repo>/raw_data / <repo>/dev/raw_data

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = raw_data_root(REPO_ROOT) / "icio" / "icio_2022_can_provinces.csv"
DEFAULT_OUTPUT = REPO_ROOT / "dev" / "io2022" / "_build" / "icio_2022_can_provinces_10prov.csv"
TERRITORIES = ["CAN_YT", "CAN_NT", "CAN_NU"]


def fold(input_path: Path, output_path: Path) -> None:
    df = pd.read_csv(input_path, header=[0, 1], index_col=[0, 1])

    # --- rows: add each territory's (region, industry) row onto ROW's matching row.
    for terr in TERRITORIES:
        block = df.loc[terr]
        for industry in block.index:
            df.loc[("ROW", industry)] += block.loc[industry].values
    df = df.drop(index=TERRITORIES, level=0)

    # --- columns: same, per (industry | final-demand category) label.
    cols = df.columns
    for terr in TERRITORIES:
        terr_cols = [c for c in cols if c[0] == terr]
        for _, label in terr_cols:
            df[("ROW", label)] += df[(terr, label)].values
    df = df.drop(columns=TERRITORIES, level=0)

    # Sanity: a pure fold moves values, it never creates or destroys them.
    check = pd.read_csv(input_path, header=[0, 1], index_col=[0, 1])
    if abs(check.sum().sum() - df.sum().sum()) > 1e-6 * abs(check.sum().sum()):
        raise AssertionError(
            f"fold changed the grand total: {check.sum().sum():.6e} -> {df.sum().sum():.6e}"
        )

    remaining = sorted({c for c, _ in df.columns if str(c).startswith("CAN_")})
    if len(remaining) != 10 or any(t in remaining for t in TERRITORIES):
        raise AssertionError(f"expected 10 CAN regions after fold, got {remaining}")

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path)
    print(f"folded table written to {output_path}")
    print(f"regions: {remaining}")
    print(f"grand total preserved: {check.sum().sum():.6e} == {df.sum().sum():.6e}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = ap.parse_args()
    fold(args.input, args.output)


if __name__ == "__main__":
    main()
