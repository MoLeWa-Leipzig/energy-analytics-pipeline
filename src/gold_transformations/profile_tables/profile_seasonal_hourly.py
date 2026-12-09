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

"""Build seasonal hourly profile tables for the gold profile pipeline."""

import logging

import pandas as pd

from src.data_contracts.gold.profile_tables import (
    GOLD_PROFILE_SEASONAL_HOURLY_COLUMNS,
    GOLD_PROFILE_SEASONAL_HOURLY_TABLE,
    GOLD_PROFILE_TABLES_GROUP,
)
from src.gold_transformations.calendar_columns import add_season_column
from src.gold_transformations.io import save_gold_table
from src.quality_metrics import (
    complete_interval_mask,
    expected_slots_for_local_hours,
    reporting_start,
    valid_local_time_mask,
    valid_to_expected_ratio,
)

logger = logging.getLogger('energy_pipeline.gold.profiles.hourly')


def build_and_save_gold_profile_seasonal_hourly(s_devices_df: pd.DataFrame) -> None:
    """Build and save the seasonal hourly profile table."""
    logger.debug('Building seasonal hourly profile table')
    df_profile_seasonal_hourly = _build_gold_profile_seasonal_hourly(s_devices_df)
    save_gold_table(df_profile_seasonal_hourly, GOLD_PROFILE_TABLES_GROUP, GOLD_PROFILE_SEASONAL_HOURLY_TABLE)


def _build_gold_profile_seasonal_hourly(
    s_devices_df: pd.DataFrame,
) -> pd.DataFrame:
    """Build the `gold_profile_seasonal_hourly` table."""
    df = _prepare_profile_seasonal_hourly_input(s_devices_df)
    return _aggregate_profile_seasonal_hourly(df)


def _prepare_profile_seasonal_hourly_input(
    s_devices_df: pd.DataFrame,
) -> pd.DataFrame:
    """Prepare silver device input for seasonal hourly profile aggregation."""
    df = s_devices_df.copy()
    df['time_local'] = reporting_start(df['time_local'], 5)
    df['hour'] = df['time_local'].dt.hour
    df['date'] = df['time_local'].dt.date
    df = add_season_column(df, date_col='time_local')
    df = df.loc[df['power_w'].notna() & valid_local_time_mask(df['time_local'])].copy()
    df['_is_complete_slot'] = complete_interval_mask(df['power_w'], df['has_incomplete_input'])
    return df


def _aggregate_profile_seasonal_hourly(
    df: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate prepared rows into the final seasonal hourly profile output."""
    df_profile = df.groupby(['device', 'season', 'hour'], as_index=False).agg(
        avg_power_w=('power_w', 'mean'),
        sum_energy_wh=('energy_wh', 'sum'),
        sample_days=('date', 'nunique'),
        complete_slots=('_is_complete_slot', 'sum'),
        sample_dates=('date', 'unique'),
    )
    df_profile['avg_energy_wh'] = df_profile['sum_energy_wh'] / df_profile['sample_days']
    df_profile['avg_power_kw'] = df_profile['avg_power_w'] / 1000
    df_profile['avg_energy_kwh'] = df_profile['avg_energy_wh'] / 1000
    expected_slots = pd.Series(
        [
            expected_slots_for_local_hours(dates, {hour})
            for dates, hour in zip(df_profile['sample_dates'], df_profile['hour'])
        ],
        index=df_profile.index,
        dtype='int64',
    )
    df_profile['sample_coverage_ratio'] = valid_to_expected_ratio(df_profile['complete_slots'], expected_slots)

    return df_profile[list(GOLD_PROFILE_SEASONAL_HOURLY_COLUMNS)].sort_values(['season', 'hour', 'device'])
