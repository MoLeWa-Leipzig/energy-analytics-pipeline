# Energy Analytics Data Pipeline

This case study uses a Python pipeline to turn electricity readings into
analysis-ready reporting tables for a company site. It examines how the site
uses electricity, which devices contribute to demand peaks and when equipment
use overlaps with solar generation. It also estimates how much of the solar
generation is used on site or exported.

The inputs are readings from the site's grid meter, solar plants, an EV
charger, a heat pump and a compressor. Processing is split into two stages,
Silver and Gold, with separate pipelines for each main task.

Silver resamples individual equipment readings onto a 30-second UTC grid
before aggregating them into five-minute intervals. It converts grid readings
to five-minute intervals and matches them with solar generation. Silver tracks
incomplete inputs and coverage.

Gold produces daily energy balances, load profiles, device utilisation, peak
analysis, EV charging sessions and heat-pump use alongside solar generation.
It retains partial daily totals, flags low-coverage days and limits
comparisons to dates with adequate coverage for the site and all three devices.

The Gold data contracts define filenames and validate CSV column names and
order before writing, giving downstream Power BI models a stable interface.

The case-study data, reports and models contain confidential partner
information and are kept private. Use the
[bundled synthetic walkthrough](data_example/README.md) to trace the pipeline
from sample raw exports to reporting tables.

See the [documentation](docs/README.md) for more detail, or start with the
pipeline entry points and output catalogue.

[Silver entry point](src/silver_transformations/main.py) ·
[Gold entry point](src/gold_transformations/main.py) ·
[Output table catalogue](docs/table-catalogue.md)

#### Pipeline data layers

```text
data/bronze   raw source exports
data/silver   cleaned and standardised time-series datasets
data/gold     reporting and analysis tables
```

The [source guide](src/README.md) maps the Silver and Gold code, data contracts
and example outputs.

## First run with synthetic data

Start with the [bundled walkthrough](data_example/README.md) to explore the
site energy balance, EV charging sessions and peak demand in the example CSVs.

To regenerate the CSVs yourself, complete the [local setup](#local-setup) and
run this command from the repository root:

```bash
.venv/bin/python tests/build_pipeline_fixture.py --bundled data_example --run
```

Open `data_example_new/data/gold/base_tables/gold_consumption_daily.csv` to see
the daily energy balance. The
[reproduction guide](data_example/README.md#reproduce-the-bundled-outputs)
shows where to find the other outputs and how to choose a different folder.

## Local setup

The project requires Python 3.9 or later. Run these commands from the repository root.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
```

## Validation

See the [test guide](tests/README.md) for an end-to-end replay check and the full
regression suite. Both use synthetic inputs.

## Downstream Use

Gold outputs are the reporting boundary for Power BI. The [table catalogue](docs/table-catalogue.md)
lists filenames, grain, key columns and downstream uses. The
[pipeline guides](docs/README.md#pipeline-guides) describe how each dataset is
built. The [data contracts](src/data_contracts) define the column order.

## Run order for local measurements

Use this workflow to process your own site measurements. The bundled example
already supplies its inputs and configuration.

#### Configure inputs

To map the solar exports for a local run, copy the template and supply the
plant names from the source files and the display labels you want to use.
The [solar guide](docs/pipelines/silver-solar.md) lists the input layout
and configuration options.

```bash
cp -i src/silver_transformations/solar_plants/plant_config.env.example src/silver_transformations/solar_plants/plant_config.env
```

The pipeline reads and writes its data under `data/`.

#### Holiday calendar

For local measurements, save your site's calendar at the default path
`data/lookup/calendar_german_holidays.csv`. Use the
[bundled calendar CSV](data_example/lookup/calendar_german_holidays.csv) as a
template and update the dates for your site's holidays and closures. Keep
the `holidays` column header and enter one `MM/DD/YYYY` date per row.

To use a different filename, update `HOLIDAYS_PATH` in
[`src/project_paths.py`](src/project_paths.py) to match the CSV.

#### Run Silver and Gold

The local workflow expects the [case-study export formats](docs/README.md#pipeline-guides)
and uses Europe/Berlin reporting time. Silver uses the
[configured devices and UTC date window](src/silver_transformations/single_consumers/config.py)
for device processing. Gold uses the 2025 reporting year and the devices
listed in the [analysis scope](src/gold_transformations/README.md#inputs-and-shared-scope).
The [data contracts](src/data_contracts) define the output filenames and columns.

From the repository root, run Silver before Gold. The commands can overwrite
existing Silver and Gold outputs.
Check Silver for [skipped stages](docs/logging.md#run-outcomes-and-existing-files)
before starting Gold, because skipped stages can influence later outcomes.

```bash
.venv/bin/python -m src.silver_transformations.main
.venv/bin/python -m src.gold_transformations.main
```

Silver runs solar, site consumption and individual devices in that order.
Gold builds base tables, profiles and then domain tables.

German display labels are the default. Set `PIPELINE_OUTPUT_LANGUAGE=english`
for English labels and use the same setting in both stages.