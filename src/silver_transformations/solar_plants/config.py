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

"""Shared solar pipeline configuration values."""

# Re-export contract names here for existing solar pipeline consumers.
from src.data_contracts.silver.common import DATASETS_DIR_NAME as DATASETS_DIR_NAME
from src.data_contracts.silver.common import LONG_FORMAT_DIR_NAME as LONG_FORMAT_DIR_NAME
from src.data_contracts.silver.common import RAW_INVENTORY_DIR_NAME as RAW_INVENTORY_DIR_NAME
from src.data_contracts.silver.common import (
    SILVER_AGGREGATED_RESOLUTIONS,
    SILVER_TOTAL_RESOLUTION_LABELS,
)
from src.data_contracts.silver.common import WIDE_FORMAT_DIR_NAME as WIDE_FORMAT_DIR_NAME
from src.data_contracts.silver.solar import TOTAL_SOLAR_LONG_FILE_PREFIX as TOTAL_SOLAR_LONG_FILE_PREFIX
from src.data_contracts.silver.solar import TOTAL_SOLAR_WIDE_FILE_PREFIX as TOTAL_SOLAR_WIDE_FILE_PREFIX
from src.data_contracts.silver.solar import plant_solar_filename as plant_solar_filename
from src.data_contracts.silver.solar import total_solar_long_filename as total_solar_long_filename
from src.data_contracts.silver.solar import total_solar_wide_filename as total_solar_wide_filename

ENERGY_RESOLUTIONS = SILVER_AGGREGATED_RESOLUTIONS
TOTAL_SOLAR_RESOLUTION_LABELS = SILVER_TOTAL_RESOLUTION_LABELS
