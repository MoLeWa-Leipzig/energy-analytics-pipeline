# Gold Pipeline: Base Tables

Produces the consumption tables used for daily energy balances, interval
charts and site-to-device comparisons.
[Example daily table](../../data_example/gold/base_tables/gold_consumption_daily.csv)

## What it builds

Outputs go under `data/gold/base_tables/`.

| Output                                                             | What it shows                                                                                   |
|--------------------------------------------------------------------|-------------------------------------------------------------------------------------------------|
| `gold_consumption_daily.csv`                                       | Daily kWh, share of the site total and coverage for each series                                 |
| `gold_consumption_comparison_days.csv`                             | Dates eligible for comparing the site and all three devices                                     |
| `plain_consumption/gold_plain_device_consumption_<resolution>.csv` | Timestamped power and energy at five-minute, 15-minute, 30-minute, hourly and daily resolutions |

## Pipeline steps

1. Combine the Silver site and device series and add calendar labels.
2. Sum available energy by date and device, calculate coverage, and derive the
   site remainder by subtracting the monitored device energy.
3. Select shared comparison dates and export the timestamped series for
   interval charts.

## Entry point

Run from the repository root after [local setup](../../README.md#local-setup)
and [Silver](../../README.md#run-order-for-local-measurements). This stage reads the
Silver site and device series and the [holiday calendar](../../README.md#holiday-calendar).

```bash
.venv/bin/python -m src.gold_transformations.base_tables.main
```

## Downstream notes

Join the comparison calendar on `date` and filter to
`is_device_comparison_day = True` for daily comparisons. The site and all
three devices must have known energy and a Gold daily low-coverage flag of
`False`.

See the [table catalogue](../table-catalogue.md#gold-base-tables) for row grain,
the [Gold base contract](../../src/data_contracts/gold/base_tables.py) for
columns and the [quality fields](../quality_fields.md) for flag and coverage
definitions.
