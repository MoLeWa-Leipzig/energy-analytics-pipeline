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

"""Solar merge helpers for the Vattenfall consumption preprocessing pipeline.

This module enriches imported-grid 5-minute data with matching solar production,
builds a hierarchical total-consumption profile from importing intervals, and
uses that profile to estimate total consumption, self-consumption, and export
for intervals without grid import.
"""

import logging
from pathlib import Path
from typing import Any, Optional, Union

import numpy as np
import pandas as pd

from src.data_contracts.output_labels import OUTPUT_LABELS
from src.data_contracts.silver.common import TIME_LOCAL_COLUMN
from src.pipeline_logging import display_log_path
from src.project_paths import HOLIDAYS_PATH
from src.silver_transformations.main_consumption.io import read_holiday_dates

logger = logging.getLogger('energy_pipeline.site.solar')

PROFILE_COLUMNS = OUTPUT_LABELS['profile_columns']
WEEKDAY_COLUMN = PROFILE_COLUMNS['weekday']
HOUR_COLUMN = PROFILE_COLUMNS['hour']
MINUTE_COLUMN = PROFILE_COLUMNS['minute']
HOLIDAY_COLUMN = PROFILE_COLUMNS['holiday']
DAY_TYPE_COLUMN = PROFILE_COLUMNS['day_type']
DAY_TYPES = OUTPUT_LABELS['day_types']


def _read_solar_5min_csv(solar_5min_csv: Union[str, Path]) -> pd.DataFrame:
    """Read a 5-minute solar CSV and standardise the energy and power column names."""
    logger.debug(f'Reading solar 5-minute reference file: {display_log_path(solar_5min_csv)}')
    solar_df = pd.read_csv(solar_5min_csv)
    source_time_col = TIME_LOCAL_COLUMN if TIME_LOCAL_COLUMN in solar_df.columns else 'timestamp'
    solar_df['timestamp'] = pd.to_datetime(solar_df[source_time_col], errors='coerce')
    solar_df = solar_df.dropna(subset=['timestamp']).sort_values('timestamp')

    if 'energy_kwh' not in solar_df.columns or 'power_kw' not in solar_df.columns:
        raise ValueError(f"Solar file must contain 'energy_kwh' and 'power_kw'. Columns: {list(solar_df.columns)}")

    result_df = solar_df[['timestamp', 'energy_kwh', 'power_kw']].rename(
        columns={
            'energy_kwh': 'solar_energy_kwh',
            'power_kw': 'solar_power_kw',
        }
    )
    logger.debug(f'Loaded {len(result_df):,} valid 5-minute solar rows.')
    return result_df


def _add_daytype_time_cols(reference_df: pd.DataFrame, holidays_csv: Union[str, Path]) -> pd.DataFrame:
    """Add weekday, hour, minute, holiday, and day-type helper columns."""
    updated_df = reference_df.copy()
    timestamps = pd.to_datetime(updated_df['timestamp'], errors='coerce')
    updated_df[WEEKDAY_COLUMN] = timestamps.dt.dayofweek.astype(int)
    updated_df[HOUR_COLUMN] = timestamps.dt.hour.astype(int)
    updated_df[MINUTE_COLUMN] = timestamps.dt.minute.astype(int)

    holiday_dates = read_holiday_dates(holidays_csv)

    updated_df[HOLIDAY_COLUMN] = timestamps.dt.date.isin(holiday_dates)
    is_workday = (updated_df[WEEKDAY_COLUMN] < 5) & (~updated_df[HOLIDAY_COLUMN])
    updated_df[DAY_TYPE_COLUMN] = np.where(is_workday, DAY_TYPES['workday'], DAY_TYPES['weekend_or_holiday'])
    return updated_df


def _write_profile_report(profile: dict[str, Any], reference_rows: int, report_path: Union[str, Path]) -> None:
    """Save existing profile statistics and buckets without changing their values."""
    path = Path(report_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    labels = OUTPUT_LABELS['profile_report']
    lines = [
        labels['title'],
        f'{labels["reference_rows"]}: {reference_rows}',
        f'{labels["weekday_groups"]}: {len(profile["by_tag"])}',
        f'{labels["day_type_groups"]}: {len(profile["by_daytype"])}',
        f'{labels["overall_median"]}: {profile["overall"]:.6f}',
        f'{labels["minimum_samples"]}: {profile["min_samples"]}',
        '',
        labels['weekday_table'],
        profile['by_tag'].to_string(index=False),
        '',
        labels['day_type_table'],
        profile['by_daytype'].to_string(index=False),
    ]
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _build_total_consumption_profile(
    reference_df: pd.DataFrame,
    import_energy_col: str = 'imported_energy_kwh',
    solar_energy_col: str = 'solar_energy_kwh',
    min_samples: int = 8,
    holidays_csv: Union[str, Path] = HOLIDAYS_PATH,
    report_path: Optional[Union[str, Path]] = None,
) -> dict[str, Any]:
    """Build a hierarchical median profile for total site consumption.

    Training rows are intervals with positive grid import. For these rows the
    approximation is:
        total_proxy = imported_energy + solar_energy

    Fallback priority:
    1. weekday + hour + minute
    2. day type + hour + minute
    3. overall median

    An optional report saves the existing statistics/buckets before its log
    reference. Report-write failures propagate; the returned mapping is unchanged.
    """
    logger.debug('Building hierarchical total-consumption profile from importing intervals')
    enriched_df = _add_daytype_time_cols(reference_df, holidays_csv)
    training_df = enriched_df[enriched_df[import_energy_col].astype(float) > 0].copy()
    training_df['total_proxy_kwh'] = training_df[import_energy_col].astype(float) + training_df[
        solar_energy_col
    ].astype(float)

    by_tag_df = (
        training_df.groupby([WEEKDAY_COLUMN, HOUR_COLUMN, MINUTE_COLUMN])['total_proxy_kwh']
        .agg(['median', 'count'])
        .reset_index()
        .rename(columns={'median': 'profile_kwh', 'count': 'n'})
    )

    by_daytype_df = (
        training_df.groupby([DAY_TYPE_COLUMN, HOUR_COLUMN, MINUTE_COLUMN])['total_proxy_kwh']
        .agg(['median', 'count'])
        .reset_index()
        .rename(columns={'median': 'profile_kwh', 'count': 'n'})
    )

    overall_median = float(training_df['total_proxy_kwh'].median()) if len(training_df) else 0.0

    profile = {
        'by_tag': by_tag_df,
        'by_daytype': by_daytype_df,
        'overall': overall_median,
        'min_samples': int(min_samples),
    }
    if report_path is not None:
        _write_profile_report(profile, len(training_df), report_path)
        logger.info('Profile diagnostics (%s reference rows): %s', len(training_df), display_log_path(report_path))
    else:
        logger.debug(
            'Profile reference rows: %s; weekday buckets: %s; day-type buckets: %s; overall median: %.6f kWh',
            len(training_df),
            len(by_tag_df),
            len(by_daytype_df),
            overall_median,
        )
    return profile


def _estimate_total_from_profile(
    reference_df: pd.DataFrame,
    profile: dict[str, Any],
    holidays_csv: Union[str, Path],
) -> pd.Series:
    """Estimate total consumption from the hierarchical profile fallback logic."""
    original_index = reference_df.index
    enriched_df = _add_daytype_time_cols(reference_df, holidays_csv).reset_index(drop=True)

    tag_level_df = enriched_df.merge(
        profile['by_tag'],
        on=[WEEKDAY_COLUMN, HOUR_COLUMN, MINUTE_COLUMN],
        how='left',
    )
    use_tag_level = tag_level_df['n'].fillna(0).astype(int) >= int(profile['min_samples'])
    estimated_total = tag_level_df['profile_kwh'].where(use_tag_level, np.nan)

    missing_mask = estimated_total.isna()
    if missing_mask.any():
        daytype_level_df = enriched_df.loc[missing_mask].merge(
            profile['by_daytype'],
            on=[DAY_TYPE_COLUMN, HOUR_COLUMN, MINUTE_COLUMN],
            how='left',
        )
        use_daytype_level = daytype_level_df['n'].fillna(0).astype(int) >= int(profile['min_samples'])
        estimated_total.loc[missing_mask] = daytype_level_df['profile_kwh'].where(use_daytype_level, np.nan).to_numpy()

    if estimated_total.isna().any():
        estimated_total = estimated_total.fillna(float(profile['overall'])).astype(float)

    estimated_total.index = original_index
    return estimated_total


def _prepare_import_and_solar_df(imported_5min: pd.DataFrame, solar_5min_csv: Union[str, Path]) -> pd.DataFrame:
    """Merge imported 5-minute data with solar 5-minute data on timestamp."""
    solar_df = _read_solar_5min_csv(solar_5min_csv)

    merged_df = imported_5min.copy()
    merged_df['timestamp'] = pd.to_datetime(merged_df['timestamp'], errors='coerce')
    merged_df = merged_df.dropna(subset=['timestamp']).sort_values('timestamp')
    if solar_df['timestamp'].duplicated().any():
        raise ValueError('Duplicate Solar timestamps in the site Solar reference.')
    merged_df = merged_df.merge(solar_df, on='timestamp', how='left').sort_values('timestamp')

    numeric_columns = ['imported_energy_kwh', 'imported_power_kw', 'solar_energy_kwh', 'solar_power_kw']
    missing_columns = [column for column in numeric_columns if column not in merged_df.columns]
    if missing_columns:
        raise ValueError(f'Missing import or solar columns: {missing_columns}')
    for column_name in numeric_columns:
        merged_df[column_name] = pd.to_numeric(merged_df[column_name], errors='coerce')

    logger.debug(f'Prepared merged import/solar base dataframe with {len(merged_df):,} aligned 5-minute rows.')
    return merged_df


def _initialise_total_export_columns(merged_df: pd.DataFrame, is_importing_mask: pd.Series) -> pd.DataFrame:
    """Initialise derived total-consumption and export columns before rule-based filling."""
    merged_df['total_consumption_kwh'] = None
    merged_df['total_consumption_power_kw'] = None
    merged_df['exported_energy_kwh'] = None
    merged_df['exported_power_kw'] = None
    merged_df['self_consumed_solar_kwh'] = None
    merged_df['export_mode'] = np.where(is_importing_mask, 'assume_no_export', 'profile_estimate')
    return merged_df


def _fill_importing_rows(merged_df: pd.DataFrame, is_importing_mask: pd.Series) -> pd.DataFrame:
    """Fill total and export columns for intervals with positive grid import."""
    merged_df.loc[is_importing_mask, 'total_consumption_kwh'] = merged_df.loc[
        is_importing_mask, 'imported_energy_kwh'
    ].astype(float) + merged_df.loc[is_importing_mask, 'solar_energy_kwh'].astype(float)
    merged_df.loc[is_importing_mask, 'exported_energy_kwh'] = 0.0
    merged_df.loc[is_importing_mask, 'self_consumed_solar_kwh'] = merged_df.loc[
        is_importing_mask, 'solar_energy_kwh'
    ].astype(float)
    return merged_df


def _fill_zero_import_rows(
    merged_df: pd.DataFrame,
    zero_import_mask: pd.Series,
    profile: dict[str, Any],
    holidays_csv: Union[str, Path],
) -> pd.DataFrame:
    """Estimate total consumption and export for intervals without grid import."""
    if not zero_import_mask.any():
        logger.debug('No zero-import rows found. Profile-based export estimation was not needed.')
        return merged_df

    expected_total = _estimate_total_from_profile(merged_df.loc[zero_import_mask], profile, holidays_csv)
    expected_total = np.maximum(expected_total, 0.0)

    solar_energy = merged_df.loc[zero_import_mask, 'solar_energy_kwh'].astype(float)
    exported_energy = pd.Series(
        np.maximum(solar_energy.to_numpy() - expected_total.to_numpy(), 0.0),
        index=solar_energy.index,
    )
    self_consumed_energy = solar_energy - exported_energy

    merged_df.loc[zero_import_mask, 'exported_energy_kwh'] = exported_energy
    merged_df.loc[zero_import_mask, 'self_consumed_solar_kwh'] = self_consumed_energy
    merged_df.loc[zero_import_mask, 'total_consumption_kwh'] = (
        merged_df.loc[zero_import_mask, 'imported_energy_kwh'].astype(float) + self_consumed_energy
    )

    logger.info(f'Estimated total consumption and export for {int(zero_import_mask.sum()):,} zero-import row(s).')
    return merged_df


def _add_derived_power_columns(merged_df: pd.DataFrame) -> pd.DataFrame:
    """Derive 5-minute power values from the calculated energy columns."""
    merged_df['total_consumption_power_kw'] = merged_df['total_consumption_kwh'].astype(float) * 12.0
    merged_df['exported_power_kw'] = merged_df['exported_energy_kwh'].astype(float) * 12.0
    return merged_df


def add_imported_total_and_export_columns(
    imported_5min: pd.DataFrame,
    solar_5min_csv: Union[str, Path],
    min_samples: int = 10,
    holidays_csv: Optional[Union[str, Path]] = None,
    profile_report_path: Optional[Union[str, Path]] = None,
) -> pd.DataFrame:
    """Enrich imported data, optionally saving profile diagnostics to a text report."""
    logger.debug('Enriching imported 5-minute data with solar-based total and export columns')
    holidays_csv = holidays_csv or HOLIDAYS_PATH
    merged_df = _prepare_import_and_solar_df(imported_5min, solar_5min_csv)

    profile = _build_total_consumption_profile(
        merged_df,
        import_energy_col='imported_energy_kwh',
        solar_energy_col='solar_energy_kwh',
        min_samples=min_samples,
        holidays_csv=holidays_csv,
        report_path=profile_report_path,
    )

    is_importing_mask = merged_df['imported_energy_kwh'].astype(float) > 0.0
    merged_df = _initialise_total_export_columns(merged_df, is_importing_mask)
    merged_df = _fill_importing_rows(merged_df, is_importing_mask)
    merged_df = _fill_zero_import_rows(merged_df, ~is_importing_mask, profile, holidays_csv)
    merged_df = _add_derived_power_columns(merged_df)

    logger.debug(f'Finished solar merge enrichment for {len(merged_df):,} 5-minute row(s).')
    return merged_df
