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

"""Invented raw exports and pipeline commands for temporary source copies."""

import subprocess
import sys
from pathlib import Path
from typing import Optional

import pandas as pd

from support import labels
from support.consumer_fixtures import DEVICES, write_ds
from support.isolation import isolated_environment, write_holiday_lookup
from support.main_fixtures import write_main_workbook
from support.solar_fixtures import SOLAR_ENV, write_raw_export


def write_bronze_smoke(checkout: Path) -> None:
    """Feb 3: import9 + PV1.8 = site10.8; devices .6/1.2/1.8 kWh in half an hour."""
    bronze = checkout / 'data/bronze'
    times = pd.date_range('2025-02-03 23:05', periods=11, freq='5min')
    for filename, name, power in [('a.csv', 'Source A', 1.2), ('nested/b.csv', 'Source B', 2.4)]:
        write_raw_export(bronze / 'solar_plants' / filename, [(str(t), name, power) for t in reversed(times)])
    write_main_workbook(
        bronze / 'main_consumption/raw/invented.xlsx',
        [('03.02.2025, 23:15', 12), ('03.02.2025, 23:30', 24)],
    )
    times = pd.date_range('2025-02-03 22:00:30Z', periods=60, freq='30s')
    for device, scale in zip(DEVICES, [2, 4, 6]):
        write_ds(
            bronze / 'single_consumers' / device / 'platform_data/invented.csv.gz',
            times,
            **{'root.egy_watt': 400 * scale, 'root.egy_watt_a': -100 * scale, 'root.egy_watt_b': 200 * scale},
        )
    write_holiday_lookup(checkout / 'data/lookup')


def launch_module(
    checkout: Path,
    module: str,
    cwd: Path,
    *module_args: str,
    plant_settings: Optional[dict[str, str]] = None,
    output_language: str = labels.LANGUAGE,
) -> subprocess.CompletedProcess:
    """Launch a pipeline in a temporary source copy using invented plant settings."""
    environment = isolated_environment(checkout)
    environment.update(SOLAR_ENV if plant_settings is None else plant_settings)
    environment['PIPELINE_OUTPUT_LANGUAGE'] = output_language
    return subprocess.run(
        [sys.executable, '-B', '-m', module, *module_args],
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
