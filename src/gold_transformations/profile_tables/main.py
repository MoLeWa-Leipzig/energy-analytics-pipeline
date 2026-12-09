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

"""Run the gold profile-table generation pipeline."""

import logging

from src.gold_transformations.io import read_silver_device_input_views
from src.gold_transformations.profile_tables.profile_seasonal_hourly import (
    build_and_save_gold_profile_seasonal_hourly,
)
from src.gold_transformations.profile_tables.profile_shift_consumption import (
    build_and_save_gold_profile_shift_consumption,
)
from src.gold_transformations.profile_tables.standard_profiles import build_and_save_gold_standard_profile_tables
from src.pipeline_logging import configure_console_logging

logger = logging.getLogger('energy_pipeline.gold.profiles')


def build_gold_profile_tables() -> None:
    """Build and save the central gold profile tables."""
    logger.info('Building Gold profile tables')

    logger.debug('Reading 5-minute and 15-minute Silver device data including total consumption')
    df_silver_devices_5min, df_silver_devices_5min_15min = read_silver_device_input_views()

    build_and_save_gold_standard_profile_tables(df_silver_devices_5min_15min)
    build_and_save_gold_profile_seasonal_hourly(df_silver_devices_5min)
    build_and_save_gold_profile_shift_consumption(df_silver_devices_5min)

    logger.info('Finished Gold profile-table build')


if __name__ == '__main__':
    configure_console_logging()
    build_gold_profile_tables()
