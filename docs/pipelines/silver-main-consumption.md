# Silver Pipeline: Main Consumption

Produces site energy-flow tables with measured grid import and estimates of
total consumption, solar export and on-site solar use. Gold reads the
five-minute table for consumption totals and peak analysis.
[Example site output](../../data_example/silver/main_consumption/datasets/main_consumption_5min.csv)

## What it builds

Outputs go under `data/silver/main_consumption/datasets/` as
`main_consumption_<resolution>.csv` and `main_consumption_all_resolutions.csv`.
The run also writes a staged copy of the 15-minute grid readings and reports
on missing dates and the solar-based consumption profile.
[Output catalogue](../table-catalogue.md#silver-outputs)

## Pipeline steps

1. Read the 15-minute grid import workbooks and standardise timestamps and power.
2. Split each quarter-hour into three five-minute intervals. Assign the same
   power and one third of the measured energy to each interval, then match
   the intervals to solar generation.
3. Estimate the energy flows. During grid import, treat matching solar
   generation as used on site. At zero import, use the consumption profile
   to split solar generation between on-site use and export.
4. Write the interval and coarser tables with coverage flags.

## Entry point

Run [Silver Solar](silver-solar.md) first to produce the five-minute wide total.
From the repository root, after [local setup](../../README.md#local-setup), run:

```bash
.venv/bin/python -m src.silver_transformations.main_consumption.main
```

The site input is the Vattenfall-style `.xlsx` export under
`data/bronze/main_consumption/raw/`. Headers start after eight preamble rows
and identify date, time and kW using `Datum`, `Zeit`, `Leistung` and `kW`.
The standard command also uses the [holiday calendar](../../README.md#holiday-calendar).

See the [estimation code](../../src/silver_transformations/main_consumption/solar_enrichment.py)
for the profile calculation and the [site contract](../../src/data_contracts/silver/main_consumption.py)
for columns. Check [Silver run outcomes](../logging.md#run-outcomes-and-existing-files)
before using these outputs in Gold.
