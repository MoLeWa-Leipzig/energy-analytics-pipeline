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

"""Data contracts for silver solar artifacts."""

# Filename prefix for total solar output in wide time-by-plant shape.
TOTAL_SOLAR_WIDE_FILE_PREFIX = 'solar_total_wide'

# Filename prefix for total solar output in normalized long shape.
TOTAL_SOLAR_LONG_FILE_PREFIX = 'solar_total_long'


def plant_solar_filename(plant_id: str, resolution_label: str) -> str:
    """Build a per-plant solar dataset filename."""
    return f'{plant_id}_solar_{resolution_label}.csv'


def total_solar_wide_filename(resolution_label: str) -> str:
    """Build a wide-format total solar dataset filename."""
    return f'{TOTAL_SOLAR_WIDE_FILE_PREFIX}_{resolution_label}.csv'


def total_solar_long_filename(resolution_label: str) -> str:
    """Build a long-format total solar dataset filename."""
    return f'{TOTAL_SOLAR_LONG_FILE_PREFIX}_{resolution_label}.csv'


# Minimal columns the gold layer requires from silver solar exports.
SILVER_SOLAR_GOLD_INPUT_COLUMNS = [
    'time_local',
    'power_w',
    'power_kw',
    'energy_wh',
    'energy_kwh',
]
