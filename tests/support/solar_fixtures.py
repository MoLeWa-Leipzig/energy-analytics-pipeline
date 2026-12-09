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

"""Invented plant settings and exports in the vendor CSV format."""

import csv
import io
import os
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Optional
from unittest.mock import patch

import pandas as pd

from src.silver_transformations.solar_plants import plant_config

SOLAR_ENV = {
    'SOLAR_PLANT_IDS': 'pv1,pv2',
    'SOLAR_PLANT_PV1_FOLDER_NAME': 'plant_a',
    'SOLAR_PLANT_PV1_SOURCE_NAME': 'Source A',
    'SOLAR_PLANT_PV1_DISPLAY_LABEL': 'Plant Ä',
    'SOLAR_PLANT_PV2_FOLDER_NAME': 'plant_b',
    'SOLAR_PLANT_PV2_SOURCE_NAME': 'Source B',
    'SOLAR_PLANT_PV2_DISPLAY_LABEL': 'Plant B',
}


@contextmanager
def solar_configuration(root: Path, values: Optional[dict[str, str]] = None) -> Iterator[None]:
    """Exclude inherited/private plant config and provide only synthetic settings."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith('SOLAR_PLANT_')}
    environment.update(SOLAR_ENV if values is None else values)
    with (
        patch.dict(os.environ, environment, clear=True),
        patch.object(plant_config, 'PLANT_CONFIG_ENV_PATH', root / 'absent-private-config.env'),
    ):
        yield


def raw_export_text(rows: Sequence[tuple[str, str, object]]) -> str:
    """Match the observed metadata line and vendor headers using invented rows."""
    stream = io.StringIO(newline='')
    stream.write('Synthetic solar export v1\n')
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow(['Time', 'Plant name', 'Real-time power(kW)'])
    writer.writerows(rows)
    return stream.getvalue()


def write_raw_export(path: Path, rows: Sequence[tuple[str, str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw_export_text(rows), encoding='utf-8')


def solar_frame(timestamps: object, powers_kw: object, time_column: str = 'timestamp') -> pd.DataFrame:
    """Construct measurements with explicit kW × 5/60 h fixture arithmetic."""
    power = pd.Series(powers_kw, dtype='float64')
    return pd.DataFrame(
        {
            time_column: pd.to_datetime(timestamps),
            'power_w': power.to_numpy() * 1000,
            'power_kw': power.to_numpy(),
            'energy_wh': power.to_numpy() * (1000 / 12),
            'energy_kwh': power.to_numpy() / 12,
        }
    )


def write_smoke_exports(root: Path) -> list[Path]:
    """Two plants × twelve slots: 1.2 / 2.4 kW, one hour ending at midnight."""
    times = pd.date_range('2025-01-06 23:00', periods=12, freq='5min')
    paths = []
    for filename, label, power in [('nested/a.csv', 'Source A', 1.2), ('b.csv', 'Source B', 2.4)]:
        path = root / filename
        write_raw_export(path, [(str(stamp), label, power) for stamp in reversed(times)])
        paths.append(path)
    return paths
