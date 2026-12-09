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

"""Plant-specific labels and folder mappings loaded from env configuration."""

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import dotenv_values
except ImportError:
    dotenv_values = None


@dataclass(frozen=True)
class PlantConfig:
    """Plant identifiers and source-system labels used by the pipeline."""

    plant_id: str
    folder_name: str
    source_name: str
    display_label: str


PLANT_CONFIG_ENV_PATH = Path(__file__).with_name('plant_config.env')


def _load_config_env(file_path: Path) -> dict[str, str]:
    """Load key-value pairs from a dotenv-style file."""
    if not file_path.exists():
        return {}

    if dotenv_values is not None:
        return {key: value for key, value in dotenv_values(file_path).items() if value is not None}

    return dict(
        line.split('=', 1)
        for line in (raw_line.strip() for raw_line in file_path.read_text(encoding='utf-8').splitlines())
        if line and not line.startswith('#') and '=' in line
    )


def _get_config_value(config_values: dict[str, str], key: str) -> str:
    """Read one required value from the environment or local config file."""
    value = os.environ.get(key, config_values.get(key))
    if value is None or not value.strip():
        raise ValueError(f'Missing required solar plant config value: {key}')
    return value


def _normalise_env_key(value: str) -> str:
    """Convert a plant id into an env-safe key fragment."""
    return ''.join(char if char.isalnum() else '_' for char in value).upper()


def get_plant_configs() -> tuple[PlantConfig, ...]:
    """Return configured solar plants from environment variables or plant_config.env."""
    config_values = _load_config_env(PLANT_CONFIG_ENV_PATH)
    plant_ids = [
        plant_id.strip()
        for plant_id in _get_config_value(config_values, 'SOLAR_PLANT_IDS').split(',')
        if plant_id.strip()
    ]
    if not plant_ids:
        raise ValueError('SOLAR_PLANT_IDS must list at least one plant.')

    return tuple(
        PlantConfig(
            plant_id=plant_id,
            folder_name=_get_config_value(
                config_values,
                f'SOLAR_PLANT_{_normalise_env_key(plant_id)}_FOLDER_NAME',
            ),
            source_name=_get_config_value(
                config_values,
                f'SOLAR_PLANT_{_normalise_env_key(plant_id)}_SOURCE_NAME',
            ),
            display_label=_get_config_value(
                config_values,
                f'SOLAR_PLANT_{_normalise_env_key(plant_id)}_DISPLAY_LABEL',
            ),
        )
        for plant_id in plant_ids
    )


def get_raw_plant_label_map() -> dict[str, str]:
    """Return the mapping from raw report plant names to display labels."""
    return {plant.source_name: plant.display_label for plant in get_plant_configs()}
