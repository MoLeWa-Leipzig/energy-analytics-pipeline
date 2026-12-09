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

"""Data contracts for silver single-consumer artifacts."""

# Primary single-consumer source name for platform CSV data.
SINGLE_CONSUMER_MAIN_SOURCE = 'platform_data'

# Secondary single-consumer source name for Emonio helper snapshots.
SINGLE_CONSUMER_HELP_SOURCE = 'emonio_data'

# Required output columns for final per-device silver consumption datasets.
SINGLE_CONSUMER_SILVER_COLUMNS = [
    'time_local',
    'time_utc',
    'power_w',
    'energy_wh',
    'has_incomplete_input',
    'is_low_coverage_day',
]

# Required raw input columns before single-consumer cleaning and normalization.
SINGLE_CONSUMER_TRANSFORMATION_INPUT_COLUMNS = [
    'time_utc',
    'time_local',
    'power_watt_abs',
]

# Minimal columns the gold layer requires from single-consumer silver exports.
SINGLE_CONSUMER_GOLD_INPUT_COLUMNS = [
    'time_local',
    'energy_wh',
    'power_w',
    'has_incomplete_input',
    'is_low_coverage_day',
]


def consumer_raw_minimal_filename(device_key: str) -> str:
    """Build the minimal raw-inventory filename for one consumer device."""
    return f'{device_key}_raw_minimal.csv'


def consumer_raw_inventory_filename(device_key: str) -> str:
    """Build the raw-inventory filename for one consumer device."""
    return f'{device_key}_raw_inventory.csv'


def consumer_cleaned_filename(device_key: str) -> str:
    """Build the cleaned platform-data filename for one consumer device."""
    return f'{device_key}_platform_cleaned.csv'


def consumer_emonio_cleaned_filename(device_key: str) -> str:
    """Build the cleaned Emonio snapshot filename for one consumer device."""
    return f'{device_key}_emonio_cleaned.csv'


def consumer_missing_phase_rows_filename(device_key: str) -> str:
    """Build the missing-phase diagnostic filename for one consumer device."""
    return f'{device_key}_missing_phase_rows.csv'


def consumer_missing_total_power_rows_filename(device_key: str) -> str:
    """Build the missing-total-power diagnostic filename for one consumer device."""
    return f'{device_key}_missing_total_power_rows.csv'


def consumer_power_mismatch_filename(device_key: str) -> str:
    """Build the power mismatch diagnostic filename."""
    return f'{device_key}_power_mismatches.csv'


def consumer_reconstructed_phase_rows_filename(device_key: str) -> str:
    """Build the reconstructed phase-row diagnostic filename."""
    return f'{device_key}_phase_reconstructed_rows.csv'


def consumer_prefill_filename(device_key: str, resolution_label: str) -> str:
    """Build an intermediate prefill filename for one consumer device."""
    return f'{device_key}_prefill_{resolution_label}.csv'


def consumer_consumption_filename(device_key: str, resolution_label: str) -> str:
    """Build the final consumption filename for one consumer device and resolution."""
    return f'{device_key}_consumption_{resolution_label}.csv'
