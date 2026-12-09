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

"""Run the single-consumer preprocessing pipeline from cleaned raw input to silver outputs.

This module orchestrates the per-device preprocessing flow after raw DS cleaning.
It builds 30-second, 5-minute, and 15-minute datasets, applies outage masking and
short-gap interpolation, performs optional Emonio-based backfilling, and writes the
resulting silver datasets to disk.

The lower-level transformation logic lives in `resolution_outputs.py`; this
module is responsible for folder iteration, path construction, and pipeline stage
coordination.
"""

import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import Optional

import pandas as pd

from src.data_contracts.silver.common import (
    BEFORE_GAP_FILL_DIR_NAME,
    CLEANED_DIR_NAME,
    DATASETS_DIR_NAME,
    INTERMEDIATE_DIR_NAME,
    RAW_INVENTORY_DIR_NAME,
    SILVER_5MIN_RESOLUTION,
    SILVER_15MIN_RESOLUTION,
    SILVER_30S_RESOLUTION,
)
from src.data_contracts.silver.single_consumers import (
    SINGLE_CONSUMER_HELP_SOURCE,
    SINGLE_CONSUMER_MAIN_SOURCE,
    SINGLE_CONSUMER_SILVER_COLUMNS,
    SINGLE_CONSUMER_TRANSFORMATION_INPUT_COLUMNS,
    consumer_cleaned_filename,
    consumer_consumption_filename,
    consumer_emonio_cleaned_filename,
    consumer_prefill_filename,
    consumer_raw_inventory_filename,
    consumer_raw_minimal_filename,
)
from src.pipeline_logging import configure_console_logging, display_log_path
from src.project_paths import SINGLE_CONSUMERS_BRONZE_DIR, SINGLE_CONSUMERS_SILVER_DIR
from src.silver_transformations.single_consumers.cleaning import clean_raw_ds
from src.silver_transformations.single_consumers.config import DEVICE_FILL_THRESHOLDS_S, DEVICES_TO_CALC
from src.silver_transformations.single_consumers.io import (
    read_ds_columns,
    require_device_date_settings,
    require_device_fill_thresholds,
    save_df_as_csv,
)
from src.silver_transformations.single_consumers.raw_inventory import build_exploration_dataset
from src.silver_transformations.single_consumers.resolution_outputs import (
    aggregate_to_5min,
    aggregate_to_15min,
    backfill_15min_with_emonio,
    compute_outage_windows,
    compute_wh_per_step,
    interpolate_short_gaps,
    mask_outages,
    propagate_15min_fill_to_5min,
    resample_to_30s,
)
from src.silver_transformations.time_columns import normalise_silver_time_columns

logger = logging.getLogger('energy_pipeline.devices')

DEFAULT_BRONZE_DIR = SINGLE_CONSUMERS_BRONZE_DIR
DEFAULT_SILVER_DIR = SINGLE_CONSUMERS_SILVER_DIR
DEFAULT_MAIN_SOURCE = SINGLE_CONSUMER_MAIN_SOURCE
DEFAULT_HELP_SOURCE = SINGLE_CONSUMER_HELP_SOURCE


@dataclass(frozen=True)
class ConsumerPipelinePaths:
    """Resolved path layout for one single-consumer pipeline run."""

    raw_dir: Path
    fill_data_dir: Path
    exploration_dir: Path
    cleaned_dir: Path
    intermediate_dir: Path
    result_ds_dir: Path
    emonio_cleaned_path: Path

    @property
    def directories_to_create(self) -> tuple[Path, ...]:
        """Directories required before the pipeline can write outputs."""
        return (
            self.raw_dir,
            self.fill_data_dir,
            self.exploration_dir,
            self.cleaned_dir,
            self.intermediate_dir,
            self.result_ds_dir,
        )

    def ensure_directories(self) -> None:
        """Create all directories needed for this pipeline run."""
        for directory in self.directories_to_create:
            directory.mkdir(parents=True, exist_ok=True)


@contextmanager
def _device_analysis_report(report_path: Path, device_key: str) -> Iterator[None]:
    """Capture bounded existing analyses, restore logging, then save the report.

    Only the dedicated analysis logger is temporarily routed away from the console.
    Report IO is explicit so failures propagate rather than being swallowed by a
    logging file handler. Device runs are sequential, as in the existing runner.
    """
    analysis = logging.getLogger('energy_pipeline.devices.analysis')
    previous_level, previous_propagate = analysis.level, analysis.propagate
    with StringIO() as details:
        handler = logging.StreamHandler(details)
        handler.setFormatter(logging.Formatter('%(message)s'))
        analysis.addHandler(handler)
        analysis.setLevel(logging.DEBUG)
        analysis.propagate = False
        try:
            analysis.debug('Device analysis: %s', device_key)
            yield
        finally:
            analysis.removeHandler(handler)
            handler.close()
            analysis.setLevel(previous_level)
            analysis.propagate = previous_propagate
        content = details.getvalue()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(content, encoding='utf-8')
    logger.info('Device %s analysis: %s', device_key, display_log_path(report_path))


def _find_configured_device_folders(base_dir: Path, devices: Sequence[str]) -> list[Path]:
    """Return direct subfolders whose names are present in the configured device list."""
    valid_devices = {device.lower() for device in devices}
    return sorted([path for path in base_dir.iterdir() if path.is_dir() and path.name.lower() in valid_devices])


def _build_pipeline_paths(
    bronze_folder: Path,
    silver_folder: Path,
    main_source: str,
    help_source: str,
) -> ConsumerPipelinePaths:
    """Build the standard folder layout for one consumer pipeline run."""
    return ConsumerPipelinePaths(
        raw_dir=bronze_folder / main_source,
        fill_data_dir=bronze_folder / help_source,
        exploration_dir=silver_folder / RAW_INVENTORY_DIR_NAME,
        cleaned_dir=silver_folder / CLEANED_DIR_NAME,
        intermediate_dir=silver_folder / INTERMEDIATE_DIR_NAME / BEFORE_GAP_FILL_DIR_NAME,
        result_ds_dir=silver_folder / DATASETS_DIR_NAME,
        emonio_cleaned_path=(silver_folder / CLEANED_DIR_NAME / consumer_emonio_cleaned_filename(silver_folder.name)),
    )


def _load_cleaned_power_data(cleaned_csv_path: Path, device_key: str) -> Optional[pd.DataFrame]:
    """Load cleaned power input for one device."""
    logger.debug(f'Reading cleaned input from: {display_log_path(cleaned_csv_path)}')
    df = read_ds_columns(
        cleaned_csv_path,
        min_cols=SINGLE_CONSUMER_TRANSFORMATION_INPUT_COLUMNS,
        time_col='time_utc',
    )
    if df is None:
        logger.warning(f'No cleaned input could be read for device: {device_key}')
        return None
    return df.rename(columns={'power_watt_abs': 'power_w'})


def _get_fill_threshold_s(device_key: str) -> int:
    """Return the selected device's interpolation threshold in seconds."""
    fill_threshold_s = DEVICE_FILL_THRESHOLDS_S[device_key]
    logger.debug('Using interpolation threshold: %ss for device type: %s', fill_threshold_s, device_key)
    return fill_threshold_s


def _save_prefill_30s(df_30s: pd.DataFrame, before_fill_dir: Path, device_key: str) -> None:
    """Save the 30-second intermediate dataset before gap filling."""
    output_path = before_fill_dir / consumer_prefill_filename(device_key, SILVER_30S_RESOLUTION)
    df_30s.to_csv(output_path, index=False)
    logger.debug(f'Saved intermediate 30-second dataset to: {display_log_path(output_path)}')


def _save_silver_dataset(df: pd.DataFrame, output_path: Path) -> pd.DataFrame:
    """Normalise device timestamps, write the standard columns and return the normalised frame."""
    normalised = normalise_silver_time_columns(df)
    save_df_as_csv(normalised, str(output_path), column_order=SINGLE_CONSUMER_SILVER_COLUMNS)
    return normalised


def _build_prefill_datasets(
    df: pd.DataFrame,
    outages: list[dict],
    fill_threshold_s: int,
    before_fill_dir: Path,
    device_key: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build and save intermediate datasets before Emonio backfilling."""
    logger.debug('Building intermediate datasets before gap filling')
    df_30s = resample_to_30s(df)
    df_30s = df_30s[['time_utc', 'time_local', 'power_w']]
    df_30s = normalise_silver_time_columns(df_30s)
    _save_prefill_30s(df_30s, before_fill_dir, device_key)

    df_30s = mask_outages(df_30s, outages)
    df_30s = interpolate_short_gaps(df_30s, fill_threshold_s=fill_threshold_s)
    df_30s = compute_wh_per_step(df_30s, step_seconds=30)

    df_5min = aggregate_to_5min(df_30s)
    df_5min = _save_silver_dataset(
        df_5min,
        before_fill_dir / consumer_prefill_filename(device_key, SILVER_5MIN_RESOLUTION),
    )

    df_15min = aggregate_to_15min(df_5min)
    df_15min = _save_silver_dataset(
        df_15min,
        before_fill_dir / consumer_prefill_filename(device_key, SILVER_15MIN_RESOLUTION),
    )
    return df_5min, df_15min


def _backfill_and_save_15min(
    df_15min: pd.DataFrame,
    paths: ConsumerPipelinePaths,
    device_key: str,
) -> pd.DataFrame:
    """Backfill and save final 15-minute silver data."""
    logger.debug('Attempting Emonio-based backfilling for 15-minute data')
    df_15min_filled = backfill_15min_with_emonio(
        df_15min,
        emonio_dir=str(paths.fill_data_dir),
        emonio_cleaned_output_path=str(paths.emonio_cleaned_path),
    )
    if df_15min_filled is None or df_15min_filled.empty:
        logger.debug('Emonio fill returned no usable data. Falling back to the original 15-minute dataset.')
        df_15min_filled = df_15min

    df_15min_filled = _save_silver_dataset(
        df_15min_filled,
        paths.result_ds_dir / consumer_consumption_filename(device_key, SILVER_15MIN_RESOLUTION),
    )
    return df_15min_filled


def _propagate_and_save_5min(
    df_5min: pd.DataFrame,
    df_15min_filled: pd.DataFrame,
    save_dir: Path,
    device_key: str,
) -> pd.DataFrame:
    """Propagate filled 15-minute values and save final 5-minute silver data."""
    logger.debug('Propagating filled 15-minute values back to the 5-minute dataset')
    df_5min_filled = propagate_15min_fill_to_5min(
        df_5min=df_5min,
        df_15min_filled=df_15min_filled,
    )
    df_5min_filled = _save_silver_dataset(
        df_5min_filled,
        save_dir / consumer_consumption_filename(device_key, SILVER_5MIN_RESOLUTION),
    )
    return df_5min_filled


def _preprocess_to_silver(
    paths: ConsumerPipelinePaths,
    device_key: str,
) -> Optional[pd.DataFrame]:
    """Transform one cleaned consumer CSV into silver-resolution outputs.

    Parameters
    ----------
    paths:
        Resolved folder layout for the current device pipeline.
    device_key:
        Device identifier used in output filenames.

    Returns
    -------
    Optional[pd.DataFrame]
        5-minute prefill dataframe after the final tables have been written,
        or `None` if the cleaned input could not be read.
    """
    logger.debug(f'Starting silver preprocessing for device: {device_key}')
    cleaned_csv_path = paths.cleaned_dir / consumer_cleaned_filename(device_key)
    df = _load_cleaned_power_data(cleaned_csv_path, device_key)
    if df is None:
        return None

    fill_threshold_s = _get_fill_threshold_s(device_key)
    outages = compute_outage_windows(
        df['time_utc'],
        fill_threshold_s=fill_threshold_s,
        min_window_s=600,
        factor=5,
    )

    paths.intermediate_dir.mkdir(parents=True, exist_ok=True)

    df_5min, df_15min = _build_prefill_datasets(
        df=df,
        outages=outages,
        fill_threshold_s=fill_threshold_s,
        before_fill_dir=paths.intermediate_dir,
        device_key=device_key,
    )
    df_15min_filled = _backfill_and_save_15min(
        df_15min,
        paths,
        device_key,
    )
    _propagate_and_save_5min(df_5min, df_15min_filled, paths.result_ds_dir, device_key)

    logger.info('Device %s datasets: %s', device_key, display_log_path(paths.result_ds_dir))
    return df_5min


def _build_device_tables(
    bronze_folder: Path,
    silver_base_dir: Path,
    *,
    device_key: str,
    drop_ab_nan: bool,
    main_source: str,
    help_source: str,
) -> Optional[str]:
    """Inventory, clean and write one device's tables; return None on completion or a skip reason."""
    silver_folder = silver_base_dir / device_key
    paths = _build_pipeline_paths(
        bronze_folder=bronze_folder,
        silver_folder=silver_folder,
        main_source=main_source,
        help_source=help_source,
    )
    paths.ensure_directories()

    with _device_analysis_report(paths.exploration_dir / f'{device_key}_analysis.txt', device_key):
        logger.debug(f'Bronze source folder: {display_log_path(bronze_folder)}')
        logger.debug(f'Silver output folder: {display_log_path(silver_folder)}')
        logger.debug(f'Cleaning outputs will be written to: {display_log_path(paths.cleaned_dir)}')
        logger.debug(f'Silver datasets will be written to: {display_log_path(paths.result_ds_dir)}')

        logger.debug('Building raw inventory outputs')
        build_exploration_dataset(
            input_folder=str(paths.raw_dir),
            output_folder=str(paths.exploration_dir),
            minimal_name=consumer_raw_minimal_filename(device_key),
            inventory_name=consumer_raw_inventory_filename(device_key),
        )

        cleaned_df = clean_raw_ds(
            str(paths.raw_dir),
            str(paths.cleaned_dir),
            main_name=device_key,
            drop_ab_nans=drop_ab_nan,
        )
        if cleaned_df is None:
            logger.warning('Device %s: cleaning returned no usable data; preprocessing skipped', device_key)
            logging.getLogger('energy_pipeline.devices.analysis').debug(
                'No usable cleaning input; preprocessing skipped'
            )
            return 'no usable source data'

        prefill_5min = _preprocess_to_silver(
            paths=paths,
            device_key=device_key,
        )
        if prefill_5min is None:
            return 'no readable cleaned input'
    return None


def _log_device_outcome(device_outcomes: dict[str, Optional[str]]) -> None:
    """Log which requested devices wrote both tables and why others were skipped."""
    written = [device for device, reason in device_outcomes.items() if reason is None]
    skipped = [f'{device} ({reason})' for device, reason in device_outcomes.items() if reason is not None]
    written_names = ', '.join(written) or 'none'
    summary = (
        f'Wrote both final tables for {len(written)} of {len(device_outcomes)} requested devices ({written_names}).'
    )
    if skipped:
        logger.warning('Silver device refresh incomplete. %s Skipped %s.', summary, ', '.join(skipped))
    else:
        logger.info('Silver device refresh complete. %s', summary)


def _warn_if_reusing_device_output(silver_dir: Path) -> None:
    """Warn that a rerun may leave earlier files for skipped devices."""
    if silver_dir.is_dir() and any(silver_dir.iterdir()):
        logger.warning(
            'Existing Silver device output at %s. This run may overwrite some files and leave older tables '
            'for skipped devices. Check the device summary before running Gold.',
            display_log_path(silver_dir),
        )


def _log_device_run_inputs(
    device_folders: Sequence[Path],
    bronze_dir: Path,
    silver_dir: Path,
) -> None:
    """Report available device folders and warn about reusing existing output."""
    _warn_if_reusing_device_output(silver_dir)
    if not device_folders:
        logger.warning(f'No valid consumer folders found in: {display_log_path(bronze_dir)}')
    else:
        logger.info(f'Found {len(device_folders)} configured device folder(s) to process.')


def run_single_consumers_pipeline(
    bronze_base_dir: str = str(DEFAULT_BRONZE_DIR),
    silver_base_dir: str = str(DEFAULT_SILVER_DIR),
    main_source: str = DEFAULT_MAIN_SOURCE,
    help_source: str = DEFAULT_HELP_SOURCE,
) -> None:
    """Discover device inputs, build each device's tables and report the outcomes."""
    require_device_date_settings()
    require_device_fill_thresholds()
    bronze_dir = Path(bronze_base_dir)
    silver_dir = Path(silver_base_dir)
    device_folders = _find_configured_device_folders(bronze_dir, DEVICES_TO_CALC)
    _log_device_run_inputs(device_folders, bronze_dir, silver_dir)
    device_outcomes: dict[str, Optional[str]] = {device.lower(): 'input folder missing' for device in DEVICES_TO_CALC}

    for bronze_folder in device_folders:
        device_key = bronze_folder.name.lower()
        logger.info(f'Processing device: {device_key}')
        device_outcomes[device_key] = _build_device_tables(
            bronze_folder,
            silver_dir,
            device_key=device_key,
            drop_ab_nan=True,
            main_source=main_source,
            help_source=help_source,
        )
    _log_device_outcome(device_outcomes)


def main() -> None:
    """Run the full configured single-consumer preprocessing pipeline."""
    run_single_consumers_pipeline(
        bronze_base_dir=str(DEFAULT_BRONZE_DIR),
        silver_base_dir=str(DEFAULT_SILVER_DIR),
        main_source=DEFAULT_MAIN_SOURCE,
        help_source=DEFAULT_HELP_SOURCE,
    )


if __name__ == '__main__':
    configure_console_logging()
    main()
