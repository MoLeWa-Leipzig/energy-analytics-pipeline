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

"""Data contracts for silver main-consumption artifacts."""

# Filename prefix for per-resolution main-consumption silver exports.
MAIN_CONSUMPTION_FILE_PREFIX = 'main_consumption'

# Stable filename for the raw 15-minute main-consumption import.
MAIN_CONSUMPTION_RAW_15MIN_FILE = 'main_consumption_raw_15min.csv'

# Stable filename for the combined all-resolution main-consumption export.
MAIN_CONSUMPTION_ALL_RESOLUTIONS_FILE = 'main_consumption_all_resolutions.csv'

# Required output columns after main consumption and solar values are combined.
MAIN_CONSUMPTION_COMBINED_COLUMNS = [
    'time_local',
    'time_utc',
    'energy_kwh',
    'power_kw',
    'resolution',
    'total_consumption_kwh',
    'total_consumption_power_kw',
    'imported_energy_kwh',
    'imported_power_kw',
    'solar_energy_kwh',
    'solar_power_kw',
    'exported_energy_kwh',
    'exported_power_kw',
    'self_consumed_solar_kwh',
    'has_interpolated_input',
    'is_low_coverage_day',
    'contains_low_coverage_day',
]

# Required intermediate columns while merging total consumption with solar production.
MAIN_CONSUMPTION_SOLAR_MERGE_COLUMNS = [
    'timestamp',
    'energy_kwh',
    'energy_wh',
    'power_kw',
    'total_consumption_kwh',
    'total_consumption_power_kw',
    'imported_energy_kwh',
    'imported_energy_wh',
    'imported_power_kw',
    'solar_energy_kwh',
    'solar_power_kw',
    'exported_energy_kwh',
    'exported_power_kw',
    'self_consumed_solar_kwh',
    'export_mode',
    'has_interpolated_input',
    'is_low_coverage_day',
]

# Minimal columns the gold layer requires from main-consumption silver exports.
MAIN_CONSUMPTION_GOLD_INPUT_COLUMNS = [
    'time_local',
    'energy_kwh',
    'power_kw',
    'has_interpolated_input',
    'is_low_coverage_day',
]


def main_consumption_filename(resolution_label: str) -> str:
    """Build one per-resolution main-consumption silver filename."""
    return f'{MAIN_CONSUMPTION_FILE_PREFIX}_{resolution_label}.csv'
