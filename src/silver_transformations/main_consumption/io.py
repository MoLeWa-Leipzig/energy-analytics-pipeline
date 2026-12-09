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

"""Input and source-inspection helpers for the Vattenfall preprocessing pipeline.

This module provides utilities for reading raw Vattenfall Excel exports,
standardising timestamp and power columns, deriving interval energy values,
and checking the resulting source series for missing calendar days.
"""

import logging
import os
from datetime import date
from pathlib import Path
from typing import Optional, Union

import numpy as np
import pandas as pd

from src.pipeline_logging import display_log_path

logger = logging.getLogger('energy_pipeline.site.io')


def require_site_input_file(path: Union[str, Path], description: str) -> None:
    """Check that a configured site input points to a file before writing."""
    if not Path(path).is_file():
        raise FileNotFoundError(f'Expected {description} file at {display_log_path(path)}')


def read_holiday_dates(path: Union[str, Path]) -> set[date]:
    """Read holiday dates, raising on malformed entries instead of ignoring them."""
    require_site_input_file(path, 'holiday lookup')
    holidays = pd.read_csv(path)['holidays']
    return set(pd.to_datetime(holidays, errors='raise').dt.date.dropna())


def _log_site_source_row_changes(parsed_df: pd.DataFrame, source_name: str) -> None:
    """Count unusable source values before timestamp rows are removed."""
    invalid_times = int(parsed_df['timestamp'].isna().sum())
    missing_power = int(parsed_df['power_raw'].isna().sum())
    invalid_power = int((parsed_df['power_raw'].notna() & parsed_df['power_kw'].isna()).sum())
    if invalid_times or missing_power or invalid_power:
        logger.warning(
            '%s: dropping %s rows without valid timestamps; source power values: %s missing, %s invalid (kept as missing).',
            source_name,
            invalid_times,
            missing_power,
            invalid_power,
        )


def _read_one_vattenfall_excel(excel_path: Path) -> pd.DataFrame:
    """Read one Vattenfall Excel file into a standard timestamp/power dataframe.

    The returned dataframe contains:
    - timestamp
    - power_kw
    - source_file
    """
    raw_df = pd.read_excel(excel_path, sheet_name=0, header=0, skiprows=8)

    normalized_columns = {column: str(column).strip().lower() for column in raw_df.columns}
    timestamp_column = next(
        (
            column
            for column, normalized_name in normalized_columns.items()
            if 'datum' in normalized_name and 'zeit' in normalized_name
        ),
        None,
    )
    power_column = next(
        (
            column
            for column, normalized_name in normalized_columns.items()
            if 'leistung' in normalized_name and 'kw' in normalized_name
        ),
        None,
    )

    if timestamp_column is None or power_column is None:
        raise ValueError(f'Could not locate timestamp/power columns in {excel_path}. Columns: {list(raw_df.columns)}')

    parsed_df = raw_df[[timestamp_column, power_column]].copy()
    parsed_df.columns = ['timestamp_raw', 'power_raw']

    parsed_df['timestamp'] = pd.to_datetime(
        parsed_df['timestamp_raw'],
        format='%d.%m.%Y, %H:%M',
        errors='coerce',
    )
    parsed_df['power_kw'] = pd.to_numeric(
        parsed_df['power_raw'].astype(str).str.replace(',', '.', regex=False),
        errors='coerce',
    )

    _log_site_source_row_changes(parsed_df, excel_path.name)
    parsed_df = parsed_df.dropna(subset=['timestamp']).drop(columns=['timestamp_raw', 'power_raw'])
    parsed_df['source_file'] = excel_path.name
    return parsed_df


def _find_vattenfall_excel_files(folder: Path) -> list[Path]:
    """Return all Vattenfall Excel files below the given folder."""

    def handle_scan_error(error: OSError) -> None:
        if isinstance(error, FileNotFoundError) and error.filename == str(folder):
            return
        raise error

    excel_files = sorted(
        Path(root) / name
        for root, _, files in os.walk(folder, onerror=handle_scan_error)
        for name in files
        if name.endswith('.xlsx')
    )
    logger.info(f'Found {len(excel_files)} Excel file(s) below: {display_log_path(folder)}')
    return excel_files


def _add_interval_energy_columns(time_series_df: pd.DataFrame) -> pd.DataFrame:
    """Add interval-based energy columns derived from the power series."""
    interval_hours_series = time_series_df['timestamp'].diff().dt.total_seconds() / 3600.0
    interval_hours = float(interval_hours_series.median(skipna=True)) if len(time_series_df) > 1 else 0.25

    if not np.isfinite(interval_hours) or interval_hours <= 0:
        logger.warning('Detected invalid interval length from source timestamps. Falling back to 0.25 h.')
        interval_hours = 0.25
    else:
        logger.debug(f'Detected source interval length: {interval_hours:.6f} h')

    time_series_df['energy_kwh'] = time_series_df['power_kw'] * interval_hours
    time_series_df['energy_wh'] = time_series_df['energy_kwh'] * 1000.0
    return time_series_df


def load_vattenfall_data(folder: str) -> pd.DataFrame:
    """Load and combine all Vattenfall Excel files below a folder tree.

    The function reads all `.xlsx` files below the given folder, concatenates them,
    sorts and deduplicates timestamps, derives interval energy from the detected
    sampling interval, and returns a standardised dataframe.

    Output columns:
    - timestamp
    - power_kw
    - energy_kwh
    - energy_wh
    - source_file
    """
    folder_path = Path(folder)
    excel_files = _find_vattenfall_excel_files(folder_path)

    if not excel_files:
        logger.warning(f'No .xlsx files found under: {display_log_path(folder_path)}')
        return pd.DataFrame(columns=['timestamp', 'power_kw', 'energy_kwh', 'energy_wh', 'source_file'])

    logger.debug(f'Loading and combining {len(excel_files)} Vattenfall Excel file(s)')

    collected_parts = []
    for excel_file in excel_files:
        try:
            collected_parts.append(_read_one_vattenfall_excel(excel_file))
        except Exception as exc:
            raise RuntimeError(f'Failed reading {excel_file}: {exc}') from exc

    combined_df = pd.concat(collected_parts, ignore_index=True)
    logger.debug(f'Combined raw rows before deduplication: {len(combined_df):,}')

    combined_df = combined_df.sort_values('timestamp')
    duplicate_count = int(combined_df['timestamp'].duplicated(keep='last').sum())
    if duplicate_count:
        logger.warning('Dropping %s duplicate site timestamps; keeping the last row.', duplicate_count)
    combined_df = combined_df.drop_duplicates(subset=['timestamp'], keep='last')
    logger.info(f'Rows after timestamp deduplication: {len(combined_df):,}')

    combined_df = _add_interval_energy_columns(combined_df)
    return combined_df.reset_index(drop=True)


def _find_missing_calendar_days(timestamps: pd.Series) -> list[date]:
    """Find missing dates within the original observed timestamp span."""
    present_days = set(timestamps.dt.normalize().unique())
    all_days = pd.date_range(timestamps.min().normalize(), timestamps.max().normalize(), freq='D')
    return [day.date() for day in all_days if day.to_pydatetime().replace(tzinfo=None) not in present_days]


def _write_calendar_report(report_path: Union[str, Path], summary: str, missing_days: list[date]) -> None:
    """Persist the calendar diagnostic without mixing it into consumption tables."""
    path = Path(report_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ['Calendar coverage within the observed timestamp span only', summary]
    lines.extend(day.isoformat() for day in missing_days)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def print_missing_days(
    df: pd.DataFrame,
    ts_col: str = 'timestamp',
    report_path: Optional[Union[str, Path]] = None,
) -> None:
    """Summarise calendar coverage and optionally save the detailed date list.

    Only the span between observed timestamps is checked. Without a report path,
    individual missing dates remain available at DEBUG and no file is created.
    Report-write failures propagate before a console reference is emitted.
    """
    if ts_col not in df.columns:
        raise ValueError(f"Column '{ts_col}' not found in df.")

    timestamps = pd.to_datetime(df[ts_col], errors='coerce').dropna()
    missing_days = _find_missing_calendar_days(timestamps) if not timestamps.empty else []
    if timestamps.empty:
        summary = 'No valid timestamps found for missing-day analysis.'
    elif missing_days:
        summary = f'Missing {len(missing_days)} calendar day(s) in the source data.'
    else:
        summary = 'All days in the time series were present. No calendar days missing.'

    if report_path is not None:
        _write_calendar_report(report_path, summary, missing_days)
        summary = summary.rstrip('.') + f'; details: {display_log_path(report_path)}'
    level = logging.WARNING if timestamps.empty or missing_days else logging.INFO
    logger.log(level, summary)
    if report_path is None:
        for missing_day in missing_days:
            logger.debug(missing_day.isoformat())
