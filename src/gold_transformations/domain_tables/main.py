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

"""Run the gold domain-table generation pipeline."""

import logging

from src.data_contracts.gold.base_tables import GOLD_BASE_TABLES_GROUP, GOLD_CONSUMPTION_DAILY_TABLE
from src.gold_transformations import io as gold_io
from src.gold_transformations.domain_tables.device_statistics.usage_patterns import (
    build_gold_device_statistics_tables,
)
from src.gold_transformations.domain_tables.ev_charging import build_gold_ev_charging_tables
from src.gold_transformations.domain_tables.heat_pump_pv_alignment import build_gold_heat_pump_pv_alignment_tables
from src.gold_transformations.domain_tables.peak_analytics.main import build_gold_peak_analytics_tables
from src.pipeline_logging import configure_console_logging, display_log_path

logger = logging.getLogger('energy_pipeline.gold.domain')


def _require_daily_consumption_table() -> None:
    """Require the daily base table before any domain output is written."""
    daily_consumption_path = gold_io.GOLD_ROOT / GOLD_BASE_TABLES_GROUP / f'{GOLD_CONSUMPTION_DAILY_TABLE}.csv'
    if not daily_consumption_path.is_file():
        raise FileNotFoundError(f'Expected Gold daily consumption file at {display_log_path(daily_consumption_path)}')


def build_gold_domain_tables() -> None:
    """Build and save all gold domain tables."""
    logger.info('Building Gold domain tables')

    _require_daily_consumption_table()
    build_gold_peak_analytics_tables()
    build_gold_ev_charging_tables()
    build_gold_heat_pump_pv_alignment_tables()
    build_gold_device_statistics_tables()

    logger.info('Finished Gold domain-table build')


if __name__ == '__main__':
    configure_console_logging()
    build_gold_domain_tables()
