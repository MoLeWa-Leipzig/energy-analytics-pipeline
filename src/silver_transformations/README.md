# Silver transformation overview

Silver turns raw energy exports into standardised time series for Gold.
Run the full layer from the repository root.

```bash
.venv/bin/python -m src.silver_transformations.main
```

[Silver main](main.py) runs solar first. Site consumption uses its five-minute
solar total. Device processing can run independently.

| Stage            | Run instructions and data                                       | Source notes                                                      |
|------------------|-----------------------------------------------------------------|-------------------------------------------------------------------|
| Solar plants     | [Solar guide](../../docs/pipelines/silver-solar.md)             | [Plant configuration and coverage](solar_plants/README.md)        |
| Site consumption | [Site guide](../../docs/pipelines/silver-main-consumption.md)   | [Grid import and export estimates](main_consumption/README.md)    |
| Single consumers | [Device guide](../../docs/pipelines/silver-single-consumers.md) | [Inventory, outages and logger fills](single_consumers/README.md) |

See the [table catalogue](../../docs/table-catalogue.md#silver-outputs) for output
locations and the [logging guide](../../docs/logging.md) for diagnostics.
