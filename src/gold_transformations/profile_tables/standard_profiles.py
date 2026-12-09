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

"""Build standard profile tables for the gold profile pipeline."""

import logging

import pandas as pd

from src.data_contracts.gold.profile_tables import (
    GOLD_PROFILE_CLASSIC_MONTH_COLUMNS,
    GOLD_PROFILE_CLASSIC_MONTH_TABLE,
    GOLD_PROFILE_DAILY_COLUMNS,
    GOLD_PROFILE_DAILY_TABLE,
    GOLD_PROFILE_INTERVAL_COLUMNS,
    GOLD_PROFILE_INTERVAL_TABLE,
    GOLD_PROFILE_TABLES_GROUP,
)
from src.gold_transformations.calendar_columns import (
    add_is_day_type_column,
    add_season_column,
    add_weekday_columns,
)
from src.gold_transformations.constants import TOTAL_DEVICE_LABEL
from src.gold_transformations.io import save_gold_table
from src.gold_transformations.table_utils import (
    EXCLUDED_DEVICE_TOTALS,
    RESIDUE_DEVICE_SPECS,
    calculate_group_residue_value,
    resample_from_15min,
)

logger = logging.getLogger('energy_pipeline.gold.profiles.standard')


def build_and_save_gold_standard_profile_tables(s_devices_df: pd.DataFrame) -> None:
    """Build and save interval, daily, and classic-month profile tables."""
    logger.debug('Building interval-based average profile table')
    df_profile_interval = _build_gold_profile_interval(s_devices_df)
    save_gold_table(df_profile_interval, GOLD_PROFILE_TABLES_GROUP, GOLD_PROFILE_INTERVAL_TABLE)

    logger.debug('Building average daily profile derived from interval profile')
    df_profile_daily = _build_gold_profile_daily_from_interval(df_profile_interval)
    save_gold_table(df_profile_daily, GOLD_PROFILE_TABLES_GROUP, GOLD_PROFILE_DAILY_TABLE)

    logger.debug('Building classic monthly profile derived from daily profile')
    df_profile_month = _build_gold_profile_classic_month_from_daily(df_profile_daily)
    save_gold_table(df_profile_month, GOLD_PROFILE_TABLES_GROUP, GOLD_PROFILE_CLASSIC_MONTH_TABLE)


# ----- functions for profile_interval calculation -----
def _build_gold_profile_interval(
    s_devices_df: pd.DataFrame,
) -> pd.DataFrame:
    """Build the `gold_profile_interval` table.

    Create average interval profiles across native and derived resolutions for
    each device and context combination. The function keeps clean intervals,
    derives weekday/day-type/season context, and aggregates average power and
    energy per interval.
    """
    df_clean = _prepare_interval_profile_input(s_devices_df)
    df_derived = _build_derived_profile_resolutions_from_15min(df_clean)
    df_all = pd.concat([df_clean, df_derived], ignore_index=True)
    df_all = _add_interval_profile_context_columns(df_all)
    return _aggregate_interval_profile(df_all)


def _prepare_interval_profile_input(
    s_devices_df: pd.DataFrame,
) -> pd.DataFrame:
    """Keep input rows explicitly marked free of aggregation gaps."""
    df = s_devices_df.copy()
    df['time_local'] = pd.to_datetime(df['time_local'])

    input_rows = len(df)
    df = df.loc[df['has_incomplete_input'].eq(False).fillna(False)].copy()
    logger.info('Profile input: retained %s/%s rows with no aggregation gaps', len(df), input_rows)
    return df


def _build_derived_profile_resolutions_from_15min(
    df_clean: pd.DataFrame,
) -> pd.DataFrame:
    """Build derived interval-profile resolutions from clean 15-minute data."""
    df_15 = df_clean[df_clean['resolution'] == '15min'].copy()

    df_30min = resample_from_15min(df_15, '30min', '30min', closed='left')
    df_1h = resample_from_15min(df_15, '1h', 'hourly', closed='left')

    logger.debug('Derived %s rows at 30-minute resolution and %s at 1-hour resolution', len(df_30min), len(df_1h))
    return pd.concat([df_30min, df_1h], ignore_index=True)


def _add_interval_profile_context_columns(
    df: pd.DataFrame,
) -> pd.DataFrame:
    """Add time- and calendar-context columns used by interval profiles."""
    df = df.copy()
    df['hour'] = df['time_local'].dt.hour
    df['minute'] = df['time_local'].dt.minute

    df = add_weekday_columns(df, date_col='time_local')
    df = add_is_day_type_column(df, date_col='time_local', inplace=False)
    df = add_season_column(df, date_col='time_local', inplace=False)
    return df


def _aggregate_interval_profile(
    df_all: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate enriched interval rows into the final profile table."""
    df_all = _filter_valid_interval_profile_rows(df_all)
    df_profile = _aggregate_interval_profile_metrics(df_all)
    df_profile = _add_interval_profile_derived_columns(df_profile)
    df_profile = _format_interval_profile_output(df_profile)
    logger.debug('Built interval profile table with %s rows', len(df_profile))
    return df_profile


def _filter_valid_interval_profile_rows(df_all: pd.DataFrame) -> pd.DataFrame:
    """Keep interval-profile rows with valid power values."""
    return df_all.loc[df_all['power_w'].notna()].copy()


def _aggregate_interval_profile_metrics(df_all: pd.DataFrame) -> pd.DataFrame:
    """Aggregate enriched interval rows to profile metrics."""
    return df_all.groupby(
        [
            'device',
            'resolution',
            'day_type',
            'weekday',
            'weekday_str',
            'hour',
            'minute',
            'season',
        ],
        as_index=False,
    ).agg(
        avg_power_w=('power_w', 'mean'),
        avg_energy_wh=('energy_wh', 'mean'),
        n_samples=('power_w', lambda s: s.notna().sum()),
    )


def _add_interval_profile_derived_columns(df_profile: pd.DataFrame) -> pd.DataFrame:
    """Add interval labels and kW/kWh conversions."""
    df_profile = df_profile.copy()
    df_profile['interval_time'] = (
        df_profile['hour'].astype(int).astype(str).str.zfill(2)
        + ':'
        + df_profile['minute'].astype(int).astype(str).str.zfill(2)
    )
    df_profile['avg_power_kw'] = df_profile['avg_power_w'] / 1000.0
    df_profile['avg_energy_kwh'] = df_profile['avg_energy_wh'] / 1000.0
    return df_profile


def _format_interval_profile_output(df_profile: pd.DataFrame) -> pd.DataFrame:
    """Select and sort the final interval profile output columns."""
    return df_profile[list(GOLD_PROFILE_INTERVAL_COLUMNS)].sort_values(
        ['resolution', 'weekday', 'device', 'interval_time']
    )


# ----- helper functions for daily/monthly profile construction -----
def _build_gold_profile_daily_from_interval(
    df_profile_intrvl: pd.DataFrame,
) -> pd.DataFrame:
    """Collapse interval-level average profiles into average daily profiles."""
    df = _prepare_profile_daily_input(df_profile_intrvl)
    df_daily = _aggregate_profile_daily_energy(df)
    df_daily = _add_profile_daily_device_totals(df_daily)
    df_daily = _append_profile_daily_residue_rows(df_daily)
    return _finalise_profile_daily_output(df_daily)


def _prepare_profile_daily_input(
    df_profile_intrvl: pd.DataFrame,
) -> pd.DataFrame:
    """Prepare interval-profile input for average daily profile aggregation."""
    df = df_profile_intrvl.copy()
    if 'resolution' in df.columns:
        df = df[df['resolution'] == '15min'].copy()
    return df


def _aggregate_profile_daily_energy(
    df: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate interval-level averages to daily-profile rows."""
    group_cols = ['device', 'season', 'day_type', 'weekday', 'weekday_str']
    df_daily = df.groupby(group_cols, as_index=False).agg(
        avg_daily_energy_kwh=('avg_energy_kwh', 'sum'),
        n_intervals=('avg_energy_kwh', 'size'),
    )
    df_daily['avg_daily_power_kw'] = df_daily['avg_daily_energy_kwh'] / 24.0
    return df_daily


def _add_profile_daily_device_totals(
    df_daily: pd.DataFrame,
) -> pd.DataFrame:
    """Add device-total and share-of-device metrics for daily profiles."""
    df_daily = df_daily.copy()
    base_mask = ~df_daily['device'].isin(EXCLUDED_DEVICE_TOTALS)
    df_daily['devices_total_avg_daily_energy_kwh'] = pd.NA

    total_group = ['season', 'day_type', 'weekday']
    df_daily.loc[base_mask, 'devices_total_avg_daily_energy_kwh'] = (
        df_daily.loc[base_mask].groupby(total_group)['avg_daily_energy_kwh'].transform('sum')
    )

    total_col = 'devices_total_avg_daily_energy_kwh'
    # Mask zero before division: object-backed zero denominators otherwise raise.
    df_daily['device_share_of_devices_daily_pct'] = df_daily['avg_daily_energy_kwh'] / df_daily[total_col].where(
        df_daily[total_col].ne(0)
    )
    df_daily.loc[
        df_daily[total_col].isna() | (df_daily[total_col] == 0),
        'device_share_of_devices_daily_pct',
    ] = pd.NA
    return df_daily


def _append_profile_daily_residue_rows(
    df_daily: pd.DataFrame,
) -> pd.DataFrame:
    """Append synthetic residue rows to the average daily profile table."""
    residue_rows = []
    key_cols = ['season', 'day_type', 'weekday', 'weekday_str']

    for _, grp in df_daily.groupby(key_cols):
        total_row = grp.loc[grp['device'] == TOTAL_DEVICE_LABEL]
        if total_row.empty:
            continue

        total_val = float(total_row['avg_daily_energy_kwh'].iloc[0])
        base_payload = {
            'season': grp['season'].iloc[0],
            'day_type': grp['day_type'].iloc[0],
            'weekday': grp['weekday'].iloc[0],
            'weekday_str': grp['weekday_str'].iloc[0],
            'n_intervals': int(total_row['n_intervals'].iloc[0]),
            'devices_total_avg_daily_energy_kwh': pd.NA,
            'device_share_of_devices_daily_pct': pd.NA,
        }

        residue_rows.extend(_build_profile_daily_residue_rows_for_group(grp, total_val, base_payload))

    if not residue_rows:
        return df_daily

    df_residues = pd.DataFrame(residue_rows)
    return pd.concat([df_daily, df_residues], ignore_index=True)


def _build_profile_daily_residue_rows_for_group(
    grp: pd.DataFrame,
    total_val: float,
    base_payload: dict,
) -> list[dict]:
    """Build all synthetic average-daily-profile residue rows for one group."""
    residue_rows = []

    for residue_name, source_label in RESIDUE_DEVICE_SPECS:
        residue_val = calculate_group_residue_value(grp, total_val, source_label, 'avg_daily_energy_kwh')
        row = base_payload.copy()
        row['device'] = residue_name
        row['avg_daily_energy_kwh'] = residue_val
        row['avg_daily_power_kw'] = residue_val / 24.0
        residue_rows.append(row)

    return residue_rows


def _finalise_profile_daily_output(
    df_daily: pd.DataFrame,
) -> pd.DataFrame:
    """Select and sort the final average daily profile output columns."""
    return df_daily[list(GOLD_PROFILE_DAILY_COLUMNS)].sort_values(['season', 'weekday', 'device'])


def _build_gold_profile_classic_month_from_daily(
    df_profile_daily: pd.DataFrame,
    month_days: float = 30.436875,
) -> pd.DataFrame:
    """Build a classic synthetic month profile from average daily profiles."""
    df = _prepare_profile_month_input(df_profile_daily)
    df_month = _aggregate_profile_month_daytype_averages(df)
    df_month = _add_profile_month_scaling_columns(df_month, month_days)
    df_month = _add_profile_month_device_totals(df_month)
    return _finalise_profile_month_output(df_month)


def _prepare_profile_month_input(
    df_profile_daily: pd.DataFrame,
) -> pd.DataFrame:
    """Prepare average daily profiles for classic-month construction."""
    df = df_profile_daily.copy()
    df['is_weekend'] = df['weekday'] >= 5
    return df


def _aggregate_profile_month_daytype_averages(
    df: pd.DataFrame,
) -> pd.DataFrame:
    """Aggregate class means without replacing missing weekday/weekend evidence."""
    key_cols = ['device', 'season']
    named_residues = {name for name, label in RESIDUE_DEVICE_SPECS if label is not None}
    classes = df.groupby(key_cols + ['is_weekend'])['avg_daily_energy_kwh']
    complete_class = classes.transform('count').eq(classes.transform('size'))
    df = df.copy()
    df.loc[df['device'].isin(named_residues) & ~complete_class, 'avg_daily_energy_kwh'] = float('nan')

    workday = (
        df[~df['is_weekend']]
        .groupby(key_cols, as_index=False)['avg_daily_energy_kwh']
        .mean()
        .rename(columns={'avg_daily_energy_kwh': 'avg_workday_daily_energy_kwh'})
    )

    weekend = (
        df[df['is_weekend']]
        .groupby(key_cols, as_index=False)['avg_daily_energy_kwh']
        .mean()
        .rename(columns={'avg_daily_energy_kwh': 'avg_weekend_daily_energy_kwh'})
    )

    return pd.merge(workday, weekend, how='outer', on=key_cols)


def _add_profile_month_scaling_columns(
    df_month: pd.DataFrame,
    month_days: float,
) -> pd.DataFrame:
    """Add classic-month scaling columns and derived monthly energy metrics."""
    df_month = df_month.copy()
    workday_fraction = 5.0 / 7.0
    weekend_fraction = 2.0 / 7.0
    workday_days = month_days * workday_fraction
    weekend_days = month_days * weekend_fraction

    df_month['month_days'] = month_days
    df_month['workday_days'] = workday_days
    df_month['weekend_days'] = weekend_days
    df_month['profile_month_kwh'] = (
        df_month['avg_workday_daily_energy_kwh'] * workday_days
        + df_month['avg_weekend_daily_energy_kwh'] * weekend_days
    )
    df_month['avg_month_daily_energy_kwh'] = df_month['profile_month_kwh'] / month_days
    return df_month


def _add_profile_month_device_totals(
    df_month: pd.DataFrame,
) -> pd.DataFrame:
    """Add monthly totals/shares only when every present device has a known month."""
    df_month = df_month.copy()
    base_mask = ~df_month['device'].isin(EXCLUDED_DEVICE_TOTALS)
    df_month['devices_total_profile_month_kwh'] = pd.NA

    total_group = ['season']
    device_months = df_month.loc[base_mask].groupby(total_group)['profile_month_kwh']
    complete_totals = device_months.transform('count').eq(device_months.transform('size'))
    df_month.loc[base_mask, 'devices_total_profile_month_kwh'] = device_months.transform('sum').where(complete_totals)

    total_col = 'devices_total_profile_month_kwh'
    # Mask zero before division: object-backed zero denominators otherwise raise.
    df_month['device_share_of_devices_month_pct'] = df_month['profile_month_kwh'] / df_month[total_col].where(
        df_month[total_col].ne(0)
    )
    df_month.loc[
        df_month[total_col].isna() | (df_month[total_col] == 0),
        'device_share_of_devices_month_pct',
    ] = pd.NA
    return df_month


def _finalise_profile_month_output(
    df_month: pd.DataFrame,
) -> pd.DataFrame:
    """Select and sort the final classic-month profile output columns."""
    return df_month[list(GOLD_PROFILE_CLASSIC_MONTH_COLUMNS)].sort_values(['season', 'device'])
