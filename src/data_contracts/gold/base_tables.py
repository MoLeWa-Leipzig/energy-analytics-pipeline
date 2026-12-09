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

"""Data contracts for gold base-table artifacts."""

from src.data_contracts.gold.common import GoldTableContract

# Folder below data/gold that stores central daily/base outputs.
GOLD_BASE_TABLES_GROUP = 'base_tables'

# Folder below data/gold that stores one plain device-consumption export per resolution.
GOLD_PLAIN_CONSUMPTION_GROUP = 'base_tables/plain_consumption'

# Stable table name for the daily device-level consumption summary.
GOLD_CONSUMPTION_DAILY_TABLE = 'gold_consumption_daily'
GOLD_CONSUMPTION_COMPARISON_DAYS_TABLE = 'gold_consumption_comparison_days'
GOLD_CONSUMPTION_COMPARISON_DAYS_COLUMNS = ('date', 'is_device_comparison_day')

# Stable filename prefix for plain device-consumption tables; resolution is appended.
GOLD_PLAIN_DEVICE_CONSUMPTION_PREFIX = 'gold_plain_device_consumption'

# Plain device-consumption resolutions the gold pipeline can materialise.
GOLD_PLAIN_DEVICE_CONSUMPTION_RESOLUTIONS = ('5min', '15min', '30min', 'hourly', 'daily')

# Required CSV column order for gold_consumption_daily.
GOLD_CONSUMPTION_DAILY_COLUMNS = (
    'date',
    'device',
    'daily_kwh',
    'share_of_total',
    'month',
    'month_str',
    'year',
    'weekday',
    'weekday_str',
    'season',
    'season_nr',
    'day_of_season',
    'day_type',
    'is_low_coverage_day',
    'energy_coverage_ratio',
    'n_samples',
)

# Required CSV column order for each gold_plain_device_consumption_<resolution> table.
GOLD_PLAIN_DEVICE_CONSUMPTION_COLUMNS = (
    'device',
    'time_local',
    'power_w',
    'power_kw',
    'energy_wh',
    'energy_kwh',
    'has_incomplete_input',
    'is_low_coverage_day',
    'resolution',
    'date',
    'month_str',
    'weekday',
    'weekday_str',
    'day_type',
    'season',
    'season_nr',
)

# Complete runtime contract for the daily consumption base table.
GOLD_CONSUMPTION_DAILY_CONTRACT = GoldTableContract(
    name=GOLD_CONSUMPTION_DAILY_TABLE,
    group=GOLD_BASE_TABLES_GROUP,
    columns=GOLD_CONSUMPTION_DAILY_COLUMNS,
    date_columns=('date',),
    aliases=('gold_daily_consumption',),
)

GOLD_CONSUMPTION_COMPARISON_DAYS_CONTRACT = GoldTableContract(
    name=GOLD_CONSUMPTION_COMPARISON_DAYS_TABLE,
    group=GOLD_BASE_TABLES_GROUP,
    columns=GOLD_CONSUMPTION_COMPARISON_DAYS_COLUMNS,
    date_columns=('date',),
)


def gold_plain_device_consumption_table(resolution_label: str) -> str:
    """Build the table name for one plain device-consumption resolution."""
    return f'{GOLD_PLAIN_DEVICE_CONSUMPTION_PREFIX}_{resolution_label}'


def gold_plain_device_consumption_contract(resolution_label: str) -> GoldTableContract:
    """Build a contract for one plain device-consumption resolution output."""
    former_resolution = {'hourly': '1h', 'daily': '1d'}.get(resolution_label)
    return GoldTableContract(
        name=gold_plain_device_consumption_table(resolution_label),
        group=GOLD_PLAIN_CONSUMPTION_GROUP,
        columns=GOLD_PLAIN_DEVICE_CONSUMPTION_COLUMNS,
        date_columns=('time_local', 'date'),
        aliases=(gold_plain_device_consumption_table(former_resolution),) if former_resolution else (),
    )


# All base-table contracts registered into the package-level gold contract registry.
GOLD_BASE_TABLE_CONTRACTS = (
    GOLD_CONSUMPTION_DAILY_CONTRACT,
    GOLD_CONSUMPTION_COMPARISON_DAYS_CONTRACT,
    *(gold_plain_device_consumption_contract(resolution) for resolution in GOLD_PLAIN_DEVICE_CONSUMPTION_RESOLUTIONS),
)
