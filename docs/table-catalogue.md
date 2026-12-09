# Table Catalogue

Find the Silver and Gold CSVs below. **One row per** shows which columns to use
when matching rows. See the [pipeline guides](README.md#pipeline-guides) for
inputs, dependencies and run order.

## Timestamps and joins

- Use `time_local` for reporting joins at the same resolution. Silver also
  writes `time_utc`, which is used for device processing and logger matches.
  Gold uses the [2025 Europe/Berlin reporting year](../src/gold_transformations/constants.py)
  and uses device UTC timestamps to combine the two passes through the autumn
  clock hour. For older files without UTC, only matching local labels can be combined.
- Site, solar and device readings at five and 15 minutes use the interval end.
  For example, the 12:00 row groups the five-minute readings labelled 11:50,
  11:55 and 12:00. A complete quarter has all three readings.
- Half-hourly and coarser rows use the start of the reporting period.
  The hour labelled 11:00 includes quarters ending at 11:15 through 12:00.
  Dates, coverage and the analysis year follow the interval start, so a
  reading ending at midnight belongs to the previous day.
- Keep blank readings as missing. A solar value can be missing even when the
  site or device has a reading for the same interval.
- In the peak breakdown, site power repeats on each contributor row. Use the
  site-level peak tables for site power totals.

## Silver Outputs

Paths are relative to `data/silver/`. Each resolution has its own file unless
the filename ends in `_all_resolutions.csv`.

| File                                                                           | One row per                                             |
|--------------------------------------------------------------------------------|---------------------------------------------------------|
| `solar_plants/<plant_id>/datasets/<plant_id>_solar_<resolution>.csv`           | `time_local` in each plant file                         |
| `solar_plants/total/datasets/wide_format/solar_total_wide_<resolution>.csv`    | `time_local`, with columns for each plant and the total |
| `solar_plants/total/datasets/long_format/solar_total_long_<resolution>.csv`    | `time_local`, `plant`                                   |
| `solar_plants/total/datasets/long_format/solar_total_long_all_resolutions.csv` | `time_local`, `plant`, `resolution`                     |
| `main_consumption/datasets/main_consumption_<resolution>.csv`                  | `time_local`                                            |
| `main_consumption/datasets/main_consumption_all_resolutions.csv`               | `time_local`, `resolution`                              |
| `single_consumers/<device>/datasets/<device>_consumption_<resolution>.csv`     | `time_utc` in each device file                          |

## Gold Base Tables

Files are under `data/gold/base_tables/`.

| File                                                               | One row per                                   |
|--------------------------------------------------------------------|-----------------------------------------------|
| `gold_consumption_daily.csv`                                       | `date`, `device`                              |
| `gold_consumption_comparison_days.csv`                             | `date`                                        |
| `plain_consumption/gold_plain_device_consumption_<resolution>.csv` | `time_local`, `device` within each resolution |

Plain consumption resolutions are `5min`, `15min`, `30min`, `hourly` and `daily`.
For site-to-device daily comparisons, use the
[comparison calendar](pipelines/gold-base-tables.md#downstream-notes).

## Gold Profile Tables

Files are under `data/gold/profile_tables/`.

| File                                 | One row per                                                              |
|--------------------------------------|--------------------------------------------------------------------------|
| `gold_profile_interval.csv`          | `device`, `resolution`, `day_type`, `weekday`, `season`, `interval_time` |
| `gold_profile_daily.csv`             | `device`, `season`, `day_type`, `weekday`                                |
| `gold_profile_classic_month.csv`     | `device`, `season`                                                       |
| `gold_profile_seasonal_hourly.csv`   | `device`, `season`, `hour`                                               |
| `gold_profile_shift_consumption.csv` | `device`, `shift`, `day_type`                                            |

## Gold Domain Tables

Paths are relative to `data/gold/domain_tables/`.

| File                                                                              | One row per                                           |
|-----------------------------------------------------------------------------------|-------------------------------------------------------|
| `device_statistics/gold_variability_daily.csv`                                    | `date`, `device`                                      |
| `device_statistics/gold_utilisation_daily.csv`                                    | `date`, `device`                                      |
| `device_statistics/gold_consumption_rolling_30_days.csv`                          | `date`, `device`                                      |
| `peak_analytics/gold_consumption_peak_classification_by_device_15min.csv`         | `time_local`, `device` (including solar contributors) |
| `peak_analytics/gold_consumption_peak_classification_total_power_kw_15min.csv`    | `time_local`                                          |
| `peak_analytics/gold_consumption_peak_classification_imported_power_kw_15min.csv` | `time_local`                                          |
| `ev_charging/gold_ev_charging_events.csv`                                         | `event_id`                                            |
| `heat_pump_pv_alignment/gold_hp_pv_alignment_daily.csv`                           | `date`                                                |

See the [Silver contracts](../src/data_contracts/silver/) and
[Gold contracts](../src/data_contracts/gold/) for filenames and columns and
the [quality fields](quality_fields.md) for flag and coverage definitions.
