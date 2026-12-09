# Copyright 2026 Universität Leipzig
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Main entry point for the Vattenfall consumption preprocessing pipeline.

This pipeline loads raw Vattenfall consumption exports, checks calendar coverage,
saves the unified 15-minute source dataset, derives additional resolution outputs,
and combines written silver datasets for downstream analysis.
"""

import logging
from pathlib import Path
from typing import Optional, Union

import pandas as pd

from src.data_contracts.silver.common import DATASETS_DIR_NAME, RAW_INVENTORY_DIR_NAME
from src.data_contracts.silver.main_consumption import MAIN_CONSUMPTION_RAW_15MIN_FILE
from src.pipeline_logging import configure_console_logging, display_log_path
from src.project_paths import (
    HOLIDAYS_PATH,
    MAIN_CONSUMPTION_BRONZE_RAW_DIR,
    MAIN_CONSUMPTION_SILVER_DIR,
    SOLAR_TOTAL_5MIN_PATH,
)
from src.silver_transformations.main_consumption.io import (
    load_vattenfall_data,
    print_missing_days,
    read_holiday_dates,
    require_site_input_file,
)
from src.silver_transformations.main_consumption.resolution_outputs import (
    build_main_consumption_resolution_outputs,
    combine_main_consumption_resolutions,
)

logger = logging.getLogger('energy_pipeline.site')


def _require_site_reference_files(
    solar_5min_csv: Optional[Union[str, Path]],
    holidays_csv: Optional[Union[str, Path]],
) -> None:
    """Check the references required when Solar enrichment is enabled."""
    if solar_5min_csv is not None:
        require_site_input_file(solar_5min_csv, 'Solar 5-minute reference')
        read_holiday_dates(holidays_csv or HOLIDAYS_PATH)


def _log_site_start(input_dir: Path, output_dir: Path) -> None:
    """Describe the run and its destinations without creating them."""
    logger.info('Starting Vattenfall preprocessing pipeline')
    logger.debug(f'Input directory: {display_log_path(input_dir)}')
    logger.debug(f'Output directory: {display_log_path(output_dir)}')
    logger.debug(f'Staged output directory: {display_log_path(input_dir.parent / "staged")}')
    logger.debug(f'Dataset output directory: {display_log_path(output_dir / DATASETS_DIR_NAME)}')
    logger.info('Loading raw Vattenfall input data')


def _log_site_skip(output_dir: Path) -> None:
    """Explain why this run leaves existing results untouched."""
    logger.warning(
        'No site tables produced: no source rows with valid timestamps. Inspect inputs; '
        'existing outputs are unchanged: %s',
        display_log_path(output_dir),
    )


def _write_site_source_and_coverage(source_15min: pd.DataFrame, input_dir: Path, output_dir: Path) -> None:
    """Prepare output folders, report source coverage and save the staged source snapshot."""
    staged_dir = input_dir.parent / 'staged'
    staged_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / DATASETS_DIR_NAME).mkdir(parents=True, exist_ok=True)

    logger.info('Checking source coverage for missing calendar days')
    print_missing_days(
        source_15min,
        ts_col='timestamp',
        report_path=output_dir / RAW_INVENTORY_DIR_NAME / 'main_consumption_calendar_coverage.txt',
    )
    source_snapshot = staged_dir / MAIN_CONSUMPTION_RAW_15MIN_FILE
    source_15min.to_csv(source_snapshot, index=False)
    logger.debug(f'Saved raw 15-minute consumption dataset to: {display_log_path(source_snapshot)}')


def _write_site_resolution_tables(
    source_15min: pd.DataFrame,
    output_dir: Path,
    solar_5min_csv: Optional[Union[str, Path]],
    holidays_csv: Optional[Union[str, Path]],
) -> None:
    """Write the derived resolutions and their combined table, then report completion."""
    datasets_dir = output_dir / DATASETS_DIR_NAME
    logger.info('Generating derived resolution outputs')
    build_main_consumption_resolution_outputs(
        source_15min,
        datasets_dir,
        holidays_csv,
        solar_5min_csv,
        profile_report_path=output_dir / RAW_INVENTORY_DIR_NAME / 'main_consumption_solar_profile.txt',
    )
    logger.info('Combining written silver datasets')
    combine_main_consumption_resolutions(datasets_dir)
    logger.info('Outputs written to: %s', display_log_path(output_dir))


def run_main_consumption_pipeline(
    input_dir: Union[str, Path],
    output_dir: Union[str, Path],
    solar_5min_csv: Optional[Union[str, Path]],
    holidays_csv: Optional[Union[str, Path]],
) -> None:
    """Run the end-to-end Vattenfall preprocessing pipeline.

    Parameters
    ----------
    input_dir:
        Directory containing raw Vattenfall source files.
    output_dir:
        Directory where pipeline outputs should be written.
    solar_5min_csv:
        Path to the 5-minute solar reference dataset, or None to skip enrichment.
    holidays_csv:
        Holiday lookup path, or None to use the configured calendar during enrichment.
    """
    _require_site_reference_files(solar_5min_csv, holidays_csv)
    input_dir = Path(input_dir)
    output_dir = Path(output_dir)
    _log_site_start(input_dir, output_dir)

    source_15min = load_vattenfall_data(str(input_dir))
    if source_15min.empty:
        _log_site_skip(output_dir)
        return

    _write_site_source_and_coverage(source_15min, input_dir, output_dir)
    _write_site_resolution_tables(source_15min, output_dir, solar_5min_csv, holidays_csv)


if __name__ == '__main__':
    configure_console_logging()
    run_main_consumption_pipeline(
        input_dir=MAIN_CONSUMPTION_BRONZE_RAW_DIR,
        output_dir=MAIN_CONSUMPTION_SILVER_DIR,
        solar_5min_csv=SOLAR_TOTAL_5MIN_PATH,
        holidays_csv=HOLIDAYS_PATH,
    )
