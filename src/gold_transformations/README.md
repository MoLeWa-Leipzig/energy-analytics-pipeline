# Gold transformation overview

Gold turns standardised Silver time series into tables for the case-study
analysis. The [table catalogue](../../docs/table-catalogue.md#gold-base-tables)
lists filenames, what each row represents and the join keys. To inspect results
without running the pipeline, start with the
[bundled daily consumption example](../../data_example/gold/base_tables/gold_consumption_daily.csv).

## Run order

Run [Silver](../silver_transformations/README.md) first, then run Gold from
the repository root:

```bash
.venv/bin/python -m src.gold_transformations.main
```

[Gold main](main.py) builds these stages in order. Each guide has a command
for running its stage independently and lists the required inputs.

| Stage    | What it produces                                                                                        | Guide                                                         |
|----------|---------------------------------------------------------------------------------------------------------|---------------------------------------------------------------|
| Base     | Timestamped consumption, daily totals and the comparison-day calendar                                   | [Base tables](../../docs/pipelines/gold-base-tables.md)       |
| Profiles | Typical consumption by time of day, weekday, season or shift, plus daily averages and monthly estimates | [Profile tables](../../docs/pipelines/gold-profile-tables.md) |
| Domain   | Device statistics, peak classifications, EV charging sessions and heat-pump/PV alignment                | [Domain tables](../../docs/pipelines/gold-domain-tables.md)   |

See the [logging guide](../../docs/logging.md) for run messages and diagnostics.

---

## Inputs and shared scope

The shared analysis covers the EV charger, heat pump and main compressor in
the **2025 Berlin calendar year**. Compressor 2 belongs to a separate
February 2026 trial. [Analysis settings](constants.py)

| Input             | How Gold uses it                                             | Reference                                                       |
|-------------------|--------------------------------------------------------------|-----------------------------------------------------------------|
| Silver devices    | Five- and fifteen-minute power and energy series             | [Device contract](../data_contracts/silver/single_consumers.py) |
| Silver site total | Site totals, device shares, remainders and grid-import peaks | [Site contract](../data_contracts/silver/main_consumption.py)   |
| Silver solar      | PV availability and contribution to site demand peaks        | [Solar contract](../data_contracts/silver/solar.py)             |
| Holiday calendar  | Workday and non-working-day labels                           | [Calendar setup](../../README.md#holiday-calendar)              |

Find the input paths in the [Silver table catalogue](../../docs/table-catalogue.md#silver-outputs).
The [shared CSV writer](io.py) checks schemas against the
[Gold contracts](../data_contracts/gold/) before saving output.

## Interpreting the tables

- Remainder rows show the site total after subtracting one named device or all
  three devices in the shared analysis. Compare a device with its remainder to
  see how it contributes to the site total. The remainders overlap.
- For daily device comparisons, join the
  [comparison-day calendar](../../docs/pipelines/gold-base-tables.md#downstream-notes)
  on `date` and filter to `is_device_comparison_day = True`. Check
  `energy_coverage_ratio` and `is_low_coverage_day` for individual daily series.
  The plain consumption exports carry `has_incomplete_input` at the interval level.
- In a peak comparison, `has_incomplete_total_input` describes the site total.
  Check the individual device and solar readings to assess their contributions.

See the [quality-field contract](../../docs/quality_fields.md) for profile
coverage, unknown values and daylight-saving rules.
