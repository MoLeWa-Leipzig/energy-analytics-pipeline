# Single-consumer source notes

The default devices are the EV charger, heat pump and main compressor.
Compressor 2 belongs to a separate February 2026 daily-profile trial.
[Device settings](config.py) · [Run instructions](../../../docs/pipelines/silver-single-consumers.md)

## Inventory and cleaning

- [raw_inventory.py](raw_inventory.py) records completeness and consistency
  by source file.
- [io.py](io.py) loads device exports and optional logger readings.
- [cleaning.py](cleaning.py) can reconstruct a missing phase and records
  discrepancies between the reported total and the sum of the phases.

## Outages and fills

[resolution_outputs.py](resolution_outputs.py) builds a 30-second UTC grid
before aggregation. Interpolation fills short gaps within each device's
configured limit. Longer gaps and gaps at the edges stay missing.

Optional Emonio backfill uses exact 15-minute UTC matches and can propagate
accepted readings to the corresponding five-minute slots. The
[device guide](../../../docs/pipelines/silver-single-consumers.md#quality-notes)
specifies the fill limits and logger requirements.

[main.py](main.py) writes the Silver datasets with UTC and Berlin reporting
timestamps. See the [device contract](../../data_contracts/silver/single_consumers.py)
for output columns and the [quality fields](../../../docs/quality_fields.md)
for interval completeness and daily coverage.
