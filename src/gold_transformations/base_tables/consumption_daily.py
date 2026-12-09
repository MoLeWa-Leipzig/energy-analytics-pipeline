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

"""Build daily consumption summary tables for the split gold base pipeline."""

import logging

import pandas as pd

from src.data_contracts.gold.base_tables import (
    GOLD_BASE_TABLES_GROUP,
    GOLD_CONSUMPTION_COMPARISON_DAYS_TABLE,
    GOLD_CONSUMPTION_DAILY_COLUMNS,
    GOLD_CONSUMPTION_DAILY_TABLE,
)
from src.gold_transformations.calendar_columns import (
    add_is_day_type_column,
    add_month_str,
    add_season_column,
    add_weekday_columns,
)
from src.gold_transformations.constants import (
    SILVER_SINGLE_DEVICE_FOLDER_BY_GOLD_LABEL,
    TOTAL_DEVICE_LABEL,
)
from src.gold_transformations.io import save_gold_table
from src.gold_transformations.table_utils import (
    RESIDUE_DEVICE_SPECS,
    calculate_group_residue_value,
)
from src.quality_metrics import (
    complete_interval_mask,
    daily_slot_coverage_ratio,
    exceeds_daily_missing_minutes,
    reporting_start,
    valid_local_time_mask,
)

logger = logging.getLogger('energy_pipeline.gold.base.daily')

COMPARISON_DEVICES = {TOTAL_DEVICE_LABEL, *SILVER_SINGLE_DEVICE_FOLDER_BY_GOLD_LABEL}


def build_and_save_gold_consumption_daily(s_devices_df: pd.DataFrame) -> None:
    """Save daily consumption and its shared device comparison calendar."""
    logger.debug('Building daily consumption table')
    daily_rows = _build_daily_consumption_rows(s_devices_df)
    df_consumption_daily = _finalise_consumption_daily_output(daily_rows)
    comparison_days = _build_consumption_comparison_days(daily_rows)
    save_gold_table(df_consumption_daily, GOLD_BASE_TABLES_GROUP, GOLD_CONSUMPTION_DAILY_TABLE)
    save_gold_table(comparison_days, GOLD_BASE_TABLES_GROUP, GOLD_CONSUMPTION_COMPARISON_DAYS_TABLE)


def _build_gold_consumption_daily(
    s_devices_df: pd.DataFrame,
) -> pd.DataFrame:
    """Build the standalone daily consumption table."""
    return _finalise_consumption_daily_output(_build_daily_consumption_rows(s_devices_df))


def _build_daily_consumption_rows(s_devices_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate and enrich daily rows before selecting the export columns."""
    devices = _prepare_consumption_daily_input(s_devices_df)
    dev_daily = _aggregate_daily_device_consumption(devices)
    dev_daily = _add_daily_share_of_total(dev_daily)
    dev_daily = _append_daily_residue_rows(dev_daily)
    return _add_daily_calendar_columns(dev_daily)


def _prepare_consumption_daily_input(
    s_devices_df: pd.DataFrame,
) -> pd.DataFrame:
    """Validate and prepare silver device input for daily consumption aggregation."""
    devices = s_devices_df.copy()

    required_columns = ['time_local', 'device', 'energy_wh', 'has_incomplete_input', 'is_low_coverage_day']
    missing_columns = [col for col in required_columns if col not in devices.columns]
    if missing_columns:
        raise ValueError(f's_devices_df is missing required columns: {missing_columns}')

    devices = devices.rename(columns={'time_local': 'timestamp_local'})
    devices['date'] = reporting_start(devices['timestamp_local'], 5).dt.date
    devices['_valid_energy_slot'] = complete_interval_mask(
        devices['energy_wh'], devices['has_incomplete_input']
    ) & valid_local_time_mask(devices['timestamp_local'])
    devices['is_low_coverage_day'] = devices['is_low_coverage_day'].astype('boolean')
    return devices


def _aggregate_daily_device_consumption(
    devices: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate prepared device input to one daily row per device."""
    dev_daily = devices.groupby(['device', 'date'], as_index=False).agg(
        daily_kwh=('energy_wh', lambda s: s.sum(min_count=1) / 1000.0),
        n_samples=('_valid_energy_slot', 'sum'),
        is_low_coverage_day=('is_low_coverage_day', lambda flags: flags.any(skipna=False)),
    )

    dev_daily['energy_coverage_ratio'] = daily_slot_coverage_ratio(dev_daily['date'], dev_daily['n_samples'])
    full_day_shortfall = exceeds_daily_missing_minutes(dev_daily['date'], dev_daily['n_samples'])
    dev_daily['is_low_coverage_day'] = dev_daily['is_low_coverage_day'].astype('boolean') | full_day_shortfall
    return dev_daily


def _build_consumption_comparison_days(daily_rows: pd.DataFrame) -> pd.DataFrame:
    """Select the same daily population for the site, devices and their remainder."""
    residue_devices = {name for name, _ in RESIDUE_DEVICE_SPECS}
    source_rows = ~daily_rows['device'].isin(residue_devices)
    source_columns = ['date', 'device', 'daily_kwh', 'is_low_coverage_day']
    sources = daily_rows.loc[source_rows, source_columns].copy()
    sources['_eligible'] = (
        sources['device'].isin(COMPARISON_DEVICES)
        & sources['daily_kwh'].notna()
        & sources['is_low_coverage_day'].eq(False).fillna(False)
    )
    by_date = sources.groupby('date').agg(
        n_devices=('device', 'size'),
        all_eligible=('_eligible', 'all'),
    )
    eligible = by_date['n_devices'].eq(len(COMPARISON_DEVICES)) & by_date['all_eligible']
    return eligible.rename('is_device_comparison_day').reset_index()


def _add_daily_share_of_total(
    dev_daily: pd.DataFrame,
) -> pd.DataFrame:
    """Add daily shares; a zero site-energy denominator leaves the share unknown."""
    dev_daily = dev_daily.copy()
    total_daily = dev_daily.loc[dev_daily['device'] == TOTAL_DEVICE_LABEL]
    total_kwh_by_date = total_daily.set_index('date')['daily_kwh']
    dev_daily['total_kwh'] = dev_daily['date'].map(total_kwh_by_date)
    dev_daily['share_of_total'] = dev_daily['daily_kwh'] / dev_daily['total_kwh'].where(dev_daily['total_kwh'].ne(0))

    is_total = dev_daily['device'] == TOTAL_DEVICE_LABEL
    dev_daily.loc[is_total & dev_daily['total_kwh'].gt(0), 'share_of_total'] = 1.0
    return dev_daily.drop(columns=['total_kwh'])


def _append_daily_residue_rows(
    dev_daily: pd.DataFrame,
) -> pd.DataFrame:
    """Append synthetic residue device rows to the daily consumption table."""
    residue_rows = []

    for current_date, grp in dev_daily.groupby('date'):
        total_row = grp.loc[grp['device'] == TOTAL_DEVICE_LABEL]
        if total_row.empty:
            continue

        total_val = float(total_row['daily_kwh'].iloc[0])
        base_payload = {
            'date': current_date,
            'is_low_coverage_day': total_row['is_low_coverage_day'].iloc[0],
            'energy_coverage_ratio': float(total_row['energy_coverage_ratio'].iloc[0]),
            'n_samples': int(total_row['n_samples'].iloc[0]),
        }

        residue_rows.extend(_build_daily_residue_rows_for_group(grp, total_val, base_payload))

    if not residue_rows:
        return dev_daily

    df_residues = pd.DataFrame(residue_rows)
    return pd.concat([dev_daily, df_residues], ignore_index=True)


def _build_daily_residue_rows_for_group(
    grp: pd.DataFrame,
    total_val: float,
    base_payload: dict,
) -> list[dict]:
    """Build all synthetic daily residue rows for one date group."""
    residue_rows = []

    for residue_name, source_label in RESIDUE_DEVICE_SPECS:
        residue_val = calculate_group_residue_value(grp, total_val, source_label, 'daily_kwh')
        row = base_payload.copy()
        row['device'] = residue_name
        row['daily_kwh'] = residue_val
        row['share_of_total'] = residue_val / total_val if total_val > 0 else pd.NA
        residue_rows.append(row)

    return residue_rows


def _add_daily_calendar_columns(
    dev_daily: pd.DataFrame,
) -> pd.DataFrame:
    """Add calendar and seasonal context columns to daily consumption rows."""
    dev_daily = dev_daily.copy()
    dev_daily['date'] = pd.to_datetime(dev_daily['date'])
    dev_daily['year'] = dev_daily['date'].dt.year
    dev_daily['month'] = dev_daily['date'].dt.month
    dev_daily = add_month_str(dev_daily, date_col='date', inplace=False)
    dev_daily = add_weekday_columns(dev_daily, date_col='date', inplace=False)
    dev_daily = add_is_day_type_column(dev_daily, date_col='date', inplace=False)
    dev_daily = add_season_column(dev_daily, date_col='date', inplace=False)

    dev_daily = dev_daily.sort_values(['season', 'year', 'date', 'device']).reset_index(drop=True)
    dev_daily['day_of_season'] = dev_daily.groupby(['season', 'year'])['date'].rank(method='dense').astype(int)
    return dev_daily


def _finalise_consumption_daily_output(
    dev_daily: pd.DataFrame,
) -> pd.DataFrame:
    """Select and sort the final daily consumption output columns."""
    dev_daily = dev_daily[list(GOLD_CONSUMPTION_DAILY_COLUMNS)]
    return dev_daily.sort_values(['date', 'device']).reset_index(drop=True)
