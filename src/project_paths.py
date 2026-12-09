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

"""Central filesystem paths for the local energy data pipeline."""

from pathlib import Path

from src.data_contracts.silver.common import (
    DATASETS_DIR_NAME,
    LONG_FORMAT_DIR_NAME,
    SILVER_5MIN_RESOLUTION,
    WIDE_FORMAT_DIR_NAME,
)
from src.data_contracts.silver.solar import (
    total_solar_wide_filename,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = PROJECT_ROOT / 'data'
BRONZE_DIR = DATA_DIR / 'bronze'
SILVER_DIR = DATA_DIR / 'silver'
GOLD_DIR = DATA_DIR / 'gold'
LOOKUP_DIR = DATA_DIR / 'lookup'

MAIN_CONSUMPTION_BRONZE_RAW_DIR = BRONZE_DIR / 'main_consumption' / 'raw'
MAIN_CONSUMPTION_BRONZE_STAGED_DIR = BRONZE_DIR / 'main_consumption' / 'staged'
MAIN_CONSUMPTION_SILVER_DIR = SILVER_DIR / 'main_consumption'
MAIN_CONSUMPTION_SILVER_DATASETS_DIR = MAIN_CONSUMPTION_SILVER_DIR / DATASETS_DIR_NAME

SINGLE_CONSUMERS_BRONZE_DIR = BRONZE_DIR / 'single_consumers'
SINGLE_CONSUMERS_SILVER_DIR = SILVER_DIR / 'single_consumers'

SOLAR_PLANTS_BRONZE_RAW_DIR = BRONZE_DIR / 'solar_plants'
SOLAR_PLANTS_SILVER_DIR = SILVER_DIR / 'solar_plants'
SOLAR_TOTAL_SILVER_DATASETS_DIR = SOLAR_PLANTS_SILVER_DIR / 'total' / DATASETS_DIR_NAME
SOLAR_TOTAL_WIDE_DIR = SOLAR_TOTAL_SILVER_DATASETS_DIR / WIDE_FORMAT_DIR_NAME
SOLAR_TOTAL_LONG_DIR = SOLAR_TOTAL_SILVER_DATASETS_DIR / LONG_FORMAT_DIR_NAME
SOLAR_TOTAL_5MIN_PATH = SOLAR_TOTAL_WIDE_DIR / total_solar_wide_filename(SILVER_5MIN_RESOLUTION)

HOLIDAYS_PATH = LOOKUP_DIR / 'calendar_german_holidays.csv'
GOLD_PEAK_ANALYTICS_DIR = GOLD_DIR / 'domain_tables' / 'peak_analytics'
