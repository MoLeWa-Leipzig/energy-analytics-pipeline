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

"""Solar plant time-series transformations.

This module builds cleaned power and energy series, fills continuous 5-minute
indices, writes day-count diagnostics, and creates per-plant aggregated outputs.
"""

import logging
from typing import Optional

import pandas as pd

from src.data_contracts.silver.common import TIME_LOCAL_COLUMN
from src.pipeline_logging import display_log_path
from src.quality_metrics import valid_local_time_mask
from src.silver_transformations.solar_plants.aggregation import add_solar_quality_columns, aggregate_solar_energy
from src.silver_transformations.solar_plants.config import ENERGY_RESOLUTIONS, plant_solar_filename
from src.silver_transformations.solar_plants.io import drop_duplicate_timestamps, ensure_parent_dir
from src.silver_transformations.time_columns import add_silver_time_columns

logger = logging.getLogger('energy_pipeline.solar.plants')

MIN_RECORDS_PER_DAY_WARNING = 150


def _build_5min_energy_from_power_df(power_df: pd.DataFrame) -> pd.DataFrame:
    """Convert 1-minute power data into 5-minute energy totals."""
    power_with_energy_df = power_df.copy()
    power_with_energy_df = power_with_energy_df.set_index('timestamp')
    power_with_energy_df['energy_wh'] = power_with_energy_df['power_w'] / 60
    energy_5min_df = (
        power_with_energy_df['energy_wh'].resample('5min', label='right', closed='right').sum(min_count=1).to_frame()
    )
    energy_5min_df['energy_kwh'] = energy_5min_df['energy_wh'] / 1000
    energy_5min_df['power_w'] = energy_5min_df['energy_wh'] * 12
    energy_5min_df['power_kw'] = energy_5min_df['power_w'] / 1000
    energy_5min_df = energy_5min_df.reset_index()
    return energy_5min_df


def _load_1min_power_input(input_csv_path: str) -> pd.DataFrame:
    """Load a 1-minute power input file."""
    power_df = pd.read_csv(input_csv_path)
    power_df['timestamp'] = pd.to_datetime(power_df['timestamp'], errors='coerce')
    power_df['power_w'] = pd.to_numeric(power_df['power_w'], errors='coerce')
    power_df = power_df.dropna(subset=['timestamp', 'power_w'])
    return power_df


def _normalise_singles_df(singles_df: pd.DataFrame) -> pd.DataFrame:
    """Copy and normalise supplemental 5-minute energy data."""
    normalised_df = singles_df.copy()
    normalised_df['timestamp'] = pd.to_datetime(normalised_df['timestamp'], errors='coerce')
    normalised_df = normalised_df.dropna(subset=['timestamp'])
    return normalised_df


def _write_day_counts(counts_per_day: pd.Series, day_count_file: str) -> None:
    """Write daily record counts to a CSV file."""
    ensure_parent_dir(day_count_file)
    counts_per_day.to_csv(day_count_file)
    logger.debug(f'Wrote solar day counts to file: {display_log_path(day_count_file)}')


def _log_days_below_min_count(counts_per_day: pd.Series, day_count_file: Optional[str] = None) -> None:
    """Summarise sparse days and link their existing count report when available."""
    days_below_min_count = counts_per_day.loc[counts_per_day < MIN_RECORDS_PER_DAY_WARNING].index
    if len(days_below_min_count) > 0:
        report = f'; counts: {display_log_path(day_count_file)}' if day_count_file else ''
        logger.warning(
            'Detected %s day(s) below the minimum record threshold (%s rows/day)%s',
            len(days_below_min_count),
            MIN_RECORDS_PER_DAY_WARNING,
            report,
        )


def _build_continuous_5min_index(energy_5min_df: pd.DataFrame) -> pd.DatetimeIndex:
    """Build a continuous 5-minute index through the final day."""
    last_day = energy_5min_df['timestamp'].max().date()
    end_time = pd.Timestamp.combine(last_day, pd.Timestamp('23:55').time())
    return pd.date_range(
        start=energy_5min_df['timestamp'].min(),
        end=end_time,
        freq='5min',
    )


def _reindex_5min_energy(energy_5min_df: pd.DataFrame, full_index: pd.DatetimeIndex) -> pd.DataFrame:
    """Reindex 5-minute energy data, leaving unobserved intervals missing."""
    reindexed_df = energy_5min_df.set_index('timestamp').reindex(full_index).rename_axis('timestamp').reset_index()
    reindexed_df['timestamp'] = pd.to_datetime(reindexed_df['timestamp'])
    reindexed_df = reindexed_df.loc[valid_local_time_mask(reindexed_df['timestamp'])].copy()
    reindexed_df['date'] = reindexed_df['timestamp'].dt.date
    return add_solar_quality_columns(reindexed_df)


def _prepare_5min_energy_inputs(
    input_csv_path: Optional[str],
    singles_df: Optional[pd.DataFrame],
) -> pd.DataFrame:
    """Build one 5-minute energy frame from available input sources."""
    energy_5min_df = pd.DataFrame()

    if input_csv_path is not None:
        logger.debug(f'Reading 1-minute power input from: {display_log_path(input_csv_path)}')
        power_df = _load_1min_power_input(input_csv_path)
        energy_5min_df = _build_5min_energy_from_power_df(power_df)

    if singles_df is not None and not singles_df.empty:
        logger.debug(f'Appending {len(singles_df):,} supplemental 5-minute row(s).')
        normalised_singles_df = _normalise_singles_df(singles_df)
        energy_5min_df = pd.concat([energy_5min_df, normalised_singles_df], ignore_index=True)

    return energy_5min_df


def _aggregate_energy_by_resolution(energy_df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Aggregate energy and average power for a given resampling rule."""
    return aggregate_solar_energy(energy_df, rule)


def _validate_5min_energy_input(energy_5min_df: pd.DataFrame) -> None:
    """Raise a clear error when no valid 5-minute solar rows are available."""
    if energy_5min_df.empty:
        raise ValueError('No valid solar energy rows were available to build a 5-minute series.')


def build_5min_solar_series(
    output_file: Optional[str],
    input_csv_path: Optional[str] = None,
    singles_df: Optional[pd.DataFrame] = None,
    day_count_file: Optional[str] = None,
) -> pd.DataFrame:
    """Build a continuous 5-minute energy series from power data and/or supplemental rows."""
    logger.debug('Building continuous 5-minute energy series')
    energy_5min_df = _prepare_5min_energy_inputs(input_csv_path, singles_df)

    energy_5min_df = drop_duplicate_timestamps(energy_5min_df, context='5-minute energy build')
    _validate_5min_energy_input(energy_5min_df)
    energy_5min_df = energy_5min_df.sort_values('timestamp')
    full_index = _build_continuous_5min_index(energy_5min_df)

    energy_5min_df['date'] = energy_5min_df['timestamp'].dt.date
    counts_before_reindex = energy_5min_df['date'].value_counts().sort_index()
    if day_count_file:
        _write_day_counts(counts_before_reindex, day_count_file)
    _log_days_below_min_count(counts_before_reindex, day_count_file)

    energy_5min_df = _reindex_5min_energy(energy_5min_df, full_index)

    if output_file:
        ensure_parent_dir(output_file)
        output_df = add_silver_time_columns(energy_5min_df, source_col='timestamp', drop_source=True)
        output_df.to_csv(output_file, index=False)
        logger.debug(f'Saved 5-minute energy data to: {display_log_path(output_file)}')

    logger.debug(f'Built final 5-minute energy series with {len(energy_5min_df):,} row(s).')
    return energy_5min_df


def build_per_plant_resolution_outputs(
    input_csv_path: str,
    output_dir: Optional[str],
    plant_id: str = 'pv1',
) -> dict[str, pd.DataFrame]:
    """Aggregate 5-minute solar energy data into coarser output resolutions."""
    logger.debug(f'Building aggregated solar energy outputs for {plant_id}')
    logger.debug(f'Reading 5-minute solar energy input from: {display_log_path(input_csv_path)}')

    energy_5min_df = pd.read_csv(input_csv_path, parse_dates=[TIME_LOCAL_COLUMN])
    for col in ['energy_wh', 'energy_kwh', 'power_w', 'power_kw']:
        energy_5min_df[col] = pd.to_numeric(energy_5min_df[col], errors='coerce')

    energy_5min_df = energy_5min_df.dropna(subset=[TIME_LOCAL_COLUMN])
    if energy_5min_df.empty:
        raise ValueError(f'No valid solar rows found in 5-minute input: {input_csv_path}')
    energy_5min_df = energy_5min_df.set_index(TIME_LOCAL_COLUMN)

    results = {}

    for resolution in ENERGY_RESOLUTIONS:
        aggregated_df = _aggregate_energy_by_resolution(energy_5min_df, resolution.rule)
        aggregated_df = add_silver_time_columns(aggregated_df, source_col=TIME_LOCAL_COLUMN)
        results[resolution.label] = aggregated_df

        if output_dir:
            output_file = output_dir + f'/{plant_solar_filename(plant_id, resolution.label)}'
            ensure_parent_dir(output_file)
            aggregated_df.to_csv(output_file, index=False)
            logger.debug(f'Saved {resolution.label} {plant_id} energy data to: {display_log_path(output_file)}')

    return results
