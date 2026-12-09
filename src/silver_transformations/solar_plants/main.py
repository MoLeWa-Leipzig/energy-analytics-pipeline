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

"""Main orchestration entry point for the solar processing pipeline.

This module wires together the solar loader, transform, wide-format total-building, and
long-format conversion steps into one linear pipeline. The helper functions represent pipeline
stages and keep `run_solar_pipeline` short and readable.
"""

import logging
import os

from src.data_contracts.silver.common import SILVER_ALL_RESOLUTIONS_LABEL
from src.pipeline_logging import configure_console_logging, display_log_path
from src.project_paths import SOLAR_PLANTS_BRONZE_RAW_DIR, SOLAR_PLANTS_SILVER_DIR
from src.silver_transformations.solar_plants.config import (
    DATASETS_DIR_NAME,
    LONG_FORMAT_DIR_NAME,
    RAW_INVENTORY_DIR_NAME,
    TOTAL_SOLAR_RESOLUTION_LABELS,
    WIDE_FORMAT_DIR_NAME,
    plant_solar_filename,
    total_solar_long_filename,
    total_solar_wide_filename,
)
from src.silver_transformations.solar_plants.io import load_plant_power_data_from_folder
from src.silver_transformations.solar_plants.per_plant_datasets import (
    build_5min_solar_series,
    build_per_plant_resolution_outputs,
)
from src.silver_transformations.solar_plants.plant_config import PlantConfig, get_plant_configs
from src.silver_transformations.solar_plants.total_long_datasets import (
    build_all_total_long_resolutions,
    build_total_long_csv,
)
from src.silver_transformations.solar_plants.total_wide_datasets import build_total_wide_outputs

logger = logging.getLogger('energy_pipeline.solar')


def _build_per_plant_5min_solar(
    plant_output_dirs: list[tuple[PlantConfig, str]],
    raw_input_dir: str,
) -> list[tuple[PlantConfig, str]]:
    """Build usable plants' 5-minute files and return only the plants written this run."""
    logger.info('Loading raw plant exports and building per-plant 5-minute energy files')
    plant_dataframes = load_plant_power_data_from_folder(
        folder_path=raw_input_dir,
    )

    written_plants = []
    for (plant_config, plant_output_dir), plant_df in zip(plant_output_dirs, plant_dataframes):
        if plant_df.empty:
            logger.warning(
                'Skipped %s: no usable rows after cleaning. Inspect source exports; existing plant files are unchanged.',
                plant_config.plant_id,
            )
            continue
        output_file = f'{plant_output_dir}/{DATASETS_DIR_NAME}/{plant_solar_filename(plant_config.plant_id, "5min")}'
        count_file = f'{plant_output_dir}/{RAW_INVENTORY_DIR_NAME}/{plant_config.plant_id}_day_count.csv'
        logger.debug(f'Building 5-minute energy output for {plant_config.plant_id}: {display_log_path(output_file)}')
        build_5min_solar_series(
            output_file=output_file,
            singles_df=plant_df,
            day_count_file=count_file,
        )
        written_plants.append((plant_config, plant_output_dir))
    return written_plants


def _build_per_plant_solar_resolution_outputs(plant_output_dirs: list[tuple[PlantConfig, str]]) -> None:
    """Create per-plant aggregated energy outputs for all supported resolutions."""
    logger.info('Building per-plant aggregated energy outputs for all supported resolutions')
    for plant_config, plant_output_dir in plant_output_dirs:
        logger.debug(
            f'Building aggregated energy resolutions for {plant_config.plant_id} in: {display_log_path(plant_output_dir)}'
        )
        build_per_plant_resolution_outputs(
            input_csv_path=(
                f'{plant_output_dir}/{DATASETS_DIR_NAME}/{plant_solar_filename(plant_config.plant_id, "5min")}'
            ),
            output_dir=f'{plant_output_dir}/{DATASETS_DIR_NAME}',
            plant_id=plant_config.plant_id,
        )


def _build_total_wide_files(
    silver_output_dir: str,
    plant_configs: tuple[PlantConfig, ...],
    written_plants: list[tuple[PlantConfig, str]],
) -> None:
    """Combine this run's plant files, keeping skipped plants unknown in their configured positions."""
    logger.info('Combining plant-level 5-minute files into total energy outputs')
    written_ids = {plant.plant_id for plant, _ in written_plants}
    plant_paths = [
        f'{silver_output_dir}/{plant.plant_id}/{DATASETS_DIR_NAME}/{plant_solar_filename(plant.plant_id, "5min")}'
        if plant.plant_id in written_ids
        else None
        for plant in plant_configs
    ]
    logger.debug('Using %s of %s configured plant inputs', len(written_plants), len(plant_configs))
    build_total_wide_outputs(
        plant_paths=plant_paths,
        output_folder=f'{silver_output_dir}/total/{DATASETS_DIR_NAME}/{WIDE_FORMAT_DIR_NAME}',
    )


def _build_total_long_files(silver_output_dir: str, plant_configs: tuple[PlantConfig, ...]) -> None:
    """Create long-format files for total outputs across all resolutions."""
    logger.info('Building long-format total output files')
    total_long_dir = f'{silver_output_dir}/total/{DATASETS_DIR_NAME}/{LONG_FORMAT_DIR_NAME}'
    os.makedirs(total_long_dir, exist_ok=True)

    input_folder = f'{silver_output_dir}/total/{DATASETS_DIR_NAME}/{WIDE_FORMAT_DIR_NAME}'
    output_csv_path = f'{total_long_dir}/{total_solar_long_filename(SILVER_ALL_RESOLUTIONS_LABEL)}'
    logger.debug(f'Creating combined long-format file from: {display_log_path(input_folder)}')
    build_all_total_long_resolutions(input_folder, output_csv_path, plant_configs=plant_configs)

    for resolution in TOTAL_SOLAR_RESOLUTION_LABELS:
        file_path = os.path.join(input_folder, total_solar_wide_filename(resolution))
        save_path = os.path.join(total_long_dir, total_solar_long_filename(resolution))
        logger.debug(f'Creating {resolution} long-format file: {display_log_path(save_path)}')
        build_total_long_csv(file_path, save_path, plant_configs=plant_configs)


def _log_solar_outcome(configured_count: int, written_count: int, silver_output_dir: str) -> None:
    """Distinguish a complete refresh, a partial refresh and a run that wrote nothing."""
    output_path = display_log_path(silver_output_dir)
    if written_count == 0:
        logger.warning(
            'No Solar tables produced: no configured plant has usable rows. Inspect source exports; '
            'existing outputs are unchanged: %s',
            output_path,
        )
    elif written_count < configured_count:
        logger.warning(
            'Incomplete Solar refresh: wrote %s of %s plants. Combined generation is unknown; inspect outputs: %s',
            written_count,
            configured_count,
            output_path,
        )
    else:
        logger.info('Finished: %s plants; outputs: %s', written_count, output_path)


def run_solar_pipeline(raw_input_dir: str, silver_output_dir: str) -> None:
    """Run the full solar pipeline from raw plant inputs to wide and long total outputs."""
    logger.info('Starting solar preprocessing pipeline')
    logger.debug(f'Raw input directory: {display_log_path(raw_input_dir)}')
    logger.debug(f'Silver output directory: {display_log_path(silver_output_dir)}')

    plant_configs = get_plant_configs()
    plant_output_dirs = [(plant, f'{silver_output_dir}/{plant.plant_id}') for plant in plant_configs]
    logger.debug('Configured plants: %s', ', '.join(plant.plant_id for plant in plant_configs))

    written_plants = _build_per_plant_5min_solar(
        plant_output_dirs=plant_output_dirs,
        raw_input_dir=raw_input_dir,
    )
    if written_plants:
        _build_per_plant_solar_resolution_outputs(written_plants)
        _build_total_wide_files(silver_output_dir, plant_configs, written_plants)
        _build_total_long_files(silver_output_dir, plant_configs)
    _log_solar_outcome(len(plant_configs), len(written_plants), silver_output_dir)


if __name__ == '__main__':
    configure_console_logging()
    run_solar_pipeline(
        raw_input_dir=str(SOLAR_PLANTS_BRONZE_RAW_DIR),
        silver_output_dir=str(SOLAR_PLANTS_SILVER_DIR),
    )
