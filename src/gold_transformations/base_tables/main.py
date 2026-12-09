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

"""Run the core gold base-table generation pipeline.

This module orchestrates the creation of the central gold-layer base tables by
calling the specialised builders from the split base-table modules.
"""

import logging

from src.gold_transformations.base_tables.consumption_daily import build_and_save_gold_consumption_daily
from src.gold_transformations.base_tables.plain_consumption import build_and_save_gold_plain_device_consumption
from src.gold_transformations.io import read_silver_device_input_views
from src.pipeline_logging import configure_console_logging

logger = logging.getLogger('energy_pipeline.gold.base')


def build_gold_base_tables() -> None:
    """Build and save the central gold base tables."""
    logger.info('Building Gold base tables')

    logger.debug('Reading 5-minute and 15-minute Silver device data including total consumption')
    df_silver_devices_5min, df_silver_devices_5min_15min = read_silver_device_input_views()

    build_and_save_gold_consumption_daily(df_silver_devices_5min)
    build_and_save_gold_plain_device_consumption(df_silver_devices_5min_15min)

    logger.info('Finished Gold base-table build')


if __name__ == '__main__':
    configure_console_logging()
    build_gold_base_tables()
