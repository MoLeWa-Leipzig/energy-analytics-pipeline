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

"""Run the gold table generation pipeline.

This module orchestrates the creation of all gold-layer output tables by calling
specialised table builders in a fixed execution order.
"""

import logging

from src.gold_transformations.base_tables.main import build_gold_base_tables
from src.gold_transformations.domain_tables.main import build_gold_domain_tables
from src.gold_transformations.profile_tables.main import build_gold_profile_tables
from src.pipeline_logging import configure_console_logging, display_log_path
from src.project_paths import SOLAR_TOTAL_5MIN_PATH

logger = logging.getLogger('energy_pipeline.gold')


def _require_solar_reference_file() -> None:
    """Require the Silver Solar reference before any Gold stage writes."""
    if not SOLAR_TOTAL_5MIN_PATH.is_file():
        raise FileNotFoundError(f'Expected Silver Solar reference file at {display_log_path(SOLAR_TOTAL_5MIN_PATH)}')


def run_gold_pipeline() -> None:
    """Run all gold table generation steps in execution order."""
    _require_solar_reference_file()
    logger.info('Starting Gold pipeline')

    build_gold_base_tables()

    build_gold_profile_tables()

    build_gold_domain_tables()

    logger.info('Finished Gold pipeline')


if __name__ == '__main__':
    configure_console_logging()
    run_gold_pipeline()
