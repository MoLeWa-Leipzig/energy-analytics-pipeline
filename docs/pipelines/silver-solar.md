# Silver Pipeline: Solar Plants

Produces five-minute solar generation by plant and for the whole site.
Site consumption uses the wide total to estimate energy flows. The long tables
support comparisons between plants.
[Example solar output](../../data_example/silver/solar_plants/total/datasets/wide_format/solar_total_wide_5min.csv)

## What it builds

Outputs go under `data/silver/solar_plants/`.

| Output           | Use                                                             |
|------------------|-----------------------------------------------------------------|
| Per-plant series | Power, energy and coverage for each plant                       |
| Wide totals      | One row per interval with individual plant and site-wide values |
| Long totals      | One row per plant and interval for reporting                    |

The tables cover five-minute, 15-minute, hourly, daily, weekly and monthly
resolutions. The [table catalogue](../table-catalogue.md#silver-outputs) lists
filenames and columns used to join the tables.

## Pipeline steps

1. Read vendor CSVs, map plant names from the configuration and discard
   invalid timestamps or power values. Keep the last usable duplicate.
2. Build a five-minute series for each plant and align the plants by timestamp.
3. Calculate the site total when every configured plant has a reading. Keep
   missing readings as unknown and record coverage, then aggregate and reshape
   the outputs for reporting.

## Entry point

Run from the repository root after [local setup](../../README.md#local-setup).

```bash
.venv/bin/python -m src.silver_transformations.solar_plants.main
```

The reader scans `data/bronze/solar_plants/` for CSVs with one preamble line
and the headers `Time`, `Plant name` and `Real-time power(kW)`.
Set plant IDs, source names and display labels using the
[configuration template](../../src/silver_transformations/solar_plants/plant_config.env.example).
Environment values override file settings.

Check [run outcomes](../logging.md#run-outcomes-and-existing-files) before
using the wide total in [site consumption](silver-main-consumption.md).
See the [solar contract](../../src/data_contracts/silver/solar.py) for the schema
and the [quality fields](../quality_fields.md) for coverage.
