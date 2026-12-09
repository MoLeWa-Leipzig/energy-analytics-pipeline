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

"""Run all silver transformation pipelines in dependency order."""

import logging

from src.pipeline_logging import configure_console_logging
from src.project_paths import (
    HOLIDAYS_PATH,
    MAIN_CONSUMPTION_BRONZE_RAW_DIR,
    MAIN_CONSUMPTION_SILVER_DIR,
    SINGLE_CONSUMERS_BRONZE_DIR,
    SINGLE_CONSUMERS_SILVER_DIR,
    SOLAR_PLANTS_BRONZE_RAW_DIR,
    SOLAR_PLANTS_SILVER_DIR,
    SOLAR_TOTAL_5MIN_PATH,
)
from src.silver_transformations.main_consumption.io import read_holiday_dates
from src.silver_transformations.main_consumption.main import run_main_consumption_pipeline
from src.silver_transformations.single_consumers.io import require_device_date_settings, require_device_fill_thresholds
from src.silver_transformations.single_consumers.main import run_single_consumers_pipeline
from src.silver_transformations.solar_plants.main import run_solar_pipeline

logger = logging.getLogger('energy_pipeline.silver')


def run_all_silver_pipelines() -> None:
    """Run solar, main-consumption, and single-consumer silver pipelines."""
    read_holiday_dates(HOLIDAYS_PATH)
    require_device_date_settings()
    require_device_fill_thresholds()
    logger.info('Starting all silver transformation pipelines')

    run_solar_pipeline(
        raw_input_dir=str(SOLAR_PLANTS_BRONZE_RAW_DIR),
        silver_output_dir=str(SOLAR_PLANTS_SILVER_DIR),
    )
    run_main_consumption_pipeline(
        input_dir=MAIN_CONSUMPTION_BRONZE_RAW_DIR,
        output_dir=MAIN_CONSUMPTION_SILVER_DIR,
        solar_5min_csv=SOLAR_TOTAL_5MIN_PATH,
        holidays_csv=HOLIDAYS_PATH,
    )
    run_single_consumers_pipeline(
        bronze_base_dir=str(SINGLE_CONSUMERS_BRONZE_DIR),
        silver_base_dir=str(SINGLE_CONSUMERS_SILVER_DIR),
    )


def main() -> None:
    """Run the full silver layer."""
    run_all_silver_pipelines()


if __name__ == '__main__':
    configure_console_logging()
    main()
