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

"""Data contracts for gold profile-table artifacts."""

from src.data_contracts.gold.common import GoldTableContract

# Folder below data/gold that stores analytical profile outputs.
GOLD_PROFILE_TABLES_GROUP = 'profile_tables'

# Stable table name for interval profiles by device and calendar context.
GOLD_PROFILE_INTERVAL_TABLE = 'gold_profile_interval'

# Stable table name for average daily profiles derived from interval profiles.
GOLD_PROFILE_DAILY_TABLE = 'gold_profile_daily'

# Stable table name for synthetic classic-month profile summaries.
GOLD_PROFILE_CLASSIC_MONTH_TABLE = 'gold_profile_classic_month'

# Stable table name for seasonal hourly average profiles.
GOLD_PROFILE_SEASONAL_HOURLY_TABLE = 'gold_profile_seasonal_hourly'

# Stable table name for average consumption by shift and day type.
GOLD_PROFILE_SHIFT_CONSUMPTION_TABLE = 'gold_profile_shift_consumption'

# Required CSV column order for gold_profile_interval.
GOLD_PROFILE_INTERVAL_COLUMNS = (
    'device',
    'weekday',
    'weekday_str',
    'day_type',
    'interval_time',
    'season',
    'avg_power_w',
    'avg_power_kw',
    'avg_energy_wh',
    'avg_energy_kwh',
    'n_samples',
    'resolution',
)

# Required CSV column order for gold_profile_daily.
GOLD_PROFILE_DAILY_COLUMNS = (
    'device',
    'season',
    'day_type',
    'weekday',
    'weekday_str',
    'avg_daily_energy_kwh',
    'avg_daily_power_kw',
    'n_intervals',
    'devices_total_avg_daily_energy_kwh',
    'device_share_of_devices_daily_pct',
)

# Required CSV column order for gold_profile_classic_month.
GOLD_PROFILE_CLASSIC_MONTH_COLUMNS = (
    'device',
    'season',
    'month_days',
    'workday_days',
    'weekend_days',
    'avg_workday_daily_energy_kwh',
    'avg_weekend_daily_energy_kwh',
    'avg_month_daily_energy_kwh',
    'profile_month_kwh',
    'devices_total_profile_month_kwh',
    'device_share_of_devices_month_pct',
)

# Required CSV column order for gold_profile_seasonal_hourly.
GOLD_PROFILE_SEASONAL_HOURLY_COLUMNS = (
    'device',
    'season',
    'hour',
    'avg_power_kw',
    'avg_energy_wh',
    'avg_energy_kwh',
    'sample_days',
    'sample_coverage_ratio',
)

# Required CSV column order for gold_profile_shift_consumption.
GOLD_PROFILE_SHIFT_CONSUMPTION_COLUMNS = (
    'device',
    'shift',
    'day_type',
    'avg_power_w',
    'avg_power_kw',
    'avg_energy_wh',
    'avg_energy_kwh',
    'sample_days',
    'sample_coverage_ratio',
)

# Complete runtime contract for the average interval profile table.
GOLD_PROFILE_INTERVAL_CONTRACT = GoldTableContract(
    name=GOLD_PROFILE_INTERVAL_TABLE,
    group=GOLD_PROFILE_TABLES_GROUP,
    columns=GOLD_PROFILE_INTERVAL_COLUMNS,
    aliases=('gold_avg_profile_interval',),
)

# Complete runtime contract for the average daily profile table.
GOLD_PROFILE_DAILY_CONTRACT = GoldTableContract(
    name=GOLD_PROFILE_DAILY_TABLE,
    group=GOLD_PROFILE_TABLES_GROUP,
    columns=GOLD_PROFILE_DAILY_COLUMNS,
)

# Complete runtime contract for the classic-month profile table.
GOLD_PROFILE_CLASSIC_MONTH_CONTRACT = GoldTableContract(
    name=GOLD_PROFILE_CLASSIC_MONTH_TABLE,
    group=GOLD_PROFILE_TABLES_GROUP,
    columns=GOLD_PROFILE_CLASSIC_MONTH_COLUMNS,
    aliases=('gold_profile_month_classic',),
)

# Complete runtime contract for the seasonal hourly profile table.
GOLD_PROFILE_SEASONAL_HOURLY_CONTRACT = GoldTableContract(
    name=GOLD_PROFILE_SEASONAL_HOURLY_TABLE,
    group=GOLD_PROFILE_TABLES_GROUP,
    columns=GOLD_PROFILE_SEASONAL_HOURLY_COLUMNS,
    aliases=('gold_seasonal_hourly_profile',),
)

# Complete runtime contract for the average shift-consumption table.
GOLD_PROFILE_SHIFT_CONSUMPTION_CONTRACT = GoldTableContract(
    name=GOLD_PROFILE_SHIFT_CONSUMPTION_TABLE,
    group=GOLD_PROFILE_TABLES_GROUP,
    columns=GOLD_PROFILE_SHIFT_CONSUMPTION_COLUMNS,
    aliases=('gold_avg_shift_consumption',),
)

# All profile-table contracts registered into the package-level gold contract registry.
GOLD_PROFILE_TABLE_CONTRACTS = (
    GOLD_PROFILE_INTERVAL_CONTRACT,
    GOLD_PROFILE_DAILY_CONTRACT,
    GOLD_PROFILE_CLASSIC_MONTH_CONTRACT,
    GOLD_PROFILE_SEASONAL_HOURLY_CONTRACT,
    GOLD_PROFILE_SHIFT_CONSUMPTION_CONTRACT,
)
