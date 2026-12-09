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

"""Long-format total solar dataset builders.

This module converts wide total solar outputs into long plant-level tables for
downstream analysis.
"""

import logging
import os
from typing import Optional

import pandas as pd

from src.data_contracts.silver.common import TIME_LOCAL_COLUMN, TIME_UTC_COLUMN
from src.pipeline_logging import display_log_path
from src.silver_transformations.solar_plants.config import (
    TOTAL_SOLAR_RESOLUTION_LABELS,
    total_solar_wide_filename,
)
from src.silver_transformations.solar_plants.plant_config import PlantConfig, get_plant_configs

logger = logging.getLogger('energy_pipeline.solar.total_long')


def _pivot_single_plant(df: pd.DataFrame, plant_config: PlantConfig) -> pd.DataFrame:
    """Convert one plant's wide-format columns into the standard long-format schema."""
    plant_prefix = plant_config.plant_id
    plant_df = df[
        [
            TIME_LOCAL_COLUMN,
            TIME_UTC_COLUMN,
            f'{plant_prefix}_energy_wh',
            f'{plant_prefix}_energy_kwh',
            f'{plant_prefix}_power_w',
            f'{plant_prefix}_power_kw',
            f'{plant_prefix}_has_incomplete_input',
            f'{plant_prefix}_coverage_ratio',
        ]
    ].copy()
    plant_df['plant'] = plant_config.display_label
    plant_df.rename(
        columns={
            f'{plant_prefix}_energy_wh': 'energy_wh',
            f'{plant_prefix}_energy_kwh': 'energy_kwh',
            f'{plant_prefix}_power_w': 'power_w',
            f'{plant_prefix}_power_kw': 'power_kw',
            f'{plant_prefix}_has_incomplete_input': 'has_incomplete_input',
            f'{plant_prefix}_coverage_ratio': 'pv_coverage_ratio',
        },
        inplace=True,
    )
    return plant_df


def _pivot_configured_plants(
    df: pd.DataFrame,
    plant_configs: tuple[PlantConfig, ...],
    resolution: Optional[str] = None,
) -> pd.DataFrame:
    """Pivot configured plant columns into one long-format DataFrame."""
    long_frames = []
    for plant_config in plant_configs:
        plant_df = _pivot_single_plant(df, plant_config)
        if resolution is not None:
            plant_df['resolution'] = resolution
        long_frames.append(plant_df)

    long_df = pd.concat(long_frames, ignore_index=True)
    long_df.sort_values(by=[TIME_LOCAL_COLUMN, 'plant'], inplace=True)
    return long_df


def build_total_long_csv(
    input_csv_path: str,
    output_csv_path: str,
    plant_configs: Optional[tuple[PlantConfig, ...]] = None,
) -> pd.DataFrame:
    """Pivot one combined total-energy CSV into a long plant-level CSV."""
    logger.debug(f'Pivoting single wide-format solar file: {display_log_path(input_csv_path)}')
    plant_configs = get_plant_configs() if plant_configs is None else plant_configs
    combined_df = pd.read_csv(input_csv_path, parse_dates=[TIME_LOCAL_COLUMN, TIME_UTC_COLUMN])
    long_df = _pivot_configured_plants(combined_df, plant_configs)
    output_dir = os.path.dirname(output_csv_path)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
    long_df.to_csv(output_csv_path, index=False)
    logger.debug(f'Saved long-format plant-level output to: {display_log_path(output_csv_path)}')
    return long_df


def build_all_total_long_resolutions(
    input_folder: str,
    output_csv: str,
    plant_configs: Optional[tuple[PlantConfig, ...]] = None,
) -> Optional[pd.DataFrame]:
    """Pivot all available total-energy resolution files into one combined long-format CSV."""
    logger.debug(f'Pivoting all available total-energy resolutions from: {display_log_path(input_folder)}')
    plant_configs = get_plant_configs() if plant_configs is None else plant_configs
    long_frames = []

    for resolution_label in TOTAL_SOLAR_RESOLUTION_LABELS:
        file_path = os.path.join(input_folder, total_solar_wide_filename(resolution_label))
        try:
            combined_df = pd.read_csv(file_path, parse_dates=[TIME_LOCAL_COLUMN, TIME_UTC_COLUMN])
            long_df = _pivot_configured_plants(combined_df, plant_configs, resolution=resolution_label)
            long_frames.append(long_df)
            logger.debug(f'Loaded and pivoted resolution file: {display_log_path(file_path)}')
        except FileNotFoundError:
            logger.warning(f'File not found, skipping resolution: {display_log_path(file_path)}')
        except Exception as exc:
            logger.error(f'Error processing {display_log_path(file_path)}: {exc}')

    if long_frames:
        final_df = pd.concat(long_frames, ignore_index=True)
        final_df.sort_values(by=[TIME_LOCAL_COLUMN, 'plant', 'resolution'], inplace=True)
        output_dir = os.path.dirname(output_csv)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
        final_df.to_csv(output_csv, index=False)
        logger.debug(f'Saved combined long-format output to: {display_log_path(output_csv)}')
        return final_df

    logger.error('No resolution files were successfully loaded for pivoting.')
    return None
