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

---

## Trace the bundled examples

| Walkthrough                                                                                   | Code                                                                                                                                                                                       |
|-----------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [Site energy balance](../data_example/README.md#check-the-energy-balance)                     | [Grid and solar alignment](silver_transformations/main_consumption/solar_enrichment.py) · [Daily consumption](gold_transformations/base_tables/consumption_daily.py)                       |
| [EV charging sessions](../data_example/README.md#from-meter-readings-to-ev-charging-sessions) | [Session detection](gold_transformations/domain_tables/ev_charging.py)                                                                                                                     |
| [Peak-shaving opportunity](../data_example/README.md#assess-a-peak-shaving-opportunity)       | [Peak classification](gold_transformations/domain_tables/peak_analytics/peak_classification_tables.py) · [Device contributions](gold_transformations/domain_tables/peak_analytics/main.py) |
