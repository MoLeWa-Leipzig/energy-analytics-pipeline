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

"""Load DS and Emonio inputs for the single-consumer preprocessing pipeline."""

import logging
from collections.abc import Iterable, Sequence
from math import isfinite
from pathlib import Path
from typing import Optional

import pandas as pd

from src.pipeline_logging import display_log_path
from src.silver_transformations.single_consumers.config import (
    DEVICE_FILL_THRESHOLDS_S,
    DEVICES_TO_CALC,
    END_DATE,
    RAW_INVENTORY_START_DATE,
    START_DATE,
)

logger = logging.getLogger('energy_pipeline.devices.io')

# DS columns needed for raw cleaning.
DS_POWER_COLUMNS = [
    'time',
    'root.egy_watt',
    'root.egy_watt_a',
    'root.egy_watt_b',  # calculate `root.egy_watt_c` later if not existent
]

EMONIO_REQUIRED_COLUMNS = {'timestamp', 'watt_a', 'watt_b', 'watt_c'}
EMONIO_OUTPUT_COLUMNS = ['time_utc', 'time_local', 'power_w', 'energy_wh', 'watt_a', 'watt_b', 'watt_c']


def require_device_date_settings() -> None:
    """Check required date settings before a runner writes any results."""
    dates = {}
    for name, value in (
        ('START_DATE', START_DATE),
        ('END_DATE', END_DATE),
        ('RAW_INVENTORY_START_DATE', RAW_INVENTORY_START_DATE),
    ):
        try:
            timestamp = pd.Timestamp(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f'{name} must be a valid date with a timezone.') from exc
        if pd.isna(timestamp) or timestamp.tzinfo is None:
            raise ValueError(f'{name} must be a valid date with a timezone.')
        dates[name] = timestamp
    if dates['START_DATE'] > dates['END_DATE']:
        raise ValueError('START_DATE must not be later than END_DATE.')


def require_device_fill_thresholds() -> None:
    """Require a finite gap-fill limit for each configured device before writes."""
    for device in DEVICES_TO_CALC:
        key = device.lower()
        if key not in DEVICE_FILL_THRESHOLDS_S:
            raise ValueError(f'Missing DEVICE_FILL_THRESHOLDS_S setting for {device}.')
        try:
            finite = isfinite(DEVICE_FILL_THRESHOLDS_S[key])
        except (TypeError, ValueError, OverflowError):
            finite = False
        if not finite:
            raise ValueError(f'DEVICE_FILL_THRESHOLDS_S[{key}] must be a finite number of seconds.')


def list_csv_files(input_dir: str) -> list[Path]:
    """Return a sorted list of `.csv` and `.csv.gz` files in a directory."""
    path = Path(input_dir)
    return sorted(list(path.glob('*.csv')) + list(path.glob('*.csv.gz')))


def log_date_filter_counts(
    source_logger: logging.Logger, source_name: str, timestamps: pd.Series, retained_rows: int
) -> None:
    """Report date exclusions separately from unusable timestamps."""
    missing_times = int(timestamps.isna().sum())
    outside_window = len(timestamps) - retained_rows - missing_times
    source_logger.log(
        logging.WARNING if missing_times else logging.DEBUG,
        '%s: date filter retained %s/%s rows; excluded %s without usable timestamps, %s outside the date window.',
        source_name,
        retained_rows,
        len(timestamps),
        missing_times,
        outside_window,
    )


def read_ds_columns(
    file_path: Path,
    min_cols: Optional[Sequence[str]] = None,
    cutoff_start: str = START_DATE,
    cutoff_end: str = END_DATE,
    source_file_column: bool = False,
    time_col: str = 'time',
) -> pd.DataFrame:
    """Read selected DS columns and filter rows to the configured time window."""
    selected_columns = list(min_cols or DS_POWER_COLUMNS)
    if time_col not in selected_columns:
        selected_columns.append(time_col)

    logger.debug(f'Reading source file: {file_path.name}')
    header = pd.read_csv(file_path, nrows=1, sep=',', header=0, encoding='utf-8')
    present_columns = [column for column in selected_columns if column in header.columns]
    if not present_columns:
        raise RuntimeError(f'No expected columns found in {file_path}. Present (first 10): {list(header.columns)[:10]}')

    df = pd.read_csv(file_path, usecols=present_columns, sep=',', header=0, encoding='utf-8', parse_dates=True)
    if source_file_column:
        df['source_file'] = file_path.name

    df[time_col] = pd.to_datetime(df[time_col], format='ISO8601')
    df = df.sort_values(time_col)
    start = pd.Timestamp(cutoff_start)
    end = pd.Timestamp(cutoff_end)
    mask = (df[time_col] >= start) & (df[time_col] <= end)
    cut = df.loc[mask].copy()
    log_date_filter_counts(logger, file_path.name, df[time_col], len(cut))

    data_columns = [column for column in cut.columns if column != 'source_file']
    return cut.dropna(how='all', subset=data_columns)


def load_ds_directory(input_dir: str, min_cols: Optional[Sequence[str]] = None) -> Optional[pd.DataFrame]:
    """Load and concatenate DS CSV files from one directory."""
    if min_cols is None:
        min_cols = DS_POWER_COLUMNS
    input_files = list_csv_files(input_dir)
    if not input_files:
        logger.debug(f'No source files found in: {display_log_path(input_dir)}')
        return None

    logger.debug(f'Loading {len(input_files)} source files from: {display_log_path(input_dir)}')

    frames: list[pd.DataFrame] = []
    for file_path in input_files:
        frames.append(read_ds_columns(file_path, min_cols=min_cols, cutoff_start=START_DATE, cutoff_end=END_DATE))

    df = pd.concat(frames, ignore_index=True)
    logger.info(f'Combined raw rows: {len(df):,}')
    return df


def infer_device_key(path: Path) -> Optional[str]:
    """Infer the configured device key from a file or directory path."""
    name = str(path).lower()
    for key in DEVICE_FILL_THRESHOLDS_S:
        if key.lower() in name:
            return key
    return None


def _empty_emonio_dataframe() -> pd.DataFrame:
    """Return an empty Emonio dataframe with the expected output columns."""
    return pd.DataFrame(columns=EMONIO_OUTPUT_COLUMNS)


def _read_emonio_csv(file_path: Path) -> Optional[pd.DataFrame]:
    """Read one raw Emonio CSV file."""
    try:
        return pd.read_csv(
            file_path,
            sep=';',
            decimal=',',
            engine='python',
            dtype={'timestamp': 'Int64'},
        )
    except Exception as exc:
        logger.warning(f'Failed to read {file_path.name}: {exc}')
        return None


def _convert_emonio_phase_values(df: pd.DataFrame, source_name: str) -> None:
    """Convert phase readings and report missing or invalid source values."""
    missing_values = 0
    invalid_values = 0
    for column in ['watt_a', 'watt_b', 'watt_c']:
        missing_values += int(df[column].isna().sum())
        converted = pd.to_numeric(df[column], errors='coerce')
        invalid_values += int((df[column].notna() & converted.isna()).sum())
        df[column] = converted
    if missing_values or invalid_values:
        logger.warning(
            '%s: source phase values: %s missing, %s invalid (kept as missing).',
            source_name,
            missing_values,
            invalid_values,
        )


def _prepare_emonio_dataframe(
    df: pd.DataFrame,
    file_path: Path,
    tz_local: str,
    keep_extra_columns: bool,
) -> Optional[pd.DataFrame]:
    """Validate and derive standard columns for one Emonio dataframe."""
    df.columns = [column.strip().lower() for column in df.columns]

    if not EMONIO_REQUIRED_COLUMNS.issubset(df.columns):
        missing = sorted(EMONIO_REQUIRED_COLUMNS - set(df.columns))
        logger.warning(f'Skipping {file_path.name} ({len(df):,} rows): missing required columns {missing}')
        return None

    _convert_emonio_phase_values(df, file_path.name)

    df['time_utc'] = pd.to_datetime(df['timestamp'], unit='s', utc=True)
    missing_times = int(df['time_utc'].isna().sum())
    if missing_times:
        logger.warning('%s: dropping %s rows without timestamps.', file_path.name, missing_times)
    df = df.dropna(subset=['time_utc']).copy()
    if df.empty:
        return None

    timestamps = df['time_utc']
    if not timestamps.eq(timestamps.dt.floor('15min')).all():
        logger.warning(
            f'Skipping {file_path.name} ({len(df):,} rows): 15-minute Emonio exports require '
            'valid timestamps on UTC quarter-hour boundaries.'
        )
        return None

    df['time_local'] = df['time_utc'].dt.tz_convert(tz_local)
    # Require all three phase values; measured zero remains a valid reading.
    df['power_w'] = df[['watt_a', 'watt_b', 'watt_c']].abs().sum(axis=1, min_count=3)
    df['energy_wh'] = df['power_w'] * 0.25

    if not keep_extra_columns:
        df = df[EMONIO_OUTPUT_COLUMNS]
    return df


def load_emonio_data(
    input_dir: str,
    *,
    pattern: str = '*.csv',
    tz_local: str = 'Europe/Berlin',
    recursive: bool = False,
    keep_extra_columns: bool = False,
    cleaned_output_path: Optional[Path] = None,
) -> pd.DataFrame:
    """Load Emonio CSV files and derive 15-minute power and energy columns."""
    base_path = Path(input_dir)
    files: Iterable[Path] = base_path.rglob(pattern) if recursive else base_path.glob(pattern)
    files = sorted([path for path in files if path.is_file()])

    if not files:
        logger.debug(f'No files found in: {display_log_path(base_path)}')
        return _empty_emonio_dataframe()

    frames: list[pd.DataFrame] = []
    for file_path in files:
        df = _read_emonio_csv(file_path)
        if df is None:
            continue

        df = _prepare_emonio_dataframe(
            df,
            file_path=file_path,
            tz_local=tz_local,
            keep_extra_columns=keep_extra_columns,
        )
        if df is None:
            continue

        frames.append(df)

    if not frames:
        logger.debug(f'No valid Emonio files found in: {display_log_path(base_path)}')
        return _empty_emonio_dataframe()

    out = pd.concat(frames, ignore_index=True).sort_values('time_utc')
    duplicate_count = int(out['time_utc'].duplicated(keep='last').sum())
    if duplicate_count:
        logger.warning('Dropping %s duplicate logger UTC timestamps; keeping the last row.', duplicate_count)
    out = out.drop_duplicates(subset=['time_utc'], keep='last').reset_index(drop=True)

    logger.debug('Finished loading Emonio logger data')
    logger.debug(
        f'Loaded {len(out):,} rows of Emonio data. UTC range: {out["time_utc"].min()} -> {out["time_utc"].max()}'
    )

    if cleaned_output_path is not None:
        cleaned_output_path.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(cleaned_output_path, index=False)
        logger.debug(f'Saved cleaned Emonio snapshot to: {display_log_path(cleaned_output_path)}')
    return out


def save_df_as_csv(df: Optional[pd.DataFrame], path: str, column_order: Sequence[str]) -> None:
    """Save a dataframe to CSV using a preferred column order when available."""
    if df is None:
        logger.warning(f'Received no dataframe. Skipping save to: {display_log_path(path)}')
        return

    try:
        df = df[list(column_order)]
    except Exception as exc:
        logger.warning(f'Column selection failed for {display_log_path(path)}: {exc}. Saving all columns instead.')

    df.to_csv(path, index=False)
    logger.debug(f'Saved dataset to: {display_log_path(path)}')
