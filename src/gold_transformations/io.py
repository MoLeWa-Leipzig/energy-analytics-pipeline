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

"""Read and write gold-layer tables and related silver/lookup inputs.

This module contains the shared IO helpers used by gold-table builders to load
silver data, lookup tables, solar data, and to persist generated gold outputs.
"""

import logging
from pathlib import Path
from typing import Optional, Union

import pandas as pd

from src.data_contracts.gold import get_gold_contract
from src.data_contracts.gold.common import parse_gold_date_columns, validate_gold_columns
from src.data_contracts.silver.common import (
    DATASETS_DIR_NAME,
    LOCAL_TIMEZONE,
    SILVER_5MIN_RESOLUTION,
    SILVER_15MIN_RESOLUTION,
    TIME_LOCAL_COLUMN,
)
from src.data_contracts.silver.main_consumption import (
    MAIN_CONSUMPTION_GOLD_INPUT_COLUMNS,
    main_consumption_filename,
)
from src.data_contracts.silver.single_consumers import (
    SINGLE_CONSUMER_GOLD_INPUT_COLUMNS,
    consumer_consumption_filename,
)
from src.data_contracts.silver.solar import (
    SILVER_SOLAR_GOLD_INPUT_COLUMNS,
)
from src.gold_transformations.constants import (
    ANALYSIS_YEAR,
    SILVER_SINGLE_DEVICE_FOLDER_BY_GOLD_LABEL,
    TOTAL_DEVICE_LABEL,
)
from src.gold_transformations.reporting_time import in_analysis_year, sum_autumn_clock_hour
from src.pipeline_logging import display_log_path
from src.project_paths import (
    DATA_DIR,
    GOLD_DIR,
    LOOKUP_DIR,
    MAIN_CONSUMPTION_SILVER_DATASETS_DIR,
    SILVER_DIR,
    SINGLE_CONSUMERS_SILVER_DIR,
    SOLAR_TOTAL_5MIN_PATH,
)
from src.quality_metrics import complete_interval_mask, resample_local_quarters

logger = logging.getLogger('energy_pipeline.gold.io')

DATA_ROOT = DATA_DIR
SILVER_ROOT = SILVER_DIR
LOOKUP_ROOT = LOOKUP_DIR
GOLD_ROOT = GOLD_DIR
EXPECTED_5MIN_SLOTS_PER_15MIN = 3


# ----- generic gold and lookup IO functions -----
def save_gold_table(df: pd.DataFrame, group: str, file_name: str) -> None:
    """Save one gold table as CSV in the configured gold output directory."""
    contract = get_gold_contract(group, file_name)
    if contract is not None:
        validate_gold_columns(df, contract)

    output_dir = GOLD_ROOT / group
    output_dir.mkdir(parents=True, exist_ok=True)
    save_path = output_dir / f'{file_name}.csv'
    df.to_csv(save_path, index=False)
    logger.info('Saved %s rows: %s', len(df), display_log_path(save_path))


def read_gold_table(file_name: str, group: str) -> pd.DataFrame:
    """Read one previously saved gold table from disk."""
    path = GOLD_ROOT / group / f'{file_name}.csv'
    logger.debug('Reading Gold table: %s', display_log_path(path))
    df = pd.read_csv(path, header=0)
    contract = get_gold_contract(group, file_name)
    if contract is None:
        return df
    return parse_gold_date_columns(df, contract)


def read_lookup_table(file_name: str) -> pd.DataFrame:
    """Read one lookup table from the lookup directory."""
    path = LOOKUP_ROOT / file_name
    logger.debug('Reading lookup table: %s', display_log_path(path))
    return pd.read_csv(path, header=0)


def _require_quality_flags(df: pd.DataFrame, columns: tuple[str, ...], csv_path: Path) -> None:
    """Reject invalid quality flags while retaining missing evidence unchanged."""
    for column in columns:
        if not df[column].dropna().isin([True, False]).all():
            raise ValueError(
                f'Invalid quality flag {column} in {display_log_path(csv_path)}: expected booleans or missing values.'
            )


def _require_numeric_measurements(df: pd.DataFrame, columns: tuple[str, ...], csv_path: Path) -> None:
    """Require numeric measurements without changing values or missing evidence."""
    for column in columns:
        values = df[column].dropna()
        if not values.empty and (not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values)):
            raise ValueError(
                f'Invalid measurement {column} in {display_log_path(csv_path)}: expected numbers or missing values.'
            )


def _select_analysis_year(df: pd.DataFrame, csv_path: Optional[Path] = None) -> pd.DataFrame:
    """Keep the shared analysis within the configured local calendar year."""
    local_times = pd.to_datetime(df[TIME_LOCAL_COLUMN])
    retained = in_analysis_year(local_times, ANALYSIS_YEAR)
    excluded = len(df) - int(retained.sum())
    if excluded and csv_path is not None:
        missing = int(local_times.isna().sum())
        logger.info(
            '%s: excluded %s rows outside analysis year %s and %s without timestamps.',
            display_log_path(csv_path),
            excluded - missing,
            ANALYSIS_YEAR,
            missing,
        )
    return df.loc[retained].copy()


# ----- functions for silver total consumption IO -----
def read_silver_total_consumption(
    path: Optional[Union[str, Path]] = None,
    res: str = SILVER_5MIN_RESOLUTION,
) -> pd.DataFrame:
    """Read silver total-consumption data in the canonical gold IO schema."""
    if path is None:
        path = MAIN_CONSUMPTION_SILVER_DATASETS_DIR / main_consumption_filename(res)

    path = Path(path)
    df = _select_analysis_year(pd.read_csv(path, parse_dates=[TIME_LOCAL_COLUMN]), path)

    missing = [col for col in MAIN_CONSUMPTION_GOLD_INPUT_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f'Missing required columns in total consumption CSV: {missing}')

    _require_quality_flags(df, ('has_interpolated_input', 'is_low_coverage_day'), path)
    _require_numeric_measurements(df, ('power_kw', 'energy_kwh'), path)
    df['power_w'] = df['power_kw'] * 1000
    df['energy_wh'] = df['energy_kwh'] * 1000

    df = df[
        [
            'time_local',
            'power_w',
            'power_kw',
            'energy_wh',
            'energy_kwh',
            'has_interpolated_input',
            'is_low_coverage_day',
        ]
    ]
    return sum_autumn_clock_hour(df)


# ----- functions for combined silver device IO -----
def read_all_silver_devices(
    path_base: Optional[Path] = None,
    resolutions: Optional[list[str]] = None,
    including_total: bool = True,
) -> pd.DataFrame:
    """Read and combine all required silver device tables across resolutions."""
    if path_base is None:
        path_base = SINGLE_CONSUMERS_SILVER_DIR
    if resolutions is None:
        resolutions = ['5min']

    logger.debug('Reading Silver devices: resolutions=%s, including_total=%s', resolutions, including_total)

    device_frames = []
    if SILVER_5MIN_RESOLUTION in resolutions:
        device_frames.append(read_silver_single_devices(path_base=path_base, res_min=SILVER_5MIN_RESOLUTION))
    if SILVER_15MIN_RESOLUTION in resolutions:
        device_frames.append(read_silver_single_devices(path_base=path_base, res_min=SILVER_15MIN_RESOLUTION))

    if not device_frames:
        raise ValueError('At least one supported resolution must be requested.')

    df_combined = pd.concat(device_frames, ignore_index=True)

    if including_total:
        df_silver_total_5min = read_silver_total_consumption(res='5min')
        df_combined = _add_silver_total_to_devices(df_combined, df_silver_total_5min)

    return df_combined


def read_silver_device_input_views() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the five-minute view and combined five- and fifteen-minute rows, including site totals."""
    combined = read_all_silver_devices(
        resolutions=[SILVER_5MIN_RESOLUTION, SILVER_15MIN_RESOLUTION],
        including_total=True,
    )
    five_minute = combined.loc[combined['resolution'] == SILVER_5MIN_RESOLUTION].copy()
    return five_minute, combined


# ----- functions for silver single-device IO -----
def read_silver_single_devices(
    path_base: Optional[Path] = None,
    res_min: str = SILVER_5MIN_RESOLUTION,
) -> pd.DataFrame:
    """Read silver single-device consumption files into the canonical long schema."""
    if path_base is None:
        path_base = SINGLE_CONSUMERS_SILVER_DIR
    path_base = Path(path_base)

    device_frames: list[pd.DataFrame] = []

    for logical_name, folder_name in SILVER_SINGLE_DEVICE_FOLDER_BY_GOLD_LABEL.items():
        device_frames.append(
            _read_single_device_frame(
                path_base=path_base,
                folder_name=folder_name,
                logical_name=logical_name,
                res_min=res_min,
            )
        )

    df_all = pd.concat(device_frames, ignore_index=True)
    df_all['resolution'] = res_min
    return df_all


def _read_single_device_frame(
    path_base: Path,
    folder_name: str,
    logical_name: str,
    res_min: str,
) -> pd.DataFrame:
    """Read and standardise one silver single-device dataframe."""
    csv_path = _build_single_device_csv_path(path_base, folder_name, res_min)
    df = pd.read_csv(csv_path)
    return _format_single_device_frame(df, csv_path, logical_name)


def _build_single_device_csv_path(
    path_base: Path,
    folder_name: str,
    res_min: str,
) -> Path:
    """Build the expected CSV path for one silver single-device export."""
    device_dir = path_base / folder_name / DATASETS_DIR_NAME
    return device_dir / consumer_consumption_filename(folder_name, res_min)


def _format_single_device_frame(
    df: pd.DataFrame,
    csv_path: Path,
    logical_name: str,
) -> pd.DataFrame:
    """Validate and reshape one silver single-device dataframe to the canonical schema."""
    df = df.copy()

    if 'energy_wh' not in df.columns and 'energy_Wh' in df.columns:
        df = df.rename(columns={'energy_Wh': 'energy_wh'})

    missing = [column for column in SINGLE_CONSUMER_GOLD_INPUT_COLUMNS if column not in df.columns]
    if missing:
        raise ValueError(f'Missing required columns in {csv_path}: {missing}')

    _require_quality_flags(df, ('has_incomplete_input', 'is_low_coverage_day'), csv_path)
    _require_numeric_measurements(df, ('power_w', 'energy_wh'), csv_path)
    if 'time_utc' in df and df['time_utc'].notna().all():
        df['time_local'] = pd.to_datetime(df['time_utc'], utc=True).dt.tz_convert(LOCAL_TIMEZONE)
    else:
        df['time_local'] = df['time_local'].apply(lambda x: pd.Timestamp(x.split('+')[0]))
    df = _select_analysis_year(df, csv_path)

    df['device'] = logical_name
    df['power_kw'] = df['power_w'] / 1000
    df['energy_kwh'] = df['energy_wh'] / 1000

    return sum_autumn_clock_hour(
        df[
            [
                'device',
                'time_local',
                'power_w',
                'power_kw',
                'energy_wh',
                'energy_kwh',
                'has_incomplete_input',
                'is_low_coverage_day',
            ]
        ]
    )


# ----- functions for adding total consumption to device tables -----
def _add_silver_total_to_devices(
    df_devices: pd.DataFrame,
    df_total_consumption: pd.DataFrame,
) -> pd.DataFrame:
    """Append total-consumption rows to the combined device dataframe."""
    df_dev = df_devices.copy()
    df_total = df_total_consumption.copy()

    resolutions = df_dev['resolution'].unique().tolist()
    df_total['has_incomplete_input'] = df_total[['power_kw', 'energy_kwh']].isna().any(axis=1)
    df_total['resolution'] = SILVER_5MIN_RESOLUTION
    df_total['device'] = TOTAL_DEVICE_LABEL
    frames = [df_dev]

    if SILVER_5MIN_RESOLUTION in resolutions:
        frames.append(df_total)

    if SILVER_15MIN_RESOLUTION in resolutions:
        frames.append(_resample_total_consumption_to_15min(df_total))

    df_combined = pd.concat(frames, ignore_index=True)
    df_combined = df_combined.set_index('time_local')
    df_combined = df_combined.sort_index()
    df_combined['time_local'] = df_combined.index
    return df_combined


def _resample_total_consumption_to_15min(df_total: pd.DataFrame) -> pd.DataFrame:
    """Resample total consumption and flag incomplete 15-minute inputs."""
    total_5min = df_total.set_index('time_local').copy()
    total_5min['_is_complete_slot'] = (
        complete_interval_mask(total_5min['power_kw'], total_5min['has_incomplete_input'])
        & total_5min['energy_kwh'].notna()
    )
    df_total_15 = resample_local_quarters(
        total_5min,
        power_w=('power_w', 'mean'),
        power_kw=('power_kw', 'mean'),
        energy_wh=('energy_wh', lambda values: values.sum(min_count=1)),
        energy_kwh=('energy_kwh', lambda values: values.sum(min_count=1)),
        has_interpolated_input=('has_interpolated_input', lambda values: values.astype('boolean').any(skipna=False)),
        is_low_coverage_day=('is_low_coverage_day', 'any'),
        _complete_slots=('_is_complete_slot', 'sum'),
    )
    df_total_15['has_incomplete_input'] = df_total_15['_complete_slots'] < EXPECTED_5MIN_SLOTS_PER_15MIN
    df_total_15 = df_total_15.drop(columns=['_complete_slots'])
    df_total_15['resolution'] = SILVER_15MIN_RESOLUTION
    df_total_15['device'] = TOTAL_DEVICE_LABEL
    df_total_15['time_local'] = df_total_15.index
    return df_total_15


# ----- functions for silver solar IO -----
def read_silver_solar(
    path_base: Optional[Path] = None,
    resolutions: Optional[list[str]] = None,
) -> pd.DataFrame:
    """Read silver solar data at one or more requested resolutions."""
    if path_base is None:
        path_base = SOLAR_TOTAL_5MIN_PATH
    if resolutions is None:
        resolutions = [SILVER_5MIN_RESOLUTION]

    df_energy_5min = pd.read_csv(path_base, header=0, usecols=SILVER_SOLAR_GOLD_INPUT_COLUMNS)
    _require_numeric_measurements(df_energy_5min, ('power_w', 'power_kw', 'energy_wh', 'energy_kwh'), Path(path_base))
    df_energy_5min[TIME_LOCAL_COLUMN] = pd.to_datetime(df_energy_5min[TIME_LOCAL_COLUMN])
    df_energy_5min = sum_autumn_clock_hour(_select_analysis_year(df_energy_5min, Path(path_base)))
    final_frames = []

    if SILVER_5MIN_RESOLUTION in resolutions:
        df_5min = df_energy_5min.copy()
        df_5min['resolution'] = SILVER_5MIN_RESOLUTION
        final_frames.append(df_5min)

    if SILVER_15MIN_RESOLUTION in resolutions:
        final_frames.append(_resample_solar_to_15min(df_energy_5min))

    if not final_frames:
        raise ValueError('At least one supported solar resolution must be requested.')

    return pd.concat(final_frames, ignore_index=True)


def _resample_solar_to_15min(df_energy_5min: pd.DataFrame) -> pd.DataFrame:
    """Resample 5-minute solar data to 15-minute resolution."""
    df_resample = df_energy_5min.set_index('time_local')
    df_15min = resample_local_quarters(
        df_resample,
        power_w=('power_w', 'mean'),
        power_kw=('power_kw', 'mean'),
        energy_wh=('energy_wh', lambda values: values.sum(min_count=1)),
        energy_kwh=('energy_kwh', lambda values: values.sum(min_count=1)),
    )
    df_15min['resolution'] = SILVER_15MIN_RESOLUTION
    df_15min['time_local'] = df_15min.index
    return df_15min
