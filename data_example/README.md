# Synthetic energy data example

This example follows two days of energy data from raw meter exports to
reporting tables. It includes a site grid meter, two solar plants, an EV
charger, a heat pump and a compressor. The measurements and plant labels
are invented. The [example fixture](../tests/support/example_fixtures.py)
shows how the readings were generated.

## What’s in this folder

| Path                       | Contents                                                                                                                |
|----------------------------|-------------------------------------------------------------------------------------------------------------------------|
| `bronze/`                  | Raw exports with 15-minute grid readings (Excel), five-minute solar readings (CSV) and 30-second device readings (CSV). |
| `lookup/`                  | Holiday calendar for classifying workdays and non-working days.                                                         |
| `silver/`                  | Cleaned time series, energy totals and data-quality diagnostics.                                                        |
| `gold/`                    | Reporting tables for consumption, comparison dates, load profiles, charging sessions and peaks.                         |
| `plant_config.env.example` | Maps the sample solar source labels to plant IDs.                                                                       |

The Silver and Gold CSVs are reference outputs generated with English labels.

---

## Pipeline walkthroughs using the bundled data

The three walkthroughs below link to the code that produces each result.

| Walkthrough                                                          | Code                                                                                                                                                                                                     |
|----------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [Site energy balance](#check-the-energy-balance)                     | [Grid and solar alignment](../src/silver_transformations/main_consumption/solar_enrichment.py) · [Daily consumption](../src/gold_transformations/base_tables/consumption_daily.py)                       |
| [EV charging sessions](#from-meter-readings-to-ev-charging-sessions) | [Session detection](../src/gold_transformations/domain_tables/ev_charging.py)                                                                                                                            |
| [Peak-shaving opportunity](#assess-a-peak-shaving-opportunity)       | [Peak classification](../src/gold_transformations/domain_tables/peak_analytics/peak_classification_tables.py) · [Device contributions](../src/gold_transformations/domain_tables/peak_analytics/main.py) |

### Check the energy balance

Start with the [Gold daily consumption table](gold/base_tables/gold_consumption_daily.csv)
and the [device comparison calendar](gold/base_tables/gold_consumption_comparison_days.csv).

| Date       | Site observations         | Device comparison day | Site total (kWh) | Site minus all three devices (kWh) |
|------------|---------------------------|-----------------------|-----------------:|-----------------------------------:|
| 2025-02-03 | 30 minutes                | No                    |             10.8 |                                7.2 |
| 2025-02-04 | 288 five-minute intervals | Yes                   |            291.6 |                              118.8 |

Silver aligns grid readings with five-minute solar generation. On 3 February,
the plants recorded **3.3 kWh** in total. Only **1.8 kWh** overlapped with the
meter's observed half-hour, which also had **9 kWh** of grid import. The
estimated site total for that half-hour is **10.8 kWh**. Compare the
[Silver solar totals](silver/solar_plants/total/datasets/wide_format/solar_total_wide_daily.csv)
with the [Silver site totals](silver/main_consumption/datasets/main_consumption_daily.csv).

The pipeline treats solar generation during grid import as consumed on site.
On 4 February, **288 kWh** of import and **3.6 kWh** of solar give **291.6 kWh**
of site consumption. The three devices account for **172.8 kWh**, leaving
**118.8 kWh** of other site consumption.

The 3 February totals cover only the observed half-hour. The site and all
three devices have **2.1%** daily energy coverage (6 of 288 slots), so their
Gold daily rows show `is_low_coverage_day = True`. Gold keeps the partial
totals and excludes the date from device comparisons. See the
[comparison-day rules](../docs/pipelines/gold-base-tables.md#downstream-notes)
and [coverage definitions](../docs/quality_fields.md#calculation-and-policy-boundaries).

### From meter readings to EV charging sessions

Silver aggregates the charger’s 30-second readings into five-minute intervals.
At **23:35 on 3 February**, the power field is blank because the interval has
no usable reading. At **06:00 on 4 February**, the power field shows **0 W** because
the charger was idle. Both timestamps are local. See the
[Silver charger readings](silver/single_consumers/ev_charger/datasets/ev_charger_consumption_5min.csv).

Gold groups consecutive complete five-minute intervals that meet or exceed
the estimated activity threshold and exports sessions with at least **10 minutes**
of activity and at least **0.3 kWh** of energy. Each row in the
[Gold charging events table](gold/domain_tables/ev_charging/gold_ev_charging_events.csv)
represents one session and records its duration and energy. The start and end
timestamps label the first and last active five-minute intervals. The duration
includes every active interval, including those at both ends.

| Date       | Charging duration | Energy (kWh) |
|------------|------------------:|-------------:|
| 2025-02-03 |        30 minutes |          0.6 |
| 2025-02-04 |           6 hours |         28.8 |

### Assess a peak-shaving opportunity

The 15-minute interval ending at **23:30 on 3 February** had the highest
average grid import in the sample at **24 kW**. Site demand was **27.6 kW**,
with **3.6 kW** supplied by solar. See the
[Silver site readings](silver/main_consumption/datasets/main_consumption_15min.csv)
and the [Gold grid import peak table](gold/domain_tables/peak_analytics/gold_consumption_peak_classification_imported_power_kw_15min.csv).

The EV charger averaged **1.2 kW** during that interval. If charging could be
moved to a lower-demand interval and all other loads and solar output stayed
the same, average grid import during the peak interval would fall to
**22.8 kW**. The charger’s observed contribution is in the
[Gold device breakdown](gold/domain_tables/peak_analytics/gold_consumption_peak_classification_by_device_15min.csv).

---

## Reproduce the bundled outputs

After the [Python setup](../README.md#local-setup), run this from the repository
root.

```bash
.venv/bin/python tests/build_pipeline_fixture.py --bundled data_example --run
```

The command copies the pipeline and example inputs into `data_example_new/`
and runs Silver followed by Gold. Compare the generated files in
`data_example_new/data/silver/` and `data_example_new/data/gold/` with the
reference CSVs in this folder.

To use a different destination, supply a new folder name. The command
refuses an existing destination.

```bash
.venv/bin/python tests/build_pipeline_fixture.py my_example_run --bundled data_example --run
```
