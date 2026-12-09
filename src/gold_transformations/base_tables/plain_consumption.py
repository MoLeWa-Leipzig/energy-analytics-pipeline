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

"""Build plain device-consumption exports for the split gold base pipeline."""

import logging
from pathlib import Path

import pandas as pd

from src.data_contracts.gold.base_tables import (
    GOLD_PLAIN_CONSUMPTION_GROUP,
    GOLD_PLAIN_DEVICE_CONSUMPTION_COLUMNS,
    GOLD_PLAIN_DEVICE_CONSUMPTION_PREFIX,
    gold_plain_device_consumption_contract,
)
from src.data_contracts.gold.common import validate_gold_columns
from src.gold_transformations.calendar_columns import (
    add_is_day_type_column,
    add_month_str,
    add_season_column,
    add_weekday_columns,
)
from src.gold_transformations.table_utils import resample_from_15min
from src.pipeline_logging import display_log_path
from src.project_paths import GOLD_DIR

logger = logging.getLogger('energy_pipeline.gold.base.plain')


def build_and_save_gold_plain_device_consumption(
    df_silver_devices: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """Build and save plain device-consumption exports."""
    logger.debug('Building plain device consumption tables across output resolutions')
    output_dir = GOLD_DIR / GOLD_PLAIN_CONSUMPTION_GROUP
    return _build_gold_plain_device_consumption(df_silver_devices, output_dir)


# ----- functions for plain device consumption calculation -----
def _build_gold_plain_device_consumption(
    df_silver_devices: pd.DataFrame,
    output_dir,
    file_format: str = 'csv',
) -> dict[str, pd.DataFrame]:
    """Build and save plain device-consumption tables at multiple resolutions."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    logger.debug('Writing plain device consumption tables to %s', display_log_path(output_dir))

    df = _prepare_plain_device_consumption_input(df_silver_devices)
    results = _build_plain_device_resolution_results(df)
    _save_plain_device_resolution_tables(results, output_dir, file_format)
    logger.info('Saved %s plain consumption tables: %s', len(results), display_log_path(output_dir))
    return results


def _prepare_plain_device_consumption_input(
    df_silver_devices: pd.DataFrame,
) -> pd.DataFrame:
    """Validate and prepare silver device data for plain-resolution exports."""
    df = df_silver_devices.copy()

    if 'time_local' not in df.columns:
        raise ValueError("df_silver_devices must contain a 'time_local' column")

    df = df.reset_index(drop=True)
    return df.sort_values(['device', 'time_local'])


def _build_plain_device_resolution_results(
    df: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """Build plain device-consumption outputs for all supported resolutions."""
    df_5min, df_15min = _split_plain_device_input_by_resolution(df)
    results: dict[str, pd.DataFrame] = {}

    if not df_5min.empty:
        results['5min'] = _sort_plain_device_resolution_output(df_5min)

    if not df_15min.empty:
        results['15min'] = _sort_plain_device_resolution_output(df_15min)
        results.update(_build_plain_device_coarser_resolutions(df_15min))

    return results


def _split_plain_device_input_by_resolution(
    df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split prepared plain-device input into native 5-minute and 15-minute frames."""
    df_5min = df[df['resolution'] == '5min'].copy()
    df_15min = df[df['resolution'] == '15min'].copy()
    return df_5min, df_15min


def _build_plain_device_coarser_resolutions(
    df_15min: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """Build 30-minute, 1-hour, and 1-day plain exports from 15-minute data."""
    coarser_results: dict[str, pd.DataFrame] = {}

    resolution_specs = [
        ('30min', '30min', 'left'),
        ('1h', 'hourly', 'left'),
        ('1D', 'daily', 'left'),
    ]

    for rule, resolution_label, closed in resolution_specs:
        df_resampled = resample_from_15min(df_15min, rule, resolution_label, closed=closed)
        if not df_resampled.empty:
            coarser_results[resolution_label] = _sort_plain_device_resolution_output(df_resampled)

    return coarser_results


def _sort_plain_device_resolution_output(
    df: pd.DataFrame,
) -> pd.DataFrame:
    """Sort a plain-resolution export frame by device and timestamp."""
    return df.sort_values(['device', 'time_local']).reset_index(drop=True)


def _save_plain_device_resolution_tables(
    results: dict[str, pd.DataFrame],
    output_dir: Path,
    file_format: str,
) -> None:
    """Enrich and persist plain device-consumption outputs for each resolution."""
    for res_label, df_out in results.items():
        logger.debug('Preparing plain consumption export for resolution %s with %s rows', res_label, len(df_out))
        df_out_enriched = _add_plain_device_export_context(df_out)
        contract = gold_plain_device_consumption_contract(res_label)
        validate_gold_columns(df_out_enriched, contract)
        filename = output_dir / f'{GOLD_PLAIN_DEVICE_CONSUMPTION_PREFIX}_{res_label}'
        _write_plain_device_resolution_output(df_out_enriched, filename, file_format)


def _add_plain_device_export_context(
    df_out: pd.DataFrame,
) -> pd.DataFrame:
    """Add calendar context columns used in plain device-consumption exports."""
    df_out = df_out.copy()
    df_out['date'] = pd.to_datetime(df_out['time_local']).dt.date
    df_out = add_month_str(df_out, date_col='date')
    df_out = add_weekday_columns(df_out, date_col='date')
    df_out = add_is_day_type_column(df_out, date_col='date')
    df_out = add_season_column(df_out, date_col='date')
    return df_out[list(GOLD_PLAIN_DEVICE_CONSUMPTION_COLUMNS)]


def _write_plain_device_resolution_output(
    df_out: pd.DataFrame,
    filename: Path,
    file_format: str,
) -> None:
    """Write one plain device-consumption export in the requested file format."""
    if file_format == 'parquet':
        df_out.to_parquet(f'{filename}.parquet', index=False)
    elif file_format == 'csv':
        df_out.to_csv(f'{filename}.csv', index=False)
    else:
        raise ValueError("file_format must be either 'parquet' or 'csv'")
    logger.debug('Saved %s rows: %s', len(df_out), display_log_path(f'{filename}.{file_format}'))
