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

"""Data contracts for gold domain-table artifacts."""

from src.data_contracts.gold.common import GoldTableContract

# Folder below data/gold for device statistics and recurring usage-pattern outputs.
GOLD_DEVICE_STATISTICS_GROUP = 'domain_tables/device_statistics'

# Folder below data/gold for EV charging event outputs.
GOLD_EV_CHARGING_GROUP = 'domain_tables/ev_charging'

# Folder below data/gold for heat-pump/PV alignment outputs.
GOLD_HEAT_PUMP_PV_ALIGNMENT_GROUP = 'domain_tables/heat_pump_pv_alignment'

# Folder below data/gold for peak analytics analysis outputs.
GOLD_PEAK_ANALYTICS_GROUP = 'domain_tables/peak_analytics'

# Stable table name for day-level device power variability metrics.
GOLD_VARIABILITY_DAILY_TABLE = 'gold_variability_daily'

# Stable table name for day-level active/inactive device utilisation metrics.
GOLD_UTILISATION_DAILY_TABLE = 'gold_utilisation_daily'

# Stable table name for 30-day rolling energy-consumption metrics.
GOLD_CONSUMPTION_ROLLING_30_DAYS_TABLE = 'gold_consumption_rolling_30_days'

# Stable table name for classified 15-minute consumption intervals by device or solar source.
GOLD_CONSUMPTION_PEAK_CLASSIFICATION_BY_DEVICE_15MIN_TABLE = 'gold_consumption_peak_classification_by_device_15min'

# Stable site-level classification of total consumption at 15-minute intervals.
GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_TABLE = (
    'gold_consumption_peak_classification_total_power_kw_15min'
)
GOLD_CONSUMPTION_PEAK_CLASSIFICATION_IMPORTED_POWER_KW_15MIN_TABLE = (
    'gold_consumption_peak_classification_imported_power_kw_15min'
)

# Stable table name for detected EV charging sessions.
GOLD_EV_CHARGING_EVENTS_TABLE = 'gold_ev_charging_events'

# Stable table name for daily heat-pump consumption alignment with PV generation.
GOLD_HP_PV_ALIGNMENT_DAILY_TABLE = 'gold_hp_pv_alignment_daily'

# Required CSV column order for gold_variability_daily.
GOLD_VARIABILITY_DAILY_COLUMNS = (
    'date',
    'device',
    'avg_power_kw',
    'std_power_kw',
    'cv_power',
    'avg_ramp_rate_kw',
    'max_ramp_rate_kw',
    'utilisation_rate',
    'utilisation_rate_full_day',
    'switch_count',
    'power_coverage_ratio',
    'threshold_kw',
    'season',
    'day_type',
    'weekday',
    'weekday_str',
)

# Required CSV column order for gold_utilisation_daily.
GOLD_UTILISATION_DAILY_COLUMNS = (
    'date',
    'device',
    'active_minutes',
    'inactive_minutes',
    'utilisation_rate',
    'utilisation_rate_full_day',
    'expected_slots',
    'active_slots',
    'inactive_slots',
    'threshold_kw',
    'power_coverage_ratio',
    'season',
    'day_type',
    'weekday',
    'weekday_str',
)

# Required CSV column order for gold_consumption_rolling_30_days.
GOLD_CONSUMPTION_ROLLING_30_DAYS_COLUMNS = (
    'date',
    'device',
    'rolling30_kwh',
    'rolling30_share_of_total',
    'season',
    'day_type',
)

# Required CSV column order for gold_consumption_peak_classification_by_device_15min.
GOLD_CONSUMPTION_PEAK_CLASSIFICATION_BY_DEVICE_15MIN_COLUMNS = (
    'time_local',
    'device',
    'device_kw_avg',
    'total_kw_avg',
    'peak_level',
    'is_max_peak',
    'date',
    'weekday',
    'weekday_str',
    'day_type',
    'season',
    'has_incomplete_total_input',
)

GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_COLUMNS = (
    'time_local',
    'avg_power_kw',
    'has_interpolated_input',
    'is_max_peak',
    'peak_level',
    'day_type',
    'has_incomplete_input',
)

GOLD_CONSUMPTION_PEAK_CLASSIFICATION_IMPORTED_POWER_KW_15MIN_COLUMNS = (
    GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_COLUMNS
)

# Required CSV column order for gold_ev_charging_events.
GOLD_EV_CHARGING_EVENTS_COLUMNS = (
    'event_id',
    'device',
    'start_time',
    'end_time',
    'duration_min',
    'energy_kwh',
    'pv_alignment_kwh',
    'has_missing_pv_data',
    'avg_power_kw',
)

# Required CSV column order for gold_hp_pv_alignment_daily.
GOLD_HP_PV_ALIGNMENT_DAILY_COLUMNS = (
    'date',
    'season',
    'is_workday',
    'hp_daily_kwh',
    'pv_daily_kwh',
    'hp_kwh_during_pv',
    'hp_kwh_outside_pv',
    'hp_kwh_pv_unknown',
    'hp_alignment_ratio',
    'hp_peak_outside_pv_kw',
    'hp_coverage_ratio',
    'pv_coverage_ratio',
    'has_missing_pv_data',
)

# Complete runtime contract for the daily variability device-statistics table.
GOLD_VARIABILITY_DAILY_CONTRACT = GoldTableContract(
    name=GOLD_VARIABILITY_DAILY_TABLE,
    group=GOLD_DEVICE_STATISTICS_GROUP,
    columns=GOLD_VARIABILITY_DAILY_COLUMNS,
    date_columns=('date',),
    aliases=('gold_daily_variability',),
)

# Complete runtime contract for the daily utilisation device-statistics table.
GOLD_UTILISATION_DAILY_CONTRACT = GoldTableContract(
    name=GOLD_UTILISATION_DAILY_TABLE,
    group=GOLD_DEVICE_STATISTICS_GROUP,
    columns=GOLD_UTILISATION_DAILY_COLUMNS,
    date_columns=('date',),
    aliases=('gold_daily_utilisation', 'gold_daily_utilization'),
)

# Complete runtime contract for the rolling 30-day consumption table.
GOLD_CONSUMPTION_ROLLING_30_DAYS_CONTRACT = GoldTableContract(
    name=GOLD_CONSUMPTION_ROLLING_30_DAYS_TABLE,
    group=GOLD_DEVICE_STATISTICS_GROUP,
    columns=GOLD_CONSUMPTION_ROLLING_30_DAYS_COLUMNS,
    date_columns=('date',),
    aliases=('gold_rolling_30_days_consumption', 'gold_rolling30_consumption'),
)

# Complete runtime contract for 15-minute peak classification and device contributions.
GOLD_CONSUMPTION_PEAK_CLASSIFICATION_BY_DEVICE_15MIN_CONTRACT = GoldTableContract(
    name=GOLD_CONSUMPTION_PEAK_CLASSIFICATION_BY_DEVICE_15MIN_TABLE,
    group=GOLD_PEAK_ANALYTICS_GROUP,
    columns=GOLD_CONSUMPTION_PEAK_CLASSIFICATION_BY_DEVICE_15MIN_COLUMNS,
    date_columns=('time_local', 'date'),
    aliases=('gold_peaks_15min', 'gold_15min_peaks'),
)

GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_CONTRACT = GoldTableContract(
    name=GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_TABLE,
    group=GOLD_PEAK_ANALYTICS_GROUP,
    columns=GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_COLUMNS,
    date_columns=('time_local',),
    aliases=('consumption_peak_classification_total_power_kw_15min', 'consumption_peaks_power_kw_15min'),
)

GOLD_CONSUMPTION_PEAK_CLASSIFICATION_IMPORTED_POWER_KW_15MIN_CONTRACT = GoldTableContract(
    name=GOLD_CONSUMPTION_PEAK_CLASSIFICATION_IMPORTED_POWER_KW_15MIN_TABLE,
    group=GOLD_PEAK_ANALYTICS_GROUP,
    columns=GOLD_CONSUMPTION_PEAK_CLASSIFICATION_IMPORTED_POWER_KW_15MIN_COLUMNS,
    date_columns=('time_local',),
    aliases=('consumption_peak_classification_imported_power_kw_15min', 'consumption_peaks_imported_power_kw_15min'),
)

# Complete runtime contract for the EV charging events table.
GOLD_EV_CHARGING_EVENTS_CONTRACT = GoldTableContract(
    name=GOLD_EV_CHARGING_EVENTS_TABLE,
    group=GOLD_EV_CHARGING_GROUP,
    columns=GOLD_EV_CHARGING_EVENTS_COLUMNS,
    date_columns=('start_time', 'end_time'),
)

# Complete runtime contract for the daily heat-pump/PV alignment table.
GOLD_HP_PV_ALIGNMENT_DAILY_CONTRACT = GoldTableContract(
    name=GOLD_HP_PV_ALIGNMENT_DAILY_TABLE,
    group=GOLD_HEAT_PUMP_PV_ALIGNMENT_GROUP,
    columns=GOLD_HP_PV_ALIGNMENT_DAILY_COLUMNS,
    date_columns=('date',),
)

# All domain-table contracts registered into the package-level gold contract registry.
GOLD_DOMAIN_TABLE_CONTRACTS = (
    GOLD_VARIABILITY_DAILY_CONTRACT,
    GOLD_UTILISATION_DAILY_CONTRACT,
    GOLD_CONSUMPTION_ROLLING_30_DAYS_CONTRACT,
    GOLD_CONSUMPTION_PEAK_CLASSIFICATION_BY_DEVICE_15MIN_CONTRACT,
    GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_CONTRACT,
    GOLD_CONSUMPTION_PEAK_CLASSIFICATION_IMPORTED_POWER_KW_15MIN_CONTRACT,
    GOLD_EV_CHARGING_EVENTS_CONTRACT,
    GOLD_HP_PV_ALIGNMENT_DAILY_CONTRACT,
)
