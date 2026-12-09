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

"""Build gold-layer domain tables for heat pump and PV alignment analysis.

This module quantifies how much heat pump energy occurs during PV production,
outside PV production, and during intervals with missing PV information.
"""

import logging
from typing import Optional

import numpy as np
import pandas as pd

from src.data_contracts.gold.domain_tables import (
    GOLD_HEAT_PUMP_PV_ALIGNMENT_GROUP,
    GOLD_HP_PV_ALIGNMENT_DAILY_COLUMNS,
    GOLD_HP_PV_ALIGNMENT_DAILY_TABLE,
)
from src.gold_transformations.calendar_columns import add_is_day_type_column, add_season_column
from src.gold_transformations.constants import (
    HEAT_PUMP_DEVICE_LABEL,
    WORKDAY_LABEL,
)
from src.gold_transformations.domain_tables.device_statistics.activity import (
    estimate_device_thresholds,
    require_device_threshold_keys,
)
from src.gold_transformations.io import read_all_silver_devices, read_silver_solar, save_gold_table
from src.quality_metrics import (
    complete_interval_mask,
    daily_slot_coverage_ratio,
    has_missing_pv_data,
    reporting_start,
    valid_local_time_mask,
)

logger = logging.getLogger('energy_pipeline.gold.hp')

DEFAULT_PV_THRESHOLD_KW = 0.10
INTERVAL_MINUTES = 5
INTERVAL_HOURS = INTERVAL_MINUTES / 60.0


# ----- top-level heat pump/PV alignment table build -----
def build_gold_heat_pump_pv_alignment_tables() -> None:
    """Build and save the gold heat pump/PV alignment tables."""
    logger.info('Building Gold heat pump/PV alignment')

    s_devices_df = read_all_silver_devices(resolutions=['5min'], including_total=False)
    s_devices_df = s_devices_df.loc[s_devices_df['device'] == HEAT_PUMP_DEVICE_LABEL].copy()

    logger.debug('Reading 5-minute Silver solar production')
    s_pv_df = read_silver_solar(resolutions=['5min'])

    logger.debug('Calculating daily heat pump and PV alignment')
    df_hp_alignment = _build_gold_hp_pv_alignment_daily(s_devices_df, s_pv_df)
    save_gold_table(df_hp_alignment, GOLD_HEAT_PUMP_PV_ALIGNMENT_GROUP, GOLD_HP_PV_ALIGNMENT_DAILY_TABLE)

    logger.debug('Finished Gold heat pump/PV alignment build')


# ----- functions for heat pump PV alignment calculation -----
def _build_gold_hp_pv_alignment_daily(
    s_devices_df: pd.DataFrame,
    s_pv_df: pd.DataFrame,
    pv_threshold_kw: float = DEFAULT_PV_THRESHOLD_KW,
    device_thresholds_kw: Optional[dict[str, float]] = None,
) -> pd.DataFrame:
    """Build the `gold_hp_pv_alignment_daily` table.

    Compute daily alignment metrics between heat pump consumption and PV
    production, including during-PV energy, outside-PV energy, and peak power
    outside PV windows.
    None estimates device thresholds; an explicit map must cover every input device.
    """
    hp = _prepare_heat_pump_alignment_input(s_devices_df, device_thresholds_kw)
    hp_daily = _build_heat_pump_daily_summary(hp)

    pv_5min = _prepare_pv_alignment_input(s_pv_df)
    pv_daily = _build_pv_daily_summary(pv_5min)

    hp_align = _build_hp_pv_alignment_frame(hp, pv_5min)
    hp_align = _classify_hp_pv_alignment_intervals(hp_align, pv_threshold_kw)
    hp_align_daily = _aggregate_hp_pv_alignment_daily(hp_align)

    daily = _combine_hp_pv_daily_tables(hp_daily, pv_daily, hp_align_daily)
    daily = _add_hp_alignment_ratio(daily)
    daily = _add_hp_alignment_context_columns(daily)
    return _finalise_hp_alignment_output(daily)


def _prepare_heat_pump_alignment_input(
    s_devices_df: pd.DataFrame,
    device_thresholds_kw: Optional[dict[str, float]],
) -> pd.DataFrame:
    """Prepare heat pump rows for daily PV-alignment calculations."""
    hp = s_devices_df.copy()
    if 'has_incomplete_input' not in hp.columns:
        raise ValueError('Heat-pump input is missing has_incomplete_input.')
    hp['time_local'] = pd.to_datetime(hp['time_local'])
    hp['date'] = reporting_start(hp['time_local'], 5).dt.date
    hp['valid_hp'] = hp['power_kw'].notna()
    hp['_is_complete_hp_slot'] = complete_interval_mask(
        hp['power_kw'], hp['has_incomplete_input']
    ) & valid_local_time_mask(hp['time_local'])

    if device_thresholds_kw is None:
        device_thresholds_kw = estimate_device_thresholds(hp)
    else:
        require_device_threshold_keys(hp, device_thresholds_kw)

    hp['threshold_kw'] = hp['device'].map(device_thresholds_kw)
    hp['hp_is_on'] = hp['valid_hp'] & (hp['power_kw'] >= hp['threshold_kw'])
    hp['hp_energy_kwh'] = np.where(
        hp['valid_hp'],
        hp['energy_kwh'].clip(lower=0),
        np.nan,
    )
    return hp


def _build_heat_pump_daily_summary(hp: pd.DataFrame) -> pd.DataFrame:
    """Aggregate prepared heat pump rows to daily totals and coverage."""
    hp_daily = hp.groupby('date', as_index=False).agg(
        hp_daily_kwh=('hp_energy_kwh', 'sum'),
        hp_complete_slots=('_is_complete_hp_slot', 'sum'),
    )
    hp_daily['hp_coverage_ratio'] = daily_slot_coverage_ratio(hp_daily['date'], hp_daily['hp_complete_slots'])
    return hp_daily


def _prepare_pv_alignment_input(s_pv_df: pd.DataFrame) -> pd.DataFrame:
    """Prepare aggregated 5-minute PV data for HP alignment calculations."""
    pv = s_pv_df.copy()
    pv['time_local'] = pd.to_datetime(pv['time_local'])
    pv['pv_power_kw'] = pv['power_kw'].clip(lower=0)
    pv['valid_pv'] = pv['pv_power_kw'].notna() & valid_local_time_mask(pv['time_local'])
    pv['pv_power_kw'] = pv['pv_power_kw'].where(pv['valid_pv'])

    pv_5min = pv.groupby('time_local', as_index=False).agg(
        pv_power_kw=('pv_power_kw', lambda values: values.sum(min_count=len(values))),
        valid_pv=('valid_pv', 'all'),
    )
    pv_5min['pv_energy_kwh'] = np.where(
        pv_5min['valid_pv'],
        pv_5min['pv_power_kw'] * INTERVAL_HOURS,
        np.nan,
    )
    pv_5min['date'] = reporting_start(pv_5min['time_local'], 5).dt.date
    return pv_5min


def _build_pv_daily_summary(pv_5min: pd.DataFrame) -> pd.DataFrame:
    """Aggregate prepared 5-minute PV rows to daily totals and coverage."""
    pv_daily = pv_5min.groupby('date', as_index=False).agg(
        pv_daily_kwh=('pv_energy_kwh', 'sum'),
        pv_valid_slots=('valid_pv', 'sum'),
    )
    pv_daily['pv_coverage_ratio'] = daily_slot_coverage_ratio(pv_daily['date'], pv_daily['pv_valid_slots'])
    return pv_daily


def _build_hp_pv_alignment_frame(hp: pd.DataFrame, pv_5min: pd.DataFrame) -> pd.DataFrame:
    """Merge prepared heat pump and PV rows at the 5-minute interval level."""
    return hp[['time_local', 'date', 'power_kw', 'hp_energy_kwh', 'hp_is_on']].merge(
        pv_5min[['time_local', 'pv_power_kw']],
        on='time_local',
        how='left',
    )


def _classify_hp_pv_alignment_intervals(
    hp_align: pd.DataFrame,
    pv_threshold_kw: float,
) -> pd.DataFrame:
    """Classify heat pump energy into during-PV, outside-PV, and PV-unknown buckets."""
    hp_align = hp_align.copy()
    hp_align['pv_is_nan'] = hp_align['pv_power_kw'].isna()

    cond_known = ~hp_align['pv_is_nan']
    cond_pv = cond_known & (hp_align['pv_power_kw'] >= pv_threshold_kw)
    cond_no_pv = cond_known & (hp_align['pv_power_kw'] < pv_threshold_kw)

    hp_align['hp_energy_during_pv'] = np.where(cond_pv, hp_align['hp_energy_kwh'], 0.0)
    hp_align['hp_energy_outside_pv'] = np.where(cond_no_pv, hp_align['hp_energy_kwh'], 0.0)
    hp_align['hp_energy_pv_unknown'] = np.where(hp_align['pv_is_nan'], hp_align['hp_energy_kwh'], 0.0)
    hp_align['hp_power_outside_pv'] = np.where(
        cond_no_pv & hp_align['hp_is_on'],
        hp_align['power_kw'],
        np.nan,
    )
    return hp_align


def _aggregate_hp_pv_alignment_daily(hp_align: pd.DataFrame) -> pd.DataFrame:
    """Aggregate classified HP-PV interval rows to daily alignment metrics."""
    return hp_align.groupby('date', as_index=False).agg(
        hp_kwh_during_pv=('hp_energy_during_pv', 'sum'),
        hp_kwh_outside_pv=('hp_energy_outside_pv', 'sum'),
        hp_kwh_pv_unknown=('hp_energy_pv_unknown', 'sum'),
        hp_peak_outside_pv_kw=('hp_power_outside_pv', 'max'),
        has_missing_pv_data=('pv_power_kw', has_missing_pv_data),
    )


def _combine_hp_pv_daily_tables(
    hp_daily: pd.DataFrame,
    pv_daily: pd.DataFrame,
    hp_align_daily: pd.DataFrame,
) -> pd.DataFrame:
    """Combine daily HP totals, PV totals, and alignment metrics."""
    return hp_daily.merge(pv_daily[['date', 'pv_daily_kwh', 'pv_coverage_ratio']], on='date', how='left').merge(
        hp_align_daily, on='date', how='left'
    )


def _add_hp_alignment_ratio(daily: pd.DataFrame) -> pd.DataFrame:
    """Add the share of daily heat pump energy that occurs during PV production."""
    daily = daily.copy()
    daily['hp_alignment_ratio'] = np.where(
        daily['hp_daily_kwh'] > 0,
        daily['hp_kwh_during_pv'] / daily['hp_daily_kwh'],
        np.nan,
    )
    return daily


def _add_hp_alignment_context_columns(daily: pd.DataFrame) -> pd.DataFrame:
    """Add season and workday context columns to daily HP alignment rows."""
    daily = daily.copy()
    daily['date'] = pd.to_datetime(daily['date'])
    daily = add_season_column(daily, date_col='date')
    daily = add_is_day_type_column(daily, date_col='date')
    daily['is_workday'] = daily['day_type'] == WORKDAY_LABEL
    return daily.drop(columns=['day_type'])


def _finalise_hp_alignment_output(daily: pd.DataFrame) -> pd.DataFrame:
    """Select and sort the final output columns for daily HP-PV alignment."""
    return daily[list(GOLD_HP_PV_ALIGNMENT_DAILY_COLUMNS)].sort_values('date')
