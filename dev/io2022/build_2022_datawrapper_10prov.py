"""Build the 10-PROVINCE 2022 DataWrapper (production-workflow variant).

Same as build_2022_datawrapper.py (the colleague's validated 13-region build) except:
  * territories YT/NT/NU are folded into ROW at the IO-table level
    (fold_territories_2022.fold) instead of being simulated -- the production
    CER-MacroABM workflow is a 10-province structure end to end, and the CER linkage
    drops the territories from every channel by design;
  * no territory scale hack needed.

Inputs: the raw-data root is $MACROABM_RAW_DATA, else <repo>/raw_data, else <repo>/dev/raw_data
(household_prototype/_paths.py). Point it at the SESIT SharePoint folder
"SESIT - MacroABM data/raw_data" (unzipped). The script folds that root's 13-region
icio/icio_2022_can_provinces.csv into dev/io2022/_build/icio_2022_can_provinces_10prov.csv on
every build and reads it from there; the shared folder itself is never written.

The production pickle (io2022_10prov_2022_v2_pumf_built-2026-08-18.pkl) recipe is in
dev/io2022/README.md, "Rebuilding the 10-province production pickle".

Usage:
    uv run python dev/io2022/build_2022_datawrapper_10prov.py --canadianized-households \
        --lfs-unemployment --build-only --pickle dev/pkl_files/<name>.pkl
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import sys

import numpy as np

from macro_data import DataWrapper, configuration_utils
from macro_data.configuration.countries import Country as CountryCode
from macro_data.configuration.region import Region

sys.path.insert(0, str(Path(__file__).resolve().parent / "household_prototype"))
from _paths import raw_data_root  # $MACROABM_RAW_DATA / <repo>/raw_data / <repo>/dev/raw_data
from fold_territories_2022 import DEFAULT_OUTPUT as FOLDED_IO_CSV, fold

REPO_ROOT = Path(__file__).resolve().parents[2]
INPUT_PATH = raw_data_root(REPO_ROOT)
PKL_PATH = REPO_ROOT / "dev" / "pkl_files" / "io2022_10prov_2022.pkl"
# Validated national Canadian household file (SFS-2023 donor transplant + CIS-2022 income
# + SHS-2023 consumption). With --canadianized-households every province samples this
# CAD-native distribution instead of the French HFCS proxy. Generate it with:
#   uv run python dev/io2022/household_prototype/prepare_household_canadianization.py --real
#   uv run python dev/io2022/household_prototype/prepare_household_consumption.py
CANADIANIZED_HH_CSV = REPO_ROOT / "dev" / "io2022" / "household_prototype" / "prototype_household_consumption.csv"

# The production 10 provinces, in the same (alphabetical-by-code) order as the legacy
# 2014 provincial build, so the goods market's participant order matches the sorted
# trade-proportion DataFrames exactly as before (the explicit reindex in simulation.py
# makes this a belt-and-braces choice rather than a correctness requirement).
REGIONS = [
    Region.from_code("CAN_AB", "Alberta"),
    Region.from_code("CAN_BC", "British Columbia"),
    Region.from_code("CAN_MB", "Manitoba"),
    Region.from_code("CAN_NB", "New Brunswick"),
    Region.from_code("CAN_NL", "Newfoundland and Labrador"),
    Region.from_code("CAN_NS", "Nova Scotia"),
    Region.from_code("CAN_ON", "Ontario"),
    Region.from_code("CAN_PE", "Prince Edward Island"),
    Region.from_code("CAN_QC", "Quebec"),
    Region.from_code("CAN_SK", "Saskatchewan"),
]


def check_inputs(raw_root: Path, canadianized_households: bool, lfs_unemployment: bool) -> None:
    """Fail early, naming every missing input, instead of deep inside the build."""
    required = {
        "icio/icio_2022_can_provinces.csv": "2022 provincial IO table (13 regions)",
        "can_2022/employment_shares_oecd50_by_province.csv": "2022 provincial inputs",
        "hfcs": "household survey folder",
        "emission_factors/emitting_fraction_CO2.csv": "emission shares",
        "emission_factors/EN-GHG_EconSectByGas-CA_Emissions_2014_2023_v4.csv": "methane inventory",
        "cims_prices/firm_prices.csv": "exogenous sector prices",
    }
    if lfs_unemployment:
        required["canadian_inputs/provincial_macro_series.csv"] = "LFS 2022 unemployment targets"
    missing = [f"  {rel}  ({what})" for rel, what in required.items() if not (raw_root / rel).exists()]
    # Read from the root itself, and skipped without an error when absent (ProvincialLabourReader),
    # which silently changes wages and everything built on them.
    if not any(raw_root.glob("3610000101_customizedLayoutData*processed.csv")):
        missing.append("  3610000101_customizedLayoutData - 2014 - processed.csv  (StatCan labour share, "
                       "at the top of raw_data/, not in a subfolder)")
    if canadianized_households and not CANADIANIZED_HH_CSV.exists():
        missing.append(
            f"  {CANADIANIZED_HH_CSV.relative_to(REPO_ROOT)}  (run the two household_prototype prep "
            "scripts first, see dev/io2022/README.md)"
        )
    if missing:
        raise FileNotFoundError(
            f"Raw-data root: {raw_root}\nMissing:\n" + "\n".join(missing) + "\n"
            "Set MACROABM_RAW_DATA to the SharePoint folder 'SESIT - MacroABM data/raw_data' "
            "(the folder holding icio/, can_2022/, hfcs/, ...)."
        )


def build_data_config(scale: int = 1000, canadianized_households: bool = False):
    data_config = configuration_utils.default_data_configuration(
        countries=["CAN"],
        aggregate_industries=False,
        proxy_country_dict={"CAN": "FRA"},
        use_disagg_can_2014_reader=False,
        year=2022,
    )

    data_config.year = 2022
    data_config.time_unit = 3
    data_config.can_disaggregation = False
    data_config.aggregate_industries = False
    data_config.prune_date = None
    data_config.seed = 0

    base_config = data_config.country_configs[CountryCode("CAN")]
    base_config.single_firm_per_industry = True
    base_config.single_bank = True
    base_config.single_government_entity = True
    base_config.firms_configuration.constructor = "Default"
    base_config.scale = scale

    for region in REGIONS:
        region_config = base_config.model_copy(deep=True)
        region_config.eu_proxy_country = CountryCode("FRA")
        region_config.scale = scale
        data_config.country_configs[region] = region_config

    data_config.aggregation_structure = {CountryCode("CAN"): REGIONS}
    data_config.provincial_io_csv = FOLDED_IO_CSV
    if canadianized_households:
        if not CANADIANIZED_HH_CSV.exists():
            raise FileNotFoundError(
                f"{CANADIANIZED_HH_CSV} missing -- run the two household_prototype prep "
                "scripts first (see the note beside CANADIANIZED_HH_CSV)."
            )
        data_config.canadianized_can_households_csv = CANADIANIZED_HH_CSV
    return data_config


def build_pickle(pkl_path: Path = PKL_PATH, scale: int = 1000, force: bool = False,
                 lfs_unemployment: bool = False, canadianized_households: bool = False):
    if pkl_path.exists() and not force:
        print(f"Pickle already exists at {pkl_path} - skipping (use --force to rebuild).")
        return
    print(f"Raw-data root: {INPUT_PATH}")
    check_inputs(INPUT_PATH, canadianized_households, lfs_unemployment)
    fold(INPUT_PATH / "icio" / "icio_2022_can_provinces.csv", FOLDED_IO_CSV)
    pkl_path.parent.mkdir(parents=True, exist_ok=True)
    data_config = build_data_config(scale=scale, canadianized_households=canadianized_households)
    t0 = time.time()
    creator = DataWrapper.from_config(
        configuration=data_config,
        raw_data_path=INPUT_PATH,
        single_hfcs_survey=True,
    )
    if lfs_unemployment:
        # Opt-in "option 2" calibration: reclassify surplus unemployed to inactive so
        # each province's t0 unemployment matches LFS 2022 (see lfs_unemployment_2022).
        from lfs_unemployment_2022 import apply_lfs_unemployment
        apply_lfs_unemployment(creator, INPUT_PATH, seed=data_config.seed)
    creator.save(pkl_path)
    print(f"Pickle saved to {pkl_path} ({(time.time() - t0) / 60:.1f} min)")
    return creator


def inspect(pkl_path: Path = PKL_PATH):
    data = DataWrapper.init_from_pickle(pkl_path)
    provinces = [c for c in data.all_country_names if str(c).startswith("CAN_")]
    print(f"\n=== 2022 10-province DataWrapper init inspection ===")
    print(f"base year: {data.configuration.year}")
    print(f"n_industries: {data.n_industries}")
    print(f"industries: {list(data.industries)}")
    print(f"n regions: {len(provinces)} -> {[str(p) for p in provinces]}")
    print(f"all_country_names: {[str(c) for c in data.all_country_names]}")
    for p in provinces:
        sc = data.synthetic_countries[p]
        print(f"  {str(p):8s} n_sellers_by_industry sum={np.sum(sc.n_sellers_by_industry)} "
              f"n_buyers={sc.n_buyers}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", type=int, default=1000)
    ap.add_argument("--pickle", type=Path, default=PKL_PATH)
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--force", action="store_true", help="rebuild pickle even if it exists")
    ap.add_argument("--canadianized-households", action="store_true",
                    help="sample the validated Canadian household distribution "
                         "(SFS-2023 + CIS-2022 + SHS-2023) instead of the French HFCS proxy")
    ap.add_argument("--lfs-unemployment", action="store_true",
                    help="calibrate t0 unemployment to LFS 2022 per province (option 2: "
                         "surplus unemployed -> inactive; employment untouched)")
    args = ap.parse_args()

    build_pickle(pkl_path=args.pickle, scale=args.scale, force=args.force,
                 lfs_unemployment=args.lfs_unemployment,
                 canadianized_households=args.canadianized_households)
    if not args.build_only:
        inspect(args.pickle)
