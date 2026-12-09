# Gold Pipeline: Profile Tables

Produces typical load patterns by time of day, weekday, season and shift.
Use them to compare actual usage with recurring demand.
[Example interval profile](../../data_example/gold/profile_tables/gold_profile_interval.csv)

## What it builds

Outputs go under `data/gold/profile_tables/`.

| Output                               | What it shows                                               |
|--------------------------------------|-------------------------------------------------------------|
| `gold_profile_interval.csv`          | Typical power and energy by interval and calendar group     |
| `gold_profile_daily.csv`             | Average daily use derived from interval profiles            |
| `gold_profile_classic_month.csv`     | Reference month estimated from weekday and weekend averages |
| `gold_profile_seasonal_hourly.csv`   | Typical hourly use by season                                |
| `gold_profile_shift_consumption.csv` | Typical use by shift and day type                           |

## Pipeline steps

1. Read Silver site and device series and select complete readings for the
   interval profiles.
2. Group readings by calendar and clock time, then derive daily and
   classic-month profiles.
3. Build seasonal-hourly and shift summaries from five-minute readings and
   publish sample counts and coverage.

## Entry point

Run from the repository root after [local setup](../../README.md#local-setup)
and [Silver](../../README.md#run-order-for-local-measurements). This stage uses the
Silver site and device series and the [holiday calendar](../../README.md#holiday-calendar).

```bash
.venv/bin/python -m src.gold_transformations.profile_tables.main
```

Check `sample_days` and coverage before comparing profile groups. The
[table catalogue](../table-catalogue.md#gold-profile-tables) gives the row grain.
See the [profile contract](../../src/data_contracts/gold/profile_tables.py) for
columns and the [quality fields](../quality_fields.md) for how coverage is calculated.
