# Silver Pipeline: Single Consumers

Produces five-minute and 15-minute power and energy series for the EV
charger, heat pump and main compressor. Gold uses them for daily totals,
load profiles and device-specific analysis.
[Example device output](../../data_example/silver/single_consumers/ev_charger/datasets/ev_charger_consumption_5min.csv)

## What it builds

The final CSVs are saved at
`data/silver/single_consumers/<device>/datasets/<device>_consumption_<resolution>.csv`.
Each file contains the device's timestamped measurements, power, energy and
quality flags. The device's `raw_inventory/` folder holds an analysis report
covering phase issues, outages and gaps that were filled.
[Output catalogue](../table-catalogue.md#silver-outputs)

## Pipeline steps

1. Inventory the device exports and clean the phase readings. Reconstruct
   phase C from the total when the export lacks a phase C column.
2. Average readings in right-closed 30-second UTC intervals labelled by their
   end time. In Berlin local time, a reading at midnight closes the previous
   day. A reading at 00:00:10 falls in the interval ending at 00:00:30.
   Energy calculations assume the average power applies to the preceding
   30 seconds.
   Fill short gaps within the device's configured limit and leave longer
   outages as missing data.
3. Aggregate to five and fifteen minutes. Apply optional logger backfill
   at exact 15-minute UTC timestamps and carry accepted fills to the matching
   five-minute intervals.

## Entry point

Run from the repository root after [local setup](../../README.md#local-setup).

```bash
.venv/bin/python -m src.silver_transformations.single_consumers.main
```

Read the [device configuration](../../src/silver_transformations/single_consumers/config.py)
for the device list, UTC date window and fill limits.

| Input           | Location and format                                                                                                                                                                               |
|-----------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Device exports  | `data/bronze/single_consumers/<device>/platform_data/`. CSV or CSV.GZ with UTC `time` and watt columns `root.egy_watt`, `root.egy_watt_a` and `root.egy_watt_b`.                                  |
| Emonio backfill | Optional CSVs in the device's `emonio_data/` folder. Use Unix seconds in `timestamp` and watts in `watt_a`, `watt_b` and `watt_c`. Use semicolons as delimiters and commas as decimal separators. |

## Quality notes

Gap filling uses the 30-second, 60-second or 90-second limit configured for
the device. Emonio input must represent 15-minute average power and align with
UTC quarter-hours. Check the [completion summary](../logging.md#run-outcomes-and-existing-files)
for skipped devices before using the outputs.

See the [device contract](../../src/data_contracts/silver/single_consumers.py)
for the schema and the [quality fields](../quality_fields.md)
for interval and daily coverage.
