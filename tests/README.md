# Tests

The tests use synthetic data to check energy calculations, data quality, CSV
schemas and pipeline failure handling.

## Run the replay check

After [local setup](../README.md#local-setup), run this command from the
repository root:

```bash
.venv/bin/python tests/run_isolated.py discover -s tests -b -v -k silver_to_gold_replay
```

The test runs Silver and Gold twice and checks the CSV schemas, energy totals
and whether both runs produce identical tables. It removes the temporary
outputs when it finishes.

## Run the suite

Follow the [project setup](../README.md#local-setup) and run from the repository root.

```bash
.venv/bin/python tests/run_isolated.py
```

## Select a language or module

The suite uses German labels by default. Use the first command for English
labels or the second to run the pipeline regression module alone.

```bash
PIPELINE_OUTPUT_LANGUAGE=english .venv/bin/python tests/run_isolated.py
.venv/bin/python tests/run_isolated.py discover -s tests -p test_pipeline_regression.py -b -v
```

See the [example data guide](../data_example/README.md) to reproduce the bundled
example and check its energy balances.
