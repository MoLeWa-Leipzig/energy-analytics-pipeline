# Main-consumption source notes

The project partner did not have access to timestamped grid export or total
site consumption readings. The pipeline combines measured grid import and
solar generation to estimate both, along with the solar energy used on site.
For commands, input paths, output files and reports, see the
[site guide](../../../docs/pipelines/silver-main-consumption.md).

## How the estimates work

- Vattenfall provides average power over the 15 minutes before each timestamp.
  The pipeline splits that interval into three five-minute rows, each with the
  same power and one third of the original energy. It records this fixed split
  with `has_interpolated_input = False`.
- With positive grid import, the calculation assumes zero simultaneous
  export. Total energy is grid import plus solar generation, and all matched
  solar generation counts as self-consumed.
- At zero import, a profile from comparable positive-import intervals
  estimates consumption. Solar generation above that estimate counts as
  export. [Profile calculation](solar_enrichment.py)
- After enrichment, the main `energy_kwh` and `power_kw` fields represent
  estimated total consumption. At coarser resolutions, energy is summed and
  power is averaged. The [quality-field contract](../../../docs/quality_fields.md)
  explains daily coverage flags and how the combined outputs represent unknown values.

## Where to find the code

- [main.py](main.py) checks the references, loads the source and runs the
  resolution builder.
- [io.py](io.py) reads the workbooks, derives interval energy and reports
  calendar coverage.
- [resolution_outputs.py](resolution_outputs.py) expands the source intervals,
  applies enrichment and assembles the resolution files. Column lists are in
  the [Silver site contract](../../data_contracts/silver/main_consumption.py).
