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

"""Processing and aggregation helpers for the Vattenfall consumption pipeline.

This module expands clean 15-minute consumption data to a 5-minute base series,
optionally merges solar-derived total and export columns, writes per-resolution
silver datasets, and combines those written outputs into one aligned total file.
"""

import logging
from pathlib import Path
from typing import Any, Optional, Union

import numpy as np
import pandas as pd

from src.data_contracts.silver.common import (
    SILVER_5MIN_RESOLUTION,
    SILVER_AGGREGATED_RESOLUTIONS,
    SILVER_MONTHLY_RESOLUTION,
    SILVER_TOTAL_RESOLUTION_LABELS,
    SILVER_WEEKLY_RESOLUTION,
    TIME_LOCAL_COLUMN,
)
from src.data_contracts.silver.main_consumption import (
    MAIN_CONSUMPTION_ALL_RESOLUTIONS_FILE,
    MAIN_CONSUMPTION_COMBINED_COLUMNS,
    MAIN_CONSUMPTION_SOLAR_MERGE_COLUMNS,
    main_consumption_filename,
)
from src.pipeline_logging import display_log_path
from src.quality_metrics import (
    exceeds_daily_missing_minutes,
    reporting_start,
    resample_local_quarters,
    valid_local_time_mask,
)
from src.silver_transformations.main_consumption.solar_enrichment import add_imported_total_and_export_columns
from src.silver_transformations.time_columns import add_silver_time_columns

logger = logging.getLogger('energy_pipeline.site.transform')

COMBINE_RESOLUTIONS = list(SILVER_TOTAL_RESOLUTION_LABELS)


def _ensure_output_dirs(output_folder: Union[str, Path]) -> Path:
    """Create the standard silver output folder for Vattenfall processing."""
    output_main = Path(output_folder)
    output_main.mkdir(parents=True, exist_ok=True)
    logger.debug(f'Ensured output directory exists: {display_log_path(output_main)}')
    return output_main


def _upscale_to_finer_granularity(
    df_15min: pd.DataFrame,
    base_minutes: int = 15,
    target_minutes: int = 5,
    ts_col: str = 'timestamp',
    power_col: str = 'power_kw',
) -> pd.DataFrame:
    """Deterministically expand each coarse interval into smaller sub-intervals.

    Assumption: each row at timestamp T represents the average power over the
    preceding base interval. The function splits interval energy evenly across the
    target-resolution timestamps, keeps interpolation false, and flags sparse local days.
    For 15min to 5min, each row becomes timestamps: T-10, T-5, T.
    For 15min to 1min, each row becomes timestamps: T-14 ... T.
    Generated labels in the skipped Berlin spring hour are corrected back one hour.
    """
    if ts_col not in df_15min.columns or power_col not in df_15min.columns:
        raise ValueError(f"df_15min must contain columns: '{ts_col}', '{power_col}'")

    if base_minutes % target_minutes != 0:
        raise ValueError(f'base_minutes ({base_minutes}) must be divisible by target_minutes ({target_minutes})')

    prepared_df = df_15min[[ts_col, power_col]].copy()
    prepared_df[ts_col] = pd.to_datetime(prepared_df[ts_col], errors='coerce')
    prepared_df = prepared_df.dropna(subset=[ts_col])
    prepared_df = prepared_df.sort_values(ts_col).reset_index(drop=True)

    # Offsets: 15min to 5min gives [-10, -5, 0]; 15min to 1min gives [-14, ..., 0].
    repeats_per_interval = base_minutes // target_minutes
    minute_offsets = np.arange(-(repeats_per_interval - 1) * target_minutes, target_minutes, target_minutes)
    offset_timedeltas = pd.to_timedelta(minute_offsets, unit='min')

    repeated_timestamps = np.repeat(prepared_df[ts_col].to_numpy(), repeats_per_interval)
    repeated_power_values = np.repeat(prepared_df[power_col].to_numpy(), repeats_per_interval)
    repeated_offsets = np.tile(offset_timedeltas.to_numpy(), len(prepared_df))

    upscaled_df = pd.DataFrame(
        {
            'timestamp': pd.to_datetime(repeated_timestamps) + pd.to_timedelta(repeated_offsets),
            'power_kw': pd.to_numeric(repeated_power_values, errors='coerce'),
        }
    )

    # Correct generated labels inside Berlin's skipped spring hour.
    skipped_hour = ~valid_local_time_mask(upscaled_df['timestamp'])
    upscaled_df.loc[skipped_hour, 'timestamp'] -= pd.Timedelta(hours=1)

    upscaled_df = upscaled_df.dropna(subset=['timestamp', 'power_kw']).sort_values('timestamp')
    upscaled_df['energy_kwh'] = upscaled_df['power_kw'] * (target_minutes / 60.0)
    upscaled_df['energy_wh'] = upscaled_df['energy_kwh'] * 1000.0
    upscaled_df['has_interpolated_input'] = False
    upscaled_df = upscaled_df.drop_duplicates(subset=['timestamp'], keep='last').reset_index(drop=True)
    upscaled_df = _add_low_coverage_day_flag(upscaled_df, target_minutes)
    return upscaled_df


def _add_low_coverage_day_flag(df: pd.DataFrame, interval_minutes: int) -> pd.DataFrame:
    """Flag dates with more than three hours of missing scheduled intervals."""
    df = df.copy()
    dates = reporting_start(df['timestamp'], interval_minutes).dt.date
    valid_slots = df['power_kw'].notna() & valid_local_time_mask(df['timestamp'])
    valid_dates = dates.loc[valid_slots]
    valid_slots_by_date = valid_dates.value_counts()
    observed_dates = pd.Series(dates.unique())
    valid_slot_counts = observed_dates.map(valid_slots_by_date).fillna(0).astype(int)
    low_coverage_flags = exceeds_daily_missing_minutes(observed_dates, valid_slot_counts, interval_minutes)
    df['is_low_coverage_day'] = dates.map(pd.Series(low_coverage_flags.to_numpy(), index=observed_dates))
    return df


def _rename_import_columns(df_5min: pd.DataFrame) -> pd.DataFrame:
    """Rename 5-minute Vattenfall columns so they explicitly represent grid import."""
    return df_5min.rename(
        columns={
            'energy_kwh': 'imported_energy_kwh',
            'energy_wh': 'imported_energy_wh',
            'power_kw': 'imported_power_kw',
        }
    )


def _merge_solar_and_total_columns(
    df_5min: pd.DataFrame,
    solar_5min_csv: Union[str, Path],
    holidays_csv: Optional[Union[str, Path]],
    profile_report_path: Optional[Union[str, Path]] = None,
) -> pd.DataFrame:
    """Merge 5-minute imported energy with solar data and derive total/export columns."""
    merged_df = add_imported_total_and_export_columns(
        df_5min[
            [
                'timestamp',
                'imported_energy_kwh',
                'imported_power_kw',
                'imported_energy_wh',
                'has_interpolated_input',
                'is_low_coverage_day',
            ]
        ],
        solar_5min_csv=solar_5min_csv,
        min_samples=10,
        holidays_csv=holidays_csv,
        profile_report_path=profile_report_path,
    )

    merged_df['energy_kwh'] = merged_df['total_consumption_kwh']
    merged_df['energy_wh'] = merged_df.get('total_consumption_wh', merged_df['total_consumption_kwh'] * 1000.0)
    merged_df['power_kw'] = merged_df['total_consumption_power_kw']
    return merged_df[MAIN_CONSUMPTION_SOLAR_MERGE_COLUMNS]


def _write_resolution_csv(resolution_df: pd.DataFrame, output_main: Union[str, Path], label: str) -> Path:
    """Write one resolution dataframe to disk and log the output location."""
    output_path = Path(output_main) / main_consumption_filename(label)
    resolution_df.to_csv(output_path, index=False)
    logger.debug(f'Saved {label} consumption dataset to: {display_log_path(output_path)}')
    return output_path


def _period_low_coverage_flags(daily_flags: pd.Series, rule: str) -> pd.Series:
    """Flag periods with a known low-coverage day, retaining uncertain negatives."""
    periods = daily_flags.resample(rule, label='left', closed='left').agg(['max', 'count'])
    period_end = periods.index + pd.tseries.frequencies.to_offset(rule)
    expected_days = (period_end - periods.index).days
    has_low_coverage_day = periods['max']
    return has_low_coverage_day.where(has_low_coverage_day.eq(True) | periods['count'].eq(expected_days))


def _aggregate_resolution(
    df: pd.DataFrame,
    rule: str,
    label: str,
    output_main: Union[str, Path],
    daily_flags: pd.Series,
) -> pd.DataFrame:
    """Aggregate the 5-minute base dataframe to one target resolution and write it to disk."""
    sum_columns = [col for col in df if col.endswith('_kwh')]
    mean_columns = [col for col in df if col.endswith('_kw')]
    operations = {col: (col, lambda values: values.sum(min_count=1)) for col in sum_columns}
    operations.update({col: (col, 'mean') for col in mean_columns})
    logger.debug(f'Aggregating 5-minute base data to resolution: {label}')

    if rule == '15min':
        aggregated_df = resample_local_quarters(df, **operations).reset_index()
    else:
        aggregated_df = df.resample(rule, label='left', closed='left').agg(**operations).reset_index()

    aggregated_df = aggregated_df.loc[valid_local_time_mask(aggregated_df[TIME_LOCAL_COLUMN])].reset_index(drop=True)
    timestamps = aggregated_df[TIME_LOCAL_COLUMN]
    if rule == '15min':
        timestamps = reporting_start(timestamps, 15)
    if label in (SILVER_WEEKLY_RESOLUTION, SILVER_MONTHLY_RESOLUTION):
        aggregated_df['contains_low_coverage_day'] = timestamps.map(_period_low_coverage_flags(daily_flags, rule))
    else:
        aggregated_df['is_low_coverage_day'] = timestamps.dt.normalize().map(daily_flags)
    aggregated_df = add_silver_time_columns(aggregated_df, source_col=TIME_LOCAL_COLUMN)
    logger.debug(f'Built {len(aggregated_df):,} row(s) for resolution: {label}')
    _write_resolution_csv(aggregated_df, output_main, label)
    return aggregated_df


def build_main_consumption_resolution_outputs(
    df_15min: pd.DataFrame,
    output_folder: Union[str, Path],
    holidays_csv: Optional[Union[str, Path]],
    solar_5min_csv: Optional[Union[str, Path]] = None,
    profile_report_path: Optional[Union[str, Path]] = None,
) -> dict[str, Any]:
    """Create silver outputs from clean 15-minute Vattenfall power data.

    The function expands the input to a deterministic 5-minute base series, renames
    the base values as imported-grid energy, optionally merges solar production to
    derive total consumption and export columns, writes the 5-minute output, and
    builds additional 15-minute, hourly, daily, weekly, and monthly aggregates.
    None for solar_5min_csv skips enrichment; None for holidays_csv uses the
    configured calendar when enrichment runs. An optional profile report is
    written only when solar enrichment is requested.
    """
    logger.debug('Preparing silver resolution outputs from 15-minute source data')
    output_main = _ensure_output_dirs(output_folder)

    df_5min = _upscale_to_finer_granularity(df_15min, base_minutes=15, target_minutes=5)
    df_5min['timestamp'] = pd.to_datetime(df_5min['timestamp'])
    df_5min = df_5min.sort_values('timestamp').reset_index(drop=True)
    df_5min = _rename_import_columns(df_5min)
    logger.debug(f'Built deterministic 5-minute base series with {len(df_5min):,} row(s).')

    if solar_5min_csv is not None:
        logger.debug('Merging 5-minute solar data into the imported-grid base series')
        df_5min = _merge_solar_and_total_columns(df_5min, solar_5min_csv, holidays_csv, profile_report_path)

    df_5min = add_silver_time_columns(df_5min, source_col='timestamp', drop_source=True)
    _write_resolution_csv(df_5min, output_main, SILVER_5MIN_RESOLUTION)

    indexed_df = df_5min.set_index(TIME_LOCAL_COLUMN).sort_index()
    reporting_df = indexed_df.set_index(reporting_start(indexed_df.index.to_series(), 5))
    daily_flags = reporting_df['is_low_coverage_day'].resample('D').first().astype('boolean')
    result = {SILVER_5MIN_RESOLUTION: df_5min}
    for resolution in SILVER_AGGREGATED_RESOLUTIONS:
        source = indexed_df if resolution.rule == '15min' else reporting_df
        result[resolution.label] = _aggregate_resolution(
            source, resolution.rule, resolution.label, output_main, daily_flags
        )
    return result


def _align_combined_columns(resolution_df: pd.DataFrame, resolution: str) -> pd.DataFrame:
    """Align one per-resolution dataframe to the shared combined output schema."""
    aligned_df = resolution_df.copy()
    aligned_df['resolution'] = resolution

    if 'has_interpolated_input' not in aligned_df.columns:
        aligned_df['has_interpolated_input'] = None
    if 'is_low_coverage_day' not in aligned_df.columns:
        aligned_df['is_low_coverage_day'] = None

    for column_name in MAIN_CONSUMPTION_COMBINED_COLUMNS:
        if column_name not in aligned_df.columns:
            aligned_df[column_name] = None

    return aligned_df[MAIN_CONSUMPTION_COMBINED_COLUMNS]


def combine_main_consumption_resolutions(folder: Union[str, Path]) -> pd.DataFrame:
    """Combine per-resolution Vattenfall consumption files into one total output file."""
    folder = Path(folder)
    if not folder.exists():
        folder.mkdir(parents=True, exist_ok=True)
        logger.debug(f'Created missing combine target folder: {display_log_path(folder)}')

    combined_parts = []

    for resolution in COMBINE_RESOLUTIONS:
        file_path = folder / main_consumption_filename(resolution)
        if not file_path.exists():
            logger.warning(f'{display_log_path(file_path)} not found. Skipping resolution {resolution}.')
            continue

        logger.debug(f'Adding resolution file to combined output: {display_log_path(file_path)}')
        resolution_df = pd.read_csv(file_path)
        resolution_df[TIME_LOCAL_COLUMN] = pd.to_datetime(resolution_df[TIME_LOCAL_COLUMN])
        resolution_df = _align_combined_columns(resolution_df, resolution)
        combined_parts.append(resolution_df)

    if not combined_parts:
        raise FileNotFoundError(f'No consumption resolution files found in {folder}')

    combined_df = pd.concat(combined_parts).sort_values(by=[TIME_LOCAL_COLUMN, 'resolution']).reset_index(drop=True)
    output_path = folder / MAIN_CONSUMPTION_ALL_RESOLUTIONS_FILE
    combined_df.to_csv(output_path, index=False)
    logger.debug(f'Saved combined total consumption dataset to: {display_log_path(output_path)}')
    return combined_df
