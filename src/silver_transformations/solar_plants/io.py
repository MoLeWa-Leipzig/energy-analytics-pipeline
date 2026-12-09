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

"""I/O helpers for solar plant raw data.

This module provides raw export loading, light normalisation, duplicate
timestamp handling, and output path preparation for the solar pipeline.
"""

import logging
import os

import pandas as pd

from src.pipeline_logging import display_log_path
from src.silver_transformations.solar_plants.plant_config import (
    PlantConfig,
    get_plant_configs,
    get_raw_plant_label_map,
)

logger = logging.getLogger('energy_pipeline.solar.io')

ENERGY_WH_PER_KW_5MIN = 1000 / 12


def ensure_parent_dir(file_path: str) -> None:
    """Create the parent directory for a file path if needed."""
    parent_dir = os.path.dirname(file_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)


def drop_duplicate_timestamps(df: pd.DataFrame, context: str = '') -> pd.DataFrame:
    """Remove duplicate timestamps while keeping the last occurrence."""
    duplicate_count = df.duplicated(subset=['timestamp'], keep='last').sum()
    if duplicate_count > 0:
        context_suffix = f' in {context}' if context else ''
        logger.warning(f'Dropping {duplicate_count} duplicate timestamps{context_suffix}.')
    return df.drop_duplicates(subset=['timestamp'], keep='last')


def _iter_raw_csv_paths(folder_path: str) -> list[str]:
    """Return all raw CSV file paths under a folder."""
    csv_paths = []

    def handle_scan_error(error: OSError) -> None:
        """Propagate failed scans while preserving the absent-root empty-input convention."""
        if isinstance(error, FileNotFoundError) and error.filename == folder_path:
            return
        raise error

    for root, _, files in os.walk(folder_path, onerror=handle_scan_error):
        for file in files:
            if file.endswith('.csv'):
                csv_paths.append(os.path.join(root, file))

    return csv_paths


def _log_excluded_raw_rows(raw_df: pd.DataFrame, file_path: str) -> None:
    """Report disjoint exclusion counts for one normalised raw export."""
    unknown_plant = raw_df['plant'].isna()
    invalid_reading = raw_df[['timestamp', 'power_kw']].isna().any(axis=1)
    unknown_count = int(unknown_plant.sum())
    invalid_count = int((~unknown_plant & invalid_reading).sum())
    if unknown_count or invalid_count:
        logger.warning(
            f'Excluded {unknown_count} row(s) with unknown plant and {invalid_count} row(s) '
            f'with invalid timestamp/power from {display_log_path(file_path)}.'
        )


def _load_raw_export(file_path: str, raw_plant_label_map: dict[str, str]) -> pd.DataFrame:
    """Load one raw export and normalise plant, power, and energy columns."""
    raw_df = pd.read_csv(file_path, skiprows=1, header=0)
    raw_df['timestamp'] = pd.to_datetime(raw_df['Time'], errors='coerce')
    raw_df['plant'] = raw_df['Plant name'].map(raw_plant_label_map)
    raw_df['power_kw'] = pd.to_numeric(raw_df['Real-time power(kW)'], errors='coerce')
    _log_excluded_raw_rows(raw_df, file_path)
    raw_df['power_w'] = raw_df['power_kw'] * 1000
    raw_df['energy_wh'] = raw_df['power_kw'] * ENERGY_WH_PER_KW_5MIN
    raw_df['energy_kwh'] = raw_df['energy_wh'] / 1000
    return raw_df


def _clean_plant_export(raw_df: pd.DataFrame, plant_config: PlantConfig) -> pd.DataFrame:
    """Extract and clean one plant from a normalised raw export."""
    plant_df = raw_df[raw_df['plant'] == plant_config.display_label].copy()
    plant_df = plant_df[['timestamp', 'power_w', 'power_kw', 'energy_wh', 'energy_kwh']]
    plant_df = plant_df.dropna(subset=['timestamp', 'power_kw'])
    plant_df = drop_duplicate_timestamps(
        plant_df,
        context=f'{plant_config.display_label} raw folder load',
    )
    plant_df = plant_df.sort_values('timestamp')
    return plant_df


def _combine_plant_frames(plant_config: PlantConfig, plant_frames: list[pd.DataFrame]) -> pd.DataFrame:
    """Combine cleaned raw frames for one plant."""
    if not plant_frames:
        return pd.DataFrame()

    plant_df = drop_duplicate_timestamps(
        pd.concat(plant_frames, ignore_index=True),
        context=f'{plant_config.display_label} combined',
    )
    return plant_df.sort_values('timestamp')


def load_plant_power_data_from_folder(folder_path: str) -> tuple[pd.DataFrame, ...]:
    """Load raw power exports and return one cleaned DataFrame per plant."""
    logger.debug(f'Loading raw solar power files from: {display_log_path(folder_path)}')
    plant_configs = get_plant_configs()
    raw_plant_label_map = dict(get_raw_plant_label_map())
    plant_frames_by_id = {plant.plant_id: [] for plant in plant_configs}
    csv_paths = _iter_raw_csv_paths(folder_path)

    for file_path in csv_paths:
        raw_df = _load_raw_export(file_path, raw_plant_label_map)
        for plant_config in plant_configs:
            plant_df = _clean_plant_export(raw_df, plant_config)
            plant_frames_by_id[plant_config.plant_id].append(plant_df)

    logger.info(f'Processed {len(csv_paths)} raw solar CSV file(s).')

    plant_dataframes = tuple(
        _combine_plant_frames(plant_config, plant_frames_by_id[plant_config.plant_id]) for plant_config in plant_configs
    )

    for plant_config, plant_df in zip(plant_configs, plant_dataframes):
        logger.info(f'Loaded {len(plant_df):,} cleaned row(s) for {plant_config.display_label}.')

    return plant_dataframes
