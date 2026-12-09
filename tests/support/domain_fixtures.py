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

"""Invented site, device and solar readings for Gold domain tests."""

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src.gold_transformations.domain_tables.peak_analytics import main as peak_main
from support import labels as display
from support.gold_fixtures import DEVICE_SPECS, gold_frame, gold_test_paths, write_main

LABELS = (display.EV_CHARGER, display.HEAT_PUMP, display.COMPRESSOR)


@contextmanager
def domain_test_paths(root: Path):
    """Redirect filesystem boundaries including the peak module's imported path alias."""
    with gold_test_paths(root), patch.object(peak_main, 'CONS_ORIGIN_DIR', root / 'silver/main_consumption/datasets'):
        yield


def write_domain_smoke(root: Path) -> None:
    """One half-hour: EV .6, HP 1.2, compressor 1.8, site 9 and PV .6 kWh."""
    five_times = pd.date_range('2025-02-03 12:05', periods=6, freq='5min')
    quarter_times = pd.date_range('2025-02-03 12:15', periods=2, freq='15min')
    for folder, label, watts in DEVICE_SPECS:
        watts *= 10
        for resolution, times, wh in [('5min', five_times, watts / 12), ('15min', quarter_times, watts / 4)]:
            path = root / 'silver/single_consumers' / folder / 'datasets' / f'{folder}_consumption_{resolution}.csv'
            path.parent.mkdir(parents=True, exist_ok=True)
            gold_frame(times, device=label, power=watts, energy=wh, resolution=resolution).to_csv(path, index=False)
    path = write_main(
        root, five_times, power=[12] * 3 + [24] * 3, energy=[1] * 3 + [2] * 3, interpolation=[True] + [False] * 5
    )
    main = pd.read_csv(path)
    main['imported_power_kw'] = [6] * 3 + [3] * 3
    main.to_csv(path, index=False)
    pv_path = root / 'silver/solar/total_solar_5min.csv'
    pv_path.parent.mkdir(parents=True, exist_ok=True)
    gold_frame(five_times, device=display.SOLAR_PV, power=1200, energy=100).to_csv(pv_path, index=False)


def rolling_rows(dates: object, device: str, values: object, season: object = display.WINTER) -> pd.DataFrame:
    """Supply observed daily records; fixtures never manufacture missing-date rows."""
    return pd.DataFrame({'date': pd.to_datetime(dates), 'device': device, 'daily_kwh': values, 'season': season})
