# Solar plant source notes

See the [solar guide](../../../docs/pipelines/silver-solar.md) for the command,
input layout, output paths and rejection messages. The
[table catalogue](../../../docs/table-catalogue.md#silver-outputs) describes how
downstream readers use the wide and long outputs.

## Plant settings and code

[plant_config.py](plant_config.py) loads settings when processing starts.
The [configuration template](plant_config.env.example) shows how to set a
plant ID, match its vendor export label and name it in reports.

To run the solar stage from Python, pass the raw input directory and the Silver
output directory to [`run_solar_pipeline`](main.py). It calls the modules below
in order.

| Module                                           | Responsibility                                                                    |
|--------------------------------------------------|-----------------------------------------------------------------------------------|
| [io.py](io.py)                                   | Read and clean vendor exports, keeping the last usable reading for each timestamp |
| [per_plant_datasets.py](per_plant_datasets.py)   | Build five-minute series and coarser per-plant outputs                            |
| [total_wide_datasets.py](total_wide_datasets.py) | Combine the per-plant files and aggregate the wide totals                         |
| [total_long_datasets.py](total_long_datasets.py) | Convert wide totals to one row per timestamp and plant                            |

## Energy, power and coverage

- Coarser outputs sum available energy and average available power.
- The five-minute solar total requires readings from every configured plant.
  A measured zero is valid. A missing plant leaves the total unknown.
- `has_incomplete_input` flags partial periods and `pv_coverage_ratio` shows
  the share of scheduled slots covered. Wide outputs include these fields for
  each plant and the combined total. [Coverage rules](../../../docs/quality_fields.md#calculation-and-policy-boundaries)
