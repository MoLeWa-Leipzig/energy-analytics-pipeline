# Pipeline logging

The default INFO log shows stages, row counts and saved paths. Warnings flag
issues such as rejected inputs or skipped stages. Set `PIPELINE_LOG_LEVEL=DEBUG`
for individual reads and processing details.

## Run outcomes and existing files

Run [Silver before Gold](../README.md#run-order-for-local-measurements) with one
writer per output directory. Check the Silver summaries for solar, site and
device outputs before starting Gold. A successful exit can include a skipped
stage. Skipped or interrupted stages can leave earlier files in place, and
Gold reads the files at its configured paths.

## Where to look

- **Solar.** Check the per-plant day-count CSVs for sparse readings.
- **Site.** Check the calendar coverage and solar profile reports in
  `data/silver/main_consumption/raw_inventory/`.
- **Devices.** Check `<device>_analysis.txt` in each device's `raw_inventory/`
  for gaps, phase issues and fills.
- **Gold.** Open the saved CSVs for row-level results and quality fields.
  See the [table catalogue](table-catalogue.md) for paths.
