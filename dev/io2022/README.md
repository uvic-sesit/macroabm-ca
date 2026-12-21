# MacroABM-CA — 2022 Provincial IO Integration

> **Which pickle do I want?** The model runs (onboarding notebook, `scenarios/macro_only.py`, the
> M3-linkages workflow) use the **10-province** pickle `io2022_10prov_2022_v2_pumf_built-2026-08-18.pkl`
> with Canadian households. Copy it from SharePoint; to rebuild it, follow
> [Rebuilding the 10-province production pickle](#rebuilding-the-10-province-production-pickle).
> Sections 1-7 below document the 13-region integration build that it was derived from.

> **Status: work in progress** (branch `feature/io-2022-integration`). The 2022 base year builds and
> runs on the simple/default baseline; it is **stable over 13 quarters — all 13 regions, no collapse,
> 0 NaN/inf** (real GVA 687.3B→676.9B, −1.5%; unemployment 7.7→9.1%). The earlier small-region collapse
> is resolved (INTEGRATION_LOG #35). See [Status & roadmap](#status--roadmap).

Integration of Statistics Canada's 2022 provincial data into the MacroABM-CA DataWrapper: the new
data, build/run instructions, model changes, and remaining work. Behavioural equations are unchanged;
the work is data mapping and calibration.

- Detailed change log (provenance): [`INTEGRATION_LOG.md`](INTEGRATION_LOG.md) (entries #0–#34)
- IO table pipeline (separate repo): `github.com/esizadi/macroabm-io2022` (private) — produces the
  2022 provincial IO table and the validated province×sector inputs used here.

---

## Rebuilding the 10-province production pickle

This rebuilds `io2022_10prov_2022_v2_pumf_built-2026-08-18.pkl`: 10 provinces (territories folded
into ROW), Canadian households (SFS-2023 + CIS-2022 + SHS-2023 survey files), and t0 unemployment
calibrated to LFS 2022. Most users never need this: copy the pinned file instead (see
`docs/canada/canada_beta_model_onboarding_guide.md`, section 3.3).

**Data.** Everything comes from the SESIT SharePoint folder `Projects - Shared/SESIT - MacroABM data`,
subfolder `raw_data/` (about 14 GB, mostly `hfcs/`). Sync it through OneDrive ("Always keep on this
device") or copy it to a local disk. Use the `raw_data/` folder, not `raw_data.zip`, which is an older
snapshot. Take the whole folder, including the loose files at its top level: the build reads
`3610000101_customizedLayoutData - 2014 - processed.csv` from there. Nothing else is needed, and the
scripts never write into this folder.

**Commands**, from the repository root (PowerShell shown; in bash use `export MACROABM_RAW_DATA=...`):

```powershell
$env:MACROABM_RAW_DATA = "C:\path\to\SESIT - MacroABM data\raw_data"
uv sync
uv run python dev/io2022/household_prototype/prepare_household_canadianization.py --real
uv run python dev/io2022/household_prototype/prepare_household_consumption.py --real
uv run python dev/io2022/build_2022_datawrapper_10prov.py --canadianized-households --lfs-unemployment --build-only --pickle dev/pkl_files/io2022_10prov_2022_v2_rebuilt.pkl
```

- The two household steps take under a minute and write
  `dev/io2022/household_prototype/prototype_household*.csv`.
- The build checks its inputs first and names any missing file. It then folds the territories of
  `raw_data/icio/icio_2022_can_provinces.csv` into ROW, writing
  `dev/io2022/_build/icio_2022_can_provinces_10prov.csv` (a few seconds), and builds the pickle
  (about 5 minutes, 20 MB). It will not overwrite an existing pickle: add `--force` to rebuild
  under the same name.
- `MACROABM_RAW_DATA` is the one setting. Without it the scripts look for `raw_data/` at the repository
  root, then `dev/raw_data/`.

**What to expect.** Checked on 2026-12-20 from a fresh clone against the SharePoint data: firms,
households, banks, governments and trade shares match the pinned pickle to within 1e-9 relative
(the build is seeded, so households are reproduced too). Three differences remain, all from code
changes made after the pinned file was built (a simulation from the rebuild has not yet been
compared with one from the pinned file):

| item | pinned file | rebuild | reason |
|---|---|---|---|
| methane (CH4) factors | 4x larger | annualised | calculation fixed in `3f16354`; the model rescales older pickles by the same factor on load |
| exogenous prices `nominal_scale` | absent | present | optional field added later (`e689c66`) |
| OBPS carbon-price tables | stored | absent | no longer read from raw data; the linkage supplies them at run time (`bc1959f`) |

Earlier versions of this recipe failed with
`dev/raw_data_10prov/icio/icio_2022_can_provinces.csv missing`: the build script read only a
hand-made `dev/raw_data_10prov/` folder and ignored `MACROABM_RAW_DATA`. That folder is no longer used.

---

## 1. Scope

The 2022 base year replaces the legacy 2014 provincial table (10 provinces × 43 sectors) with a
**13-region × OECD-50-sector** table (10 provinces + territories YT/NT/NU) and wires in validated 2022
StatCan capital, employment, and compensation data.

---

## 2. New data

All 2022 inputs are produced by the `macroabm-io2022` pipeline from StatCan sources and placed under the
model's `raw_data_path` (`dev/raw_data/`). They are not committed to this repo (policy: no raw/large
data) — see [Inputs](#3-inputs).

| file (under `dev/raw_data/`) | contents | source |
|---|---|---|
| `icio/icio_2022_can_provinces.csv` | 2022 provincial IO table, 13 regions × OECD-50 (~7.9 MB) | `macroabm-io2022` compatibility output `icio_2022_can_provinces_oecd50.csv` |
| `can_2022/capital_stock_end2021_oecd50_by_province_CADmillions.csv` | opening net capital stock (end-2021) | StatCan 36-10-0096 |
| `can_2022/capital_compensation_oecd50_by_province_CADmillions.csv` | capital compensation (GOS + mixed income + net production tax) | 2022 IO VA breakdown |
| `can_2022/employment_shares_oecd50_by_province.csv` | province×sector employment shares | StatCan 36-10-0489 |
| `can_2022/compensation_of_employees_oecd50_by_province_CADmillions.csv` | wages (PRM500000) + employer social contributions (PRM600000) | 2022 IO VA breakdown |

The 2022-specific bundle is ~7.6 MB.

---

## 3. Inputs

`dev/raw_data/` must contain two things:

1. **Base MacroABM-CA inputs** — the standard model `raw_data_path` (`hfcs/`, `wiod_sea/`, `oecd_econ/`,
   `exchange_rates/`, `eurostat/`, `world_bank/`, …). Large and private; not part of the 2022 work and
   not in the repo. The 2022 model will not run on the 2022 files alone.
2. **2022 delta (~7.6 MB)** — the five files in §2, placed as:

```text
raw_data_path/
  icio/icio_2022_can_provinces.csv
  can_2022/
    capital_stock_end2021_oecd50_by_province_CADmillions.csv
    capital_compensation_oecd50_by_province_CADmillions.csv
    employment_shares_oecd50_by_province.csv
    compensation_of_employees_oecd50_by_province_CADmillions.csv
```

The delta is a StatCan-derived output of the private `macroabm-io2022` pipeline; its
`compatibility/icio_2022_can_provinces_oecd50.csv` (→ `icio/icio_2022_can_provinces.csv`) and
`integration_2022_inputs/` files are the canonical source. The compensation file is prebuilt into the
bundle; `prepare_compensation_input.py` only regenerates it from that pipeline.

---

## 4. Build & run

From the repo root, with `dev/raw_data/` populated per §3:

```bash
# Build the 2022 DataWrapper (13 regions × OECD-50) -> dev/pkl_files/io2022_13prov_2022.pkl
uv run python dev/io2022/build_2022_datawrapper.py --force

# Simple/default baseline, 13 quarters (the accepted integration baseline)
uv run python dev/io2022/run_simple_baseline_2022.py --quarters 13
```

- `run_simple_baseline_2022.py` runs the shipped-defaults (no growth overlays) baseline and reports real
  GVA start→end, unemployment, per-province GVA, NaN/inf, and any collapse. This is the validated run.
- The candidate **growth** baseline (`run_candidate_2022.py`, no `--legacy`) is parked (a separate
  demand/intermediate collapse, INTEGRATION_LOG #30) and is not a measure of the 2022 wiring.
- `build_2022_datawrapper.py` reads `dev/raw_data/` and writes `dev/pkl_files/io2022_13prov_2022.pkl`;
  the run script reads that pickle (override with `IO2022_PKL=<path>`). Build takes ~2–3 min.

Validated simple/default 13q result (INTEGRATION_LOG #35): GDP identity balances for all 13 regions at
t0; 0 NaN/inf; real GVA **687.3B → 676.9B (−1.5%)**; unemployment **7.7% → 9.1%**; **all 13 regions
stable, no collapse**.

---

## 5. Model changes

Data/calibration only — no behavioural equations changed. Detail in `INTEGRATION_LOG.md`.

| area | change | log |
|---|---|---|
| Capital treatment | Capital-technology composition sourced from **pre-fold** fixed capital formation (inventories excluded), negatives clipped to zero — fixes a t0→t1 collapse from negative capital entries. Accounting net investment ≠ capital-technology composition. | #29 |
| Employment structure | Province×sector headcount wired to **StatCan 36-10-0489** shares (was HFCS France-proxy split by output). | #31 |
| Firm wage bill | Set to **observed compensation of employees** (PRM500000 wages + PRM600000 employer contributions); `tau_sif` = observed per-province employer ratio. Was the `VA − capital-comp` residual (over-stated). | #32 |
| Currency handling | `from_usd_to_lcu_io` stops the spurious ~1.30 USD→CAD conversion on the **CAD-native** 2022 IO/SEA inputs (Compustat USD data still converts). Model VA/output/compensation now match canonical 2022 CAD. | #33 |
| Trade allocation | Goods-market `origin/destination_trade_proportions`: (a) `simulation.py` reindexes to `all_country_names` order before `.values` — fixes a country-ordering permutation that routed sourcing to non-producers; (b) `_positive_sourcing_flow` builds sourcing shares from **positive-purchase** flows (clip negative inventory/disposal cells), keeping shares ∈ [0,1]. Accounting IO flows untouched. Resolves the small-region collapse. | #35 |

---

## 6. Status & roadmap

**Validated (simple/default baseline):**
- 2022 DataWrapper builds and initializes; GDP identity balances for all 13 regions.
- Capital treatment, employment shares, observed compensation of employees, CAD-native currency.
- **Trade allocation (#35): all 13 regions stable over 13q (no collapse, 0 NaN/inf); the small-region
  collapse is resolved.**

**Deferred — quality improvements, no longer blockers:**
1. **Zero-sector handling** — genuinely-empty (province, sector) cells still use the ε floor
   (`_floor_empty_provincial_sectors`, #28); replace with principled model-side handling. Harmless
   placeholder now that trade allocation is fixed.
2. **Small-region synthetic-population scaling** — territories still use `scale=10` (#21); a principled
   per-region rule is a resolution/quality improvement, not a stability fix (the collapse it was blamed
   for was actually the trade-allocation bug, now fixed).

**Deferred (until otherwise scheduled):**
- HFCS-2021 Canadianization (household block still uses the raw European wave).
- Candidate growth baseline (parked, #30).
- Post-2022 external-series / vintage inputs.

---

## 7. Layout

```text
dev/io2022/
  README.md                      this document
  INTEGRATION_LOG.md             detailed change log (#0–#35)
  NEW_THREAD_HANDOFF.md          working handoff / forensic notes
  build_2022_datawrapper.py      builds the 2022 DataWrapper pickle
  build_2022_datawrapper_10prov.py  builds the 10-province production pickle (see the rebuild section)
  fold_territories_2022.py       folds YT/NT/NU into ROW (called by the 10-province build)
  lfs_unemployment_2022.py       --lfs-unemployment: t0 unemployment calibrated to LFS 2022
  household_prototype/           Canadian household inputs (survey prep scripts, PUMF instructions)
  run_simple_baseline_2022.py    runs the validated simple/default 13q baseline
  run_candidate_2022.py          candidate growth baseline (parked, #30)
  prepare_compensation_input.py  regenerate the CoE input from the io2022 pipeline
  inspect_and_smoke_2022.py      quick init/smoke inspection
```

Code changes are in `macro_data/` (readers, synthetic population/firms); see the log for exact files.

---

## Maintenance

For each further 2022 change: add a numbered entry to `INTEGRATION_LOG.md`
(change | reason | validation | remaining), then update the affected row/section here (Model changes /
Status & roadmap) and the status banner. Keep this document a summary with pointers; keep detail in the log.
