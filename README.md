# Energy Analytics Data Pipeline

This case study uses a Python pipeline to turn electricity readings into
analysis-ready reporting tables for an industrial site. It examines how the site
uses electricity, which devices contribute to demand peaks and when equipment
use overlaps with solar generation. It also estimates how much solar energy
the site uses and how much it exports.

The pipeline combines readings from the grid meter, two solar
installations, a compressor, a heat pump and an EV charger. It processes
these readings in two stages.

- **Silver** cleans the readings, aligns them in time and flags gaps. It
  combines grid imports with solar generation to estimate total site demand.
- **Gold** produces CSV tables for Power BI, including daily consumption,
  load profiles and peak classifications. It also identifies dates with enough
  data to compare the site and all three devices.

See the [documentation](docs/README.md) for more detail, or start with the
pipeline entry points and output catalogue.

[Silver entry point](src/silver_transformations/main.py) ·
[Gold entry point](src/gold_transformations/main.py) ·
[Output table catalogue](docs/table-catalogue.md)

The [Power BI examples](docs/case-study.md) show how estimated site demand
compares with grid imports throughout the day, how electricity use varies
by device and when grid imports peak.

The original measurements and Power BI model remain confidential. You can
[follow the calculations using synthetic data](data_example/README.md)
or [run the pipeline locally](#first-run-with-synthetic-data).

## From meter readings to reporting tables

The study used exports from the solar manufacturer and grid operator after
gaps in inverter readings and problems with pulse counting made direct
monitoring unreliable. The compressor, heat pump and EV charger each had
different periods of usable data.

**Silver** aligns 15-minute grid imports with five-minute solar generation.
The [energy balance calculation](src/silver_transformations/main_consumption/README.md#how-the-estimates-work)
estimates site demand. The [first Power BI example](docs/case-study.md#estimating-site-demand)
compares this estimate with grid imports throughout the day. Silver processes
equipment readings separately on a 30-second UTC grid and tracks gaps as it
aggregates them.

![Silver aligns solar and grid readings to estimate the site energy balance. Sub-metered devices follow a separate path.](docs/images/silver-pipeline.png)

**Gold** produces daily energy balances and load profiles. It also reports
on device utilisation, demand peaks, EV charging sessions and the overlap
between heat pump use and solar generation. It retains partial daily totals, flags
low-coverage days and limits device comparisons to dates with adequate
coverage for the site and all three devices.

![Gold builds base, profile and domain tables from Silver. Each analysis applies its own data quality rules.](docs/images/gold-pipeline.png)

The Power BI examples use Silver data for the daily load profiles and Gold
tables for device comparisons and grid import peaks. Gold checks CSV column
names and order before writing.

```text
data/bronze   raw source exports
data/silver   cleaned and standardised time-series datasets
data/gold     reporting and analysis tables
```

The [source guide](src/README.md) maps the pipeline modules and CSV contracts.

## First run with synthetic data

Start with the [bundled walkthrough](data_example/README.md) to explore the
site energy balance, EV charging sessions and peak demand in the example CSVs.

### Local setup

Use Python 3.9 or later. Run these commands from the repository root to
install the dependencies.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
```

Then regenerate the example in a new `data_example_new/` directory.

```bash
.venv/bin/python tests/build_pipeline_fixture.py --bundled data_example --run
```

Open `data_example_new/data/gold/base_tables/gold_consumption_daily.csv`.
The site total for 4 February should be **291.6 kWh**. The [test guide](tests/README.md)
covers the replay check and regression suite.

## Run order for local measurements

Use this workflow to process your own site measurements. The bundled example
already supplies its inputs and configuration.

### Configure inputs

Copy the [solar configuration](docs/pipelines/silver-solar.md) template
and set the plant names and display labels.

```bash
cp -i src/silver_transformations/solar_plants/plant_config.env.example src/silver_transformations/solar_plants/plant_config.env
```

The pipeline reads and writes its data under `data/`.

### Holiday calendar

Save the site's holidays and closures in `data/lookup/calendar_german_holidays.csv`.
Follow the [example calendar](data_example/lookup/calendar_german_holidays.csv)
with a `holidays` header and one `MM/DD/YYYY` date per row.

To use a different filename, update `HOLIDAYS_PATH` in
[`src/project_paths.py`](src/project_paths.py) to match the CSV.

### Run Silver and Gold

Reporting uses Europe/Berlin time. Check the
[Silver device settings and UTC date window](src/silver_transformations/single_consumers/config.py)
and the [Gold analysis scope](src/gold_transformations/README.md#inputs-and-shared-scope),
which covers 2025. Labels default to German. For English labels, set
`PIPELINE_OUTPUT_LANGUAGE=english` for both stages.

Run Silver first and check for [skipped stages](docs/logging.md#run-outcomes-and-existing-files)
before running Gold. Both commands can overwrite existing outputs.

```bash
.venv/bin/python -m src.silver_transformations.main
.venv/bin/python -m src.gold_transformations.main
```

Silver processes solar generation, site consumption and individual devices
in that order. Gold builds the base, profile and domain tables in sequence.
