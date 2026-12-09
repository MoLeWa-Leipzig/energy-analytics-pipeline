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

"""Peak-classification helpers for the Vattenfall consumption preprocessing pipeline.

This module resamples power time series to 15-minute averages, classifies peak
severity against percentile thresholds, adds day-type labels, and writes the
resulting peak analysis tables for downstream inspection.
"""

import logging
from pathlib import Path

import pandas as pd

from src.data_contracts.gold.domain_tables import (
    GOLD_CONSUMPTION_PEAK_CLASSIFICATION_IMPORTED_POWER_KW_15MIN_TABLE,
    GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_COLUMNS,
    GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_TABLE,
    GOLD_PEAK_ANALYTICS_GROUP,
)
from src.data_contracts.silver.common import SILVER_5MIN_RESOLUTION, TIME_LOCAL_COLUMN
from src.data_contracts.silver.main_consumption import main_consumption_filename
from src.gold_transformations.calendar_columns import add_is_day_type_column
from src.gold_transformations.constants import ANALYSIS_YEAR, PEAK_LEVEL_LABELS
from src.gold_transformations.io import _require_numeric_measurements, _require_quality_flags, save_gold_table
from src.gold_transformations.reporting_time import in_analysis_year
from src.pipeline_logging import display_log_path
from src.quality_metrics import reporting_start, resample_local_quarters

logger = logging.getLogger('energy_pipeline.gold.peaks.classify')

PEAK_RESAMPLE_RULE = '15min'


def build_peak_classification_tables(consumption_dir: str) -> None:
    """Build 15-minute peak classification for total and imported power."""
    peaks_input_file = f'{consumption_dir}/{main_consumption_filename(SILVER_5MIN_RESOLUTION)}'
    logger.debug('Calculating power peak statistics')
    total_classification = _classify_power_intervals(peaks_input_file, column='power_kw')
    imported_classification = _classify_power_intervals(peaks_input_file, column='imported_power_kw')
    save_gold_table(
        total_classification.reset_index(),
        group=GOLD_PEAK_ANALYTICS_GROUP,
        file_name=GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_TABLE,
    )
    save_gold_table(
        imported_classification.reset_index(),
        group=GOLD_PEAK_ANALYTICS_GROUP,
        file_name=GOLD_CONSUMPTION_PEAK_CLASSIFICATION_IMPORTED_POWER_KW_15MIN_TABLE,
    )


def _classify_peak_level(avg_power_value: float, p90: float, p95: float, p99: float) -> str:
    """Classify a 15-minute average power value against percentile thresholds."""
    if pd.isna(avg_power_value):
        return PEAK_LEVEL_LABELS['unknown']
    if avg_power_value >= p99:
        return PEAK_LEVEL_LABELS['very_high']
    if avg_power_value >= p95:
        return PEAK_LEVEL_LABELS['high']
    if avg_power_value >= p90:
        return PEAK_LEVEL_LABELS['elevated']
    return PEAK_LEVEL_LABELS['normal']


def _build_15min_peak_df(input_df: pd.DataFrame, column: str) -> pd.DataFrame:
    """Retain available-value means, with independent interpolation and support evidence."""
    peak_df = resample_local_quarters(
        input_df,
        avg_power_kw=(column, 'mean'),
        has_interpolated_input=('has_interpolated_input', 'max'),
        _known_slots=(column, 'count'),
    )
    peak_df['has_incomplete_input'] = peak_df.pop('_known_slots').lt(3)
    return peak_df


def _add_peak_classification(peak_df: pd.DataFrame) -> pd.DataFrame:
    """Add maximum-peak flags, percentile thresholds, and peak-level labels."""
    max_15min_peak = peak_df['avg_power_kw'].max()
    peak_df['is_max_peak'] = peak_df['avg_power_kw'] == max_15min_peak

    p90 = peak_df['avg_power_kw'].quantile(0.90)
    p95 = peak_df['avg_power_kw'].quantile(0.95)
    p99 = peak_df['avg_power_kw'].quantile(0.99)

    peak_df['peak_level'] = peak_df['avg_power_kw'].apply(
        lambda avg_power_value: _classify_peak_level(avg_power_value, p90, p95, p99)
    )
    return peak_df


def _drop_unclassifiable_peak_intervals(peak_df: pd.DataFrame, column: str) -> pd.DataFrame:
    """Remove resampled peak intervals without an average power value."""
    missing_avg_power = peak_df['avg_power_kw'].isna()
    n_missing = int(missing_avg_power.sum())
    if n_missing:
        logger.info('Dropping %s unclassifiable 15-minute peak interval(s) for column %r.', n_missing, column)
    return peak_df.loc[~missing_avg_power].copy()


def _add_day_type(peak_df: pd.DataFrame) -> pd.DataFrame:
    """Classify each quarter by the day it started."""
    starts = reporting_start(peak_df.index.to_series(), 15)
    day_types = add_is_day_type_column(starts.to_frame('date'))
    peak_df['day_type'] = day_types['day_type']
    return peak_df


def _classify_power_intervals(file_path: str, column: str) -> pd.DataFrame:
    """Calculate 15-minute peak statistics from a timestamp-indexed input file.

    The function reads the input CSV, resamples the selected power column to 15-minute
    averages, propagates whether interpolated values occurred in each interval, flags
    the maximum 15-minute peak, assigns percentile-based peak levels, adds a day-type
    label and independent input-completeness evidence. Partial averages remain in
    the percentile population and classifications.
    """
    logger.debug('Calculating 15-minute peak statistics: column=%s', column)
    logger.debug('Reading peak input: %s', display_log_path(file_path))

    input_df = pd.read_csv(file_path, parse_dates=[TIME_LOCAL_COLUMN], index_col=TIME_LOCAL_COLUMN)
    # Header-only CSVs otherwise retain an object index with no calendar accessors.
    if input_df.empty:
        input_df.index = pd.DatetimeIndex(input_df.index)
    source_rows = len(input_df)
    input_df = input_df.loc[in_analysis_year(input_df.index.to_series(), ANALYSIS_YEAR)].copy()
    csv_path = Path(file_path)
    _require_numeric_measurements(input_df, (column,), csv_path)
    _require_quality_flags(input_df, ('has_interpolated_input',), csv_path)
    logger.debug(
        'Peak input for %s: kept %s of %s rows for analysis year %s, excluded %s.',
        column,
        len(input_df),
        source_rows,
        ANALYSIS_YEAR,
        source_rows - len(input_df),
    )

    peak_df = _build_15min_peak_df(input_df, column)
    peak_df = _drop_unclassifiable_peak_intervals(peak_df, column)
    peak_df = _add_peak_classification(peak_df)
    peak_df = _add_day_type(peak_df)

    return peak_df[list(GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_COLUMNS[1:])]
