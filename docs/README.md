# Documentation Overview

These guides cover the path from raw energy exports to Silver time series and
Gold reporting tables.

## Where to start

- [Project README](../README.md) for setup and execution order.
- [Bundled walkthrough](../data_example/README.md#pipeline-walkthroughs-using-the-bundled-data)
  for examples of site energy balance, EV charging and peak shaving.
- [Table catalogue](table-catalogue.md) for output files and what each row represents.
- [Quality-field contract](quality_fields.md) for how the pipeline handles missing inputs, coverage and interpolation.
- [Logging guide](logging.md) for what the logs show and how to interpret them.
- [Test guide](../tests/README.md) for running tests with synthetic data.

## Pipeline guides

- Silver: [Solar plants](pipelines/silver-solar.md) | [Site consumption](pipelines/silver-main-consumption.md) | [Single consumers](pipelines/silver-single-consumers.md)
- Gold: [Base tables](pipelines/gold-base-tables.md) | [Profile tables](pipelines/gold-profile-tables.md) | [Domain tables](pipelines/gold-domain-tables.md)

## Implemented contracts

The [Silver contracts](../src/data_contracts/silver/) define filenames and
shared output columns. The [Gold contracts](../src/data_contracts/gold)
define the CSV schemas used by downstream Power BI models.
