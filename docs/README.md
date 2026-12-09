# Documentation

- [Setup and run order](../README.md#first-run-with-synthetic-data)
- [Case study and Power BI charts](case-study.md)
- [Synthetic walkthroughs](../data_example/README.md#pipeline-walkthroughs-using-the-bundled-data)
- [Output tables and join keys](table-catalogue.md)
- [Coverage, gaps and interpolation](quality_fields.md)
- [Logs and diagnostics](logging.md)
- [Tests](../tests/README.md)

## Pipeline guides

- Silver: [Solar plants](pipelines/silver-solar.md) | [Site consumption](pipelines/silver-main-consumption.md) | [Single consumers](pipelines/silver-single-consumers.md)
- Gold: [Base tables](pipelines/gold-base-tables.md) | [Profile tables](pipelines/gold-profile-tables.md) | [Domain tables](pipelines/gold-domain-tables.md)

## Implemented contracts

The [Silver contracts](../src/data_contracts/silver/) define filenames and
shared output columns. The [Gold contracts](../src/data_contracts/gold)
define the CSV schemas used by downstream Power BI models.
