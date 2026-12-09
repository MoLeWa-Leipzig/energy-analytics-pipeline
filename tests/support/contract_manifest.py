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

"""Expected filenames and schemas for the Gold CSVs.

Each entry gives the ordered columns, date columns and supported legacy aliases.
The tests compare these fixed expectations with the application registry and CSV output.
"""

DAILY_COLUMNS = tuple(
    'date device daily_kwh share_of_total month month_str year weekday weekday_str season season_nr '
    'day_of_season day_type is_low_coverage_day energy_coverage_ratio n_samples'.split()
)
PLAIN_COLUMNS = tuple(
    'device time_local power_w power_kw energy_wh energy_kwh has_incomplete_input is_low_coverage_day '
    'resolution date month_str weekday weekday_str day_type season season_nr'.split()
)
PEAK_COLUMNS = tuple(
    'time_local avg_power_kw has_interpolated_input is_max_peak peak_level day_type has_incomplete_input'.split()
)

GOLD_MANIFEST = {
    'base_tables/gold_consumption_daily.csv': (DAILY_COLUMNS, ('date',), ('gold_daily_consumption',)),
    'base_tables/gold_consumption_comparison_days.csv': (('date', 'is_device_comparison_day'), ('date',), ()),
    'base_tables/plain_consumption/gold_plain_device_consumption_5min.csv': (
        PLAIN_COLUMNS,
        ('time_local', 'date'),
        (),
    ),
    'base_tables/plain_consumption/gold_plain_device_consumption_15min.csv': (
        PLAIN_COLUMNS,
        ('time_local', 'date'),
        (),
    ),
    'base_tables/plain_consumption/gold_plain_device_consumption_30min.csv': (
        PLAIN_COLUMNS,
        ('time_local', 'date'),
        (),
    ),
    'base_tables/plain_consumption/gold_plain_device_consumption_hourly.csv': (
        PLAIN_COLUMNS,
        ('time_local', 'date'),
        ('gold_plain_device_consumption_1h',),
    ),
    'base_tables/plain_consumption/gold_plain_device_consumption_daily.csv': (
        PLAIN_COLUMNS,
        ('time_local', 'date'),
        ('gold_plain_device_consumption_1d',),
    ),
    'profile_tables/gold_profile_interval.csv': (
        tuple(
            'device weekday weekday_str day_type interval_time season avg_power_w avg_power_kw '
            'avg_energy_wh avg_energy_kwh n_samples resolution'.split()
        ),
        (),
        ('gold_avg_profile_interval',),
    ),
    'profile_tables/gold_profile_daily.csv': (
        tuple(
            'device season day_type weekday weekday_str avg_daily_energy_kwh avg_daily_power_kw '
            'n_intervals devices_total_avg_daily_energy_kwh device_share_of_devices_daily_pct'.split()
        ),
        (),
        (),
    ),
    'profile_tables/gold_profile_classic_month.csv': (
        tuple(
            'device season month_days workday_days weekend_days avg_workday_daily_energy_kwh '
            'avg_weekend_daily_energy_kwh avg_month_daily_energy_kwh profile_month_kwh '
            'devices_total_profile_month_kwh device_share_of_devices_month_pct'.split()
        ),
        (),
        ('gold_profile_month_classic',),
    ),
    'profile_tables/gold_profile_seasonal_hourly.csv': (
        tuple('device season hour avg_power_kw avg_energy_wh avg_energy_kwh sample_days sample_coverage_ratio'.split()),
        (),
        ('gold_seasonal_hourly_profile',),
    ),
    'profile_tables/gold_profile_shift_consumption.csv': (
        tuple(
            'device shift day_type avg_power_w avg_power_kw avg_energy_wh avg_energy_kwh '
            'sample_days sample_coverage_ratio'.split()
        ),
        (),
        ('gold_avg_shift_consumption',),
    ),
    'domain_tables/device_statistics/gold_variability_daily.csv': (
        tuple(
            'date device avg_power_kw std_power_kw cv_power avg_ramp_rate_kw max_ramp_rate_kw utilisation_rate '
            'utilisation_rate_full_day switch_count power_coverage_ratio threshold_kw season day_type weekday weekday_str'.split()
        ),
        ('date',),
        ('gold_daily_variability',),
    ),
    'domain_tables/device_statistics/gold_utilisation_daily.csv': (
        tuple(
            'date device active_minutes inactive_minutes utilisation_rate utilisation_rate_full_day '
            'expected_slots active_slots inactive_slots threshold_kw power_coverage_ratio season day_type weekday weekday_str'.split()
        ),
        ('date',),
        ('gold_daily_utilisation', 'gold_daily_utilization'),
    ),
    'domain_tables/device_statistics/gold_consumption_rolling_30_days.csv': (
        tuple('date device rolling30_kwh rolling30_share_of_total season day_type'.split()),
        ('date',),
        ('gold_rolling_30_days_consumption', 'gold_rolling30_consumption'),
    ),
    'domain_tables/peak_analytics/gold_consumption_peak_classification_by_device_15min.csv': (
        tuple(
            'time_local device device_kw_avg total_kw_avg peak_level is_max_peak date weekday weekday_str day_type season has_incomplete_total_input'.split()
        ),
        ('time_local', 'date'),
        ('gold_peaks_15min', 'gold_15min_peaks'),
    ),
    'domain_tables/peak_analytics/gold_consumption_peak_classification_total_power_kw_15min.csv': (
        PEAK_COLUMNS,
        ('time_local',),
        ('consumption_peak_classification_total_power_kw_15min', 'consumption_peaks_power_kw_15min'),
    ),
    'domain_tables/peak_analytics/gold_consumption_peak_classification_imported_power_kw_15min.csv': (
        PEAK_COLUMNS,
        ('time_local',),
        ('consumption_peak_classification_imported_power_kw_15min', 'consumption_peaks_imported_power_kw_15min'),
    ),
    'domain_tables/ev_charging/gold_ev_charging_events.csv': (
        tuple(
            'event_id device start_time end_time duration_min energy_kwh pv_alignment_kwh has_missing_pv_data avg_power_kw'.split()
        ),
        ('start_time', 'end_time'),
        (),
    ),
    'domain_tables/heat_pump_pv_alignment/gold_hp_pv_alignment_daily.csv': (
        tuple(
            'date season is_workday hp_daily_kwh pv_daily_kwh hp_kwh_during_pv hp_kwh_outside_pv hp_kwh_pv_unknown '
            'hp_alignment_ratio hp_peak_outside_pv_kw hp_coverage_ratio pv_coverage_ratio has_missing_pv_data'.split()
        ),
        ('date',),
        (),
    ),
}
