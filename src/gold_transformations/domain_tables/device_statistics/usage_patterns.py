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

"""Build gold-layer tables that describe recurring device usage patterns.

This module creates daily variability, daily utilisation, and rolling
consumption trend tables from device-level and daily gold-layer inputs.
"""

import logging
from typing import Optional

import numpy as np
import pandas as pd

from src.data_contracts.gold.base_tables import (
    GOLD_BASE_TABLES_GROUP,
    GOLD_CONSUMPTION_DAILY_TABLE,
)
from src.data_contracts.gold.domain_tables import (
    GOLD_CONSUMPTION_ROLLING_30_DAYS_COLUMNS,
    GOLD_CONSUMPTION_ROLLING_30_DAYS_TABLE,
    GOLD_DEVICE_STATISTICS_GROUP,
    GOLD_UTILISATION_DAILY_COLUMNS,
    GOLD_UTILISATION_DAILY_TABLE,
    GOLD_VARIABILITY_DAILY_COLUMNS,
    GOLD_VARIABILITY_DAILY_TABLE,
)
from src.gold_transformations.calendar_columns import (
    add_is_day_type_column,
    add_season_column,
    add_weekday_columns,
)
from src.gold_transformations.constants import TOTAL_DEVICE_LABEL
from src.gold_transformations.domain_tables.device_statistics.activity import prepare_device_activity_frame
from src.gold_transformations.io import read_all_silver_devices, read_gold_table, save_gold_table
from src.quality_metrics import daily_slot_coverage_ratio, expected_slots_for_local_date

logger = logging.getLogger('energy_pipeline.gold.stats')

ROLLING_WINDOW_DAYS = 30


# ----- top-level usage pattern table build -----
def build_gold_device_statistics_tables() -> None:
    """Build and save the gold device-statistics tables."""
    logger.info('Building Gold device-statistics tables')

    logger.debug('Reading 5-minute Silver device consumption without total')
    df_silver_devices = read_all_silver_devices(resolutions=['5min'], including_total=False)

    logger.debug('Building daily variability table')
    df_daily_variability = _build_gold_variability_daily(s_devices_df=df_silver_devices)
    save_gold_table(df_daily_variability, GOLD_DEVICE_STATISTICS_GROUP, GOLD_VARIABILITY_DAILY_TABLE)

    logger.debug('Building daily utilisation table')
    df_daily_utilisation = _build_gold_utilisation_daily(s_devices_df=df_silver_devices)
    save_gold_table(df_daily_utilisation, GOLD_DEVICE_STATISTICS_GROUP, GOLD_UTILISATION_DAILY_TABLE)

    logger.debug('Reading Gold daily consumption table')
    df_daily_cons = read_gold_table(GOLD_CONSUMPTION_DAILY_TABLE, group=GOLD_BASE_TABLES_GROUP)

    logger.debug('Building consumption rolling over 30 available daily records')
    df_consumption_rolling_30_days = _build_gold_consumption_rolling_n_days(df_daily_cons, n_days=30)
    save_gold_table(
        df_consumption_rolling_30_days,
        GOLD_DEVICE_STATISTICS_GROUP,
        GOLD_CONSUMPTION_ROLLING_30_DAYS_TABLE,
    )

    logger.info('Finished Gold device-statistics build')


# ----- functions for daily variability calculation -----
def _build_gold_variability_daily(
    s_devices_df: pd.DataFrame,
    device_thresholds_kw: Optional[dict[str, float]] = None,
) -> pd.DataFrame:
    """Build the `gold_variability_daily` table.

    Compute daily stability and activity indicators per device, including power
    variability, ramp behaviour, switching, and utilisation-related metrics.
    """
    df, device_thresholds_kw = prepare_device_activity_frame(
        s_devices_df,
        device_thresholds_kw=device_thresholds_kw,
    )
    df = _add_daily_variability_intermediate_columns(df)
    daily = _aggregate_daily_variability(df)
    daily = _add_daily_variability_derived_metrics(daily, device_thresholds_kw)
    daily = _add_usage_pattern_context_columns(daily)
    return _finalise_daily_variability_output(daily)


def _add_daily_variability_intermediate_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Add intermediate columns required for daily variability aggregation."""
    df = df.copy()
    df['power_kw_valid'] = np.where(df['valid'], df['power_kw'], np.nan)
    df = df.sort_values(['device', 'date', 'time_local'])
    df['ramp_kw'] = df.groupby(['device', 'date'])['power_kw_valid'].diff()
    df['ramp_kw_abs'] = df['ramp_kw'].abs()

    df['is_active_ffill'] = df['is_active'].where(df['valid'], pd.NA).astype('boolean')
    df['is_active_ffill'] = df.groupby(['device', 'date'])['is_active_ffill'].ffill().fillna(False).astype(bool)
    df['prev_active'] = df.groupby(['device', 'date'])['is_active_ffill'].shift(fill_value=False)
    df['on_transition'] = (~df['prev_active']) & df['is_active_ffill']
    return df


def _aggregate_daily_variability(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate variability metrics, counting only observed active power slots."""
    return df.groupby(['device', 'date'], as_index=False).agg(
        avg_power_kw=('power_kw_valid', 'mean'),
        std_power_kw=('power_kw_valid', 'std'),
        avg_ramp_rate_kw=('ramp_kw_abs', 'mean'),
        max_ramp_rate_kw=('ramp_kw_abs', 'max'),
        active_slots=('is_active', 'sum'),
        valid_slots=('valid', 'sum'),
        complete_slots=('_is_complete_slot', 'sum'),
        switch_count=('on_transition', 'sum'),
    )


def _add_daily_variability_derived_metrics(
    daily: pd.DataFrame,
    device_thresholds_kw: dict[str, float],
) -> pd.DataFrame:
    """Add derived daily variability metrics after aggregation."""
    daily = daily.copy()
    daily['expected_slots'] = daily['date'].map(lambda day: expected_slots_for_local_date(day))
    daily['power_coverage_ratio'] = daily_slot_coverage_ratio(daily['date'], daily['complete_slots'])

    daily['utilisation_rate'] = np.where(
        daily['valid_slots'] > 0,
        daily['active_slots'] / daily['valid_slots'],
        np.nan,
    )
    daily['active_minutes'] = daily['active_slots'] * 5
    daily['utilisation_rate_full_day'] = daily['active_minutes'] / (daily['expected_slots'] * 5)

    daily['cv_power'] = np.where(
        daily['avg_power_kw'] > 0,
        daily['std_power_kw'] / daily['avg_power_kw'],
        np.nan,
    )
    daily['threshold_kw'] = daily['device'].map(device_thresholds_kw)
    return daily


def _finalise_daily_variability_output(daily: pd.DataFrame) -> pd.DataFrame:
    """Select and sort the final output columns for daily variability."""
    return daily[list(GOLD_VARIABILITY_DAILY_COLUMNS)].sort_values(['date', 'device'])


# ----- functions for daily utilisation calculation -----
def _build_gold_utilisation_daily(
    s_devices_df: pd.DataFrame,
    device_thresholds_kw: Optional[dict[str, float]] = None,
) -> pd.DataFrame:
    """Build the `gold_utilisation_daily` table.

    Summarise daily active versus inactive time per device and derive
    utilisation ratios based on threshold-defined active periods.
    """
    df, device_thresholds_kw = prepare_device_activity_frame(
        s_devices_df,
        device_thresholds_kw=device_thresholds_kw,
    )
    df = _sort_daily_utilisation_input(df)
    daily = _aggregate_daily_utilization(df)
    daily = _add_daily_utilization_derived_metrics(daily, device_thresholds_kw)
    daily = _add_usage_pattern_context_columns(daily)
    return _finalise_daily_utilization_output(daily)


def _sort_daily_utilisation_input(df: pd.DataFrame) -> pd.DataFrame:
    """Sort device observations before daily utilisation aggregation."""
    df = df.copy()
    df = df.sort_values(['device', 'date', 'time_local'])
    return df


def _aggregate_daily_utilization(df: pd.DataFrame) -> pd.DataFrame:
    """Count observed active and available slots for each device and day."""
    return df.groupby(['device', 'date'], as_index=False).agg(
        active_slots=('is_active', 'sum'),
        valid_slots=('valid', 'sum'),
        complete_slots=('_is_complete_slot', 'sum'),
    )


def _add_daily_utilization_derived_metrics(
    daily: pd.DataFrame,
    device_thresholds_kw: dict[str, float],
) -> pd.DataFrame:
    """Add derived daily utilisation metrics after aggregation."""
    daily = daily.copy()
    daily['expected_slots'] = daily['date'].map(lambda day: expected_slots_for_local_date(day))
    daily['power_coverage_ratio'] = daily_slot_coverage_ratio(daily['date'], daily['complete_slots'])
    daily['inactive_slots'] = (daily['valid_slots'] - daily['active_slots']).clip(lower=0)

    daily['active_minutes'] = daily['active_slots'] * 5
    daily['inactive_minutes'] = daily['inactive_slots'] * 5
    daily['valid_minutes'] = daily['valid_slots'] * 5

    daily['utilisation_rate'] = np.where(
        daily['valid_minutes'] > 0,
        daily['active_minutes'] / daily['valid_minutes'],
        np.nan,
    )
    daily['utilisation_rate_full_day'] = daily['active_minutes'] / (daily['expected_slots'] * 5)
    daily['threshold_kw'] = daily['device'].map(device_thresholds_kw)
    return daily


def _finalise_daily_utilization_output(daily: pd.DataFrame) -> pd.DataFrame:
    """Select and sort the final output columns for daily utilisation."""
    return daily[list(GOLD_UTILISATION_DAILY_COLUMNS)].sort_values(['date', 'device'])


# ----- functions for rolling n-day consumption calculation -----
def _build_gold_consumption_rolling_n_days(
    gold_daily_df: pd.DataFrame,
    n_days: int = ROLLING_WINDOW_DAYS,
) -> pd.DataFrame:
    """Build the `gold_consumption_rolling_30_days` table.

    Calculate smoothed n-day rolling energy trends and relative shares of the
    total. The current pipeline writes the 30-day output contract.
    """
    df = _prepare_rolling_n_days_input(gold_daily_df)
    df = _add_rolling_n_days_energy(df, n_days)
    df = _add_rolling_n_days_share_of_total(df)
    df = add_is_day_type_column(df, date_col='date')
    return _finalise_consumption_rolling_30_days_output(df)


def _prepare_rolling_n_days_input(gold_daily_df: pd.DataFrame) -> pd.DataFrame:
    """Prepare daily gold consumption input for rolling n-day calculations."""
    df = gold_daily_df.copy()
    df['date'] = pd.to_datetime(df['date'])
    return df.sort_values(['device', 'date'])


def _add_rolling_n_days_energy(df: pd.DataFrame, n_days: int) -> pd.DataFrame:
    """Add rolling n-day energy sums per device."""
    df = df.copy()
    df['rolling30_kwh'] = df.groupby('device')['daily_kwh'].transform(lambda s: s.rolling(n_days, min_periods=1).sum())
    return df


def _add_rolling_n_days_share_of_total(df: pd.DataFrame) -> pd.DataFrame:
    """Add rolling site shares where the site total is available."""
    df = df.copy()
    total_mask = df['device'] == TOTAL_DEVICE_LABEL

    if total_mask.any():
        total_rolling = df.loc[total_mask, ['date', 'rolling30_kwh']].rename(
            columns={'rolling30_kwh': 'rolling30_total_kwh'}
        )
        df = df.merge(total_rolling, on='date', how='left')
        df['rolling30_share_of_total'] = np.where(
            (df['rolling30_total_kwh'].notna()) & (df['rolling30_total_kwh'] > 0),
            df['rolling30_kwh'] / df['rolling30_total_kwh'],
            np.nan,
        )
        return df

    # Device and overlapping residue sums cannot substitute for measured site energy.
    df['rolling30_share_of_total'] = np.nan
    return df


def _finalise_consumption_rolling_30_days_output(df: pd.DataFrame) -> pd.DataFrame:
    """Select and sort the final output columns for rolling consumption."""
    return df[list(GOLD_CONSUMPTION_ROLLING_30_DAYS_COLUMNS)].sort_values(['date', 'device'])


# ----- shared usage-pattern context helper -----
def _add_usage_pattern_context_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Add shared weekday, day-type, and season context columns."""
    df = df.copy()
    df = add_weekday_columns(df, date_col='date')
    df = add_is_day_type_column(df, date_col='date')
    df = add_season_column(df, date_col='date')
    return df
