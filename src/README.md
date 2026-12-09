# Pipeline source

Silver turns raw exports from solar plants, the site meter and devices into
standardised time series. Gold reads those series and builds reporting tables.

| Area                   | Start here                                                                                                                         |
|------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| Silver transformations | [Entry point](silver_transformations/main.py) · [Stage guide](silver_transformations/README.md)                                    |
| Gold transformations   | [Entry point](gold_transformations/main.py) · [Table guide](gold_transformations/README.md)                                        |
| Table contracts        | [Silver contracts](data_contracts/silver) · [Gold contracts](data_contracts/gold/) · [Table catalogue](../docs/table-catalogue.md) |
| Data quality           | [Coverage and time-slot helpers](quality_metrics.py) · [Quality-field definitions](../docs/quality_fields.md)                      |
| Paths and logging      | [Data paths](project_paths.py) · [Console logging](pipeline_logging.py)                                                            |

The [synthetic walkthroughs](../data_example/README.md#pipeline-walkthroughs-using-the-bundled-data)
link each example to the code that produces it.
