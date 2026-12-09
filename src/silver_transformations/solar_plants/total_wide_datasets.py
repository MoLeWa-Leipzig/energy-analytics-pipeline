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

"""Wide-format total solar dataset builders.

This module combines plant-level 5-minute solar outputs, calculates total power
and energy, and writes total outputs for all supported resolutions.
"""

import logging
import os
from typing import Optional

import pandas as pd

from src.data_contracts.silver.common import TIME_LOCAL_COLUMN
from src.pipeline_logging import display_log_path
from src.quality_metrics import valid_local_time_mask
from src.silver_transformations.solar_plants.aggregation import add_solar_quality_columns, aggregate_solar_energy
from src.silver_transformations.solar_plants.config import ENERGY_RESOLUTIONS, total_solar_wide_filename
from src.silver_transformations.time_columns import add_silver_time_columns

logger = logging.getLogger('energy_pipeline.solar.total_wide')


def _load_5min_plant_energy(path: str, plant_index: int) -> pd.DataFrame:
    """Load one plant's 5-minute energy file and rename columns with a plant prefix."""
    plant_df = pd.read_csv(path)
    plant_df[TIME_LOCAL_COLUMN] = pd.to_datetime(plant_df[TIME_LOCAL_COLUMN], errors='coerce')
    plant_df['energy_wh'] = pd.to_numeric(plant_df['energy_wh'], errors='coerce')
    plant_df['energy_kwh'] = pd.to_numeric(plant_df['energy_kwh'], errors='coerce')
    plant_df['power_w'] = pd.to_numeric(plant_df['power_w'], errors='coerce')
    plant_df['power_kw'] = pd.to_numeric(plant_df['power_kw'], errors='coerce')
    plant_df = plant_df.loc[valid_local_time_mask(plant_df[TIME_LOCAL_COLUMN])].copy()
    plant_df = plant_df.rename(
        columns={
            'energy_wh': f'pv{plant_index}_energy_wh',
            'energy_kwh': f'pv{plant_index}_energy_kwh',
            'power_w': f'pv{plant_index}_power_w',
            'power_kw': f'pv{plant_index}_power_kw',
        }
    )
    plant_df = plant_df.set_index(TIME_LOCAL_COLUMN)
    return plant_df[
        [
            f'pv{plant_index}_energy_wh',
            f'pv{plant_index}_energy_kwh',
            f'pv{plant_index}_power_w',
            f'pv{plant_index}_power_kw',
        ]
    ]


def _aggregate_total_5min_energy(total_5min_df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Aggregate total 5-minute energy data to a coarser resolution."""
    return aggregate_solar_energy(total_5min_df, rule)


def _empty_plant_energy(plant_index: int) -> pd.DataFrame:
    """Keep a skipped plant's columns without inventing readings or timestamps."""
    return pd.DataFrame(
        columns=[f'pv{plant_index}_{value}' for value in ('energy_wh', 'energy_kwh', 'power_w', 'power_kw')],
        index=pd.DatetimeIndex([], name=TIME_LOCAL_COLUMN),
        dtype=float,
    )


def _combine_plant_energy_frames(plant_paths: list[Optional[str]]) -> pd.DataFrame:
    """Align supplied files; None marks a skipped plant, retaining its positional columns."""
    plant_frames = []
    for plant_number, path in enumerate(plant_paths, start=1):
        if path is None:
            plant_frames.append(_empty_plant_energy(plant_number))
            continue
        logger.debug(f'Loading plant input file: {display_log_path(path)}')
        plant_df = _load_5min_plant_energy(path, plant_number)
        plant_frames.append(plant_df)

    return pd.concat(plant_frames, axis=1)


def _add_total_energy_columns(total_5min_df: pd.DataFrame) -> pd.DataFrame:
    """Add total energy and power columns across all plant columns."""
    total_df = total_5min_df.copy()
    plant_energy = total_df.filter(like='_energy_wh')
    plant_power = total_df.filter(like='_power_w')
    total_df['energy_wh'] = plant_energy.sum(axis=1, min_count=len(plant_energy.columns))
    total_df['energy_kwh'] = total_df['energy_wh'] / 1000
    total_df['power_w'] = plant_power.sum(axis=1, min_count=len(plant_power.columns))
    total_df['power_kw'] = total_df['power_w'] / 1000
    return add_solar_quality_columns(total_df.sort_index())


def _save_total_5min_energy(total_5min_df: pd.DataFrame, output_folder: str) -> None:
    """Write the 5-minute total energy output."""
    output_5min_path = output_folder + f'/{total_solar_wide_filename("5min")}'
    output_df = total_5min_df.reset_index()
    output_df = add_silver_time_columns(output_df, source_col=TIME_LOCAL_COLUMN)
    output_df.to_csv(output_5min_path, index=False)
    logger.debug(f'Saved combined 5-minute total energy data to: {display_log_path(output_5min_path)}')


def _save_aggregated_total(total_5min_df: pd.DataFrame, rule: str, label: str, output_folder: str) -> pd.DataFrame:
    """Aggregate and write one total-energy resolution."""
    aggregated_df = _aggregate_total_5min_energy(total_5min_df, rule)
    aggregated_df = add_silver_time_columns(aggregated_df, source_col=TIME_LOCAL_COLUMN)
    output_path = output_folder + f'/{total_solar_wide_filename(label)}'
    aggregated_df.to_csv(output_path, index=False)
    logger.debug(f'Saved total {label} energy data to: {display_log_path(output_path)}')
    return aggregated_df


def build_total_wide_outputs(plant_paths: list[Optional[str]], output_folder: str) -> dict[str, pd.DataFrame]:
    """Combine plant files; None retains a skipped plant. At least one input must have rows."""
    logger.debug('Combining plant-level 5-minute solar files into total outputs')
    logger.debug('Using %s configured plant positions', len(plant_paths))

    os.makedirs(output_folder, exist_ok=True)

    plant_energy_df = _combine_plant_energy_frames(plant_paths)
    total_5min_df = _add_total_energy_columns(plant_energy_df)
    _save_total_5min_energy(total_5min_df, output_folder)

    results = {'5min': total_5min_df}

    for resolution in ENERGY_RESOLUTIONS:
        results[resolution.label] = _save_aggregated_total(
            total_5min_df,
            resolution.rule,
            resolution.label,
            output_folder,
        )

    logger.debug('Finished building total solar outputs for all configured resolutions.')
    return results
