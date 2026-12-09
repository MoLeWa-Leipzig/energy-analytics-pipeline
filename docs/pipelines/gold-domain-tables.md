# Gold Pipeline: Domain Tables

Produces reporting tables for site peaks, EV charging, heat-pump use during
solar generation and device utilisation. The
[example walkthrough](../../data_example/README.md#pipeline-walkthroughs-using-the-bundled-data)
shows how to trace charging sessions and peak contributions through to the CSVs.

## What it builds

Outputs go under `data/gold/domain_tables/`.

| Area                | Output                                                                                        |
|---------------------|-----------------------------------------------------------------------------------------------|
| Peak analytics      | Quarter-hour severity for site demand and grid import, with device and solar contributions    |
| EV charging         | One row per charging session with duration, energy, average power and solar alignment         |
| Heat pump and solar | Daily heat-pump energy during solar generation, outside it and when solar data is unknown     |
| Device statistics   | Daily power variability and utilisation, plus energy over the last 30 available daily records |

## Pipeline steps

1. Classify 15-minute average site load and grid import, then attach the
   available device and solar contributions.
2. Group consecutive active, complete charger intervals into EV sessions
   and match them to solar generation.
3. Match heat-pump readings to solar generation and summarise the daily split.
4. Calculate device activity and variability and build the rolling trend from
   Gold daily consumption.

## Entry point

Run from the repository root after [local setup](../../README.md#local-setup),
[Silver](../../README.md#run-order-for-local-measurements) and the
[Gold base stage](gold-base-tables.md). This stage reads the Silver outputs,
Gold daily consumption and the [holiday calendar](../../README.md#holiday-calendar).
The full Gold run builds the daily CSV first.

```bash
.venv/bin/python -m src.gold_transformations.domain_tables.main
```

## Reading the results

- **Peaks.** Partial quarter-hour averages can be classified and carry quality
  flags. Check the completeness of the site interval and individual contributions.
- **EV events.** An inactive, missing or incomplete interval splits a session.
  The duration includes every active five-minute interval in the session.
- **Heat pump and devices.** Check the coverage fields alongside solar
  alignment and utilisation rates.

The [table catalogue](../table-catalogue.md#gold-domain-tables) lists the files,
row grain and join keys. See the [domain contract](../../src/data_contracts/gold/domain_tables.py)
for columns and the [quality fields](../quality_fields.md) for flag definitions.
