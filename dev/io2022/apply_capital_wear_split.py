"""Correct how capital wear is split across sectors in a built 10-province 2022 pickle.

Why: icio_sea_matching._add_country_investment weights each sector by capital compensation / firm GFCF of the
good with the SAME INDEX, i.e. by what the sector sells as a capital good, not by what it invests (issue #110
item 2). That weight becomes the wear rate (capital_inputs_depreciation_matrix): hospitality wears out 124% a year.

--split legacy (default)  every dependent field is recomputed from the existing rates; the result must equal the source.
--split statcan_cfc       wear by sector follows geometric depreciation, StatCan 36-10-0096 (2022, total
                          non-residential, current prices), scaled so each province's total wear is unchanged.

Only the split across sectors changes: capital-good mix, stocks, output, prices, wages and province totals stay.
The rates CSV was produced with macro_data/can2022/capital.py (Clean Build, e6be38d6): cfc_quarterly(2022) on this
pickle's output, territories left out as in the pickle. The source pickle is never written.

Usage: python dev/io2022/apply_capital_wear_split.py --source SRC.pkl --output OUT.pkl [--split statcan_cfc]
"""
import argparse
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

RATES = Path(__file__).with_name("capital_wear_36100096_2022_10prov.csv")


def target_wear(region, industries, legacy, split, rates):
    """Quarterly wear by sector. Non-legacy splits keep the province total."""
    if split == "legacy":
        return legacy
    row = rates[rates["region"] == region].set_index("oecd")["cfc_cad_millions"].reindex(industries)
    if row.isna().any():
        raise ValueError(f"{region}: no wear figure for {list(row[row.isna()].index)}")
    return row.to_numpy(float) / row.sum() * legacy.sum()


def apply_split(data, split, rates):
    industries = list(data["industries"])
    for name, c in data["synthetic_countries"].items():
        firms, fd, tax = c.firms, c.firms.firm_data, c.tax_data
        if not np.array_equal(fd["Industry"].to_numpy(int), np.arange(len(industries))):
            raise ValueError(f"{name}: expected one firm per sector, in order")
        production, price = fd["Production"].to_numpy(float), fd["Price"].to_numpy(float)
        old = firms.capital_inputs_depreciation_matrix
        rate = old.sum(axis=0)
        legacy = production * rate
        if split == "legacy":
            matrix = old.copy()
        else:
            wear = target_wear(str(name).split("_")[-1], industries, legacy, split, rates)
            if np.any((wear > 0) & (production <= 0)):
                raise ValueError(f"{name}: wear on a sector without output")
            live = int(np.argmax(rate))
            mix = old[:, live] / rate[live]  # one capital-good mix per province
            matrix = mix[:, None] * np.divide(wear, production, out=np.zeros_like(wear), where=production > 0)[None, :]

        used_before = firms.used_capital_inputs
        used = (production * matrix).T
        cost = used.sum(axis=1) * price
        delta = cost - used_before.sum(axis=1) * price

        firms.capital_inputs_depreciation_matrix = matrix
        firms.used_capital_inputs = used
        frame = c.industry_data["capital_inputs_depreciation_matrix"]
        c.industry_data["capital_inputs_depreciation_matrix"] = pd.DataFrame(matrix.copy(), index=frame.index, columns=frame.columns)

        # Emissions embodied in capital goods: proportional to wear, the mix being unchanged.
        before = used_before.sum(axis=1)
        ratio = np.divide(used.sum(axis=1), before, out=np.ones_like(before), where=before > 0)
        for col in [x for x in fd.columns if x.endswith("Capital Emissions")]:
            fd[col] = fd[col].to_numpy(float) * ratio

        intermediate = (production / firms.intermediate_inputs_productivity_matrix).T.sum(axis=1) * price
        labour = fd["Total Wages"].to_numpy(float) * (1 + tax.employer_social_insurance_tax)
        fd["Profits"] = (production * price - labour - intermediate - cost
                         - fd["Taxes paid on Production"].to_numpy(float) - fd["Interest paid"].to_numpy(float))
        fd["Unit Costs"] = fd["Unit Costs"].to_numpy(float) + np.divide(delta, production, out=np.zeros_like(delta), where=production > 0)
        taxes = tax.profit_tax * np.maximum(0.0, fd["Profits"].to_numpy(float))
        change = taxes.sum() - fd["Corporate Taxes Paid"].sum()
        fd["Corporate Taxes Paid"] = taxes
        for col in ("Corporate Taxes", "Revenue"):
            c.central_government.central_gov_data[col] = c.central_government.central_gov_data[col] + change
    return data


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--source", required=True, type=Path)
    a.add_argument("--output", required=True, type=Path)
    a.add_argument("--split", choices=["legacy", "statcan_cfc"], default="legacy")
    a = a.parse_args()
    if a.output.exists():
        raise SystemExit(f"{a.output} exists; choose another name")
    with open(a.source, "rb") as f:
        data = pickle.load(f)
    apply_split(data, a.split, pd.read_csv(RATES))
    with open(a.output, "wb") as f:
        pickle.dump(data, f)
    print(f"wrote {a.output} ({a.split})")


if __name__ == "__main__":
    main()
