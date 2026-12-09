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

"""Invented Silver inputs and temporary output and lookup paths for Gold tests."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src.gold_transformations import io as gold_io
from src.gold_transformations.base_tables import plain_consumption
from support import labels as display
from support.isolation import write_holiday_lookup

DEVICE_SPECS = (
    ('ev_charger', display.EV_CHARGER, 120),
    ('heatpump_compressor', display.HEAT_PUMP, 240),
    ('main_compressor', display.COMPRESSOR, 360),
)
SMOKE_DATES = ('2025-01-06', '2025-01-08', '2025-01-11')


@contextmanager
def gold_test_paths(root: Path):
    """Patch only external paths, keeping actual readers, transformations and writers."""
    lookup = root / 'lookup'
    write_holiday_lookup(lookup)
    with ExitStack() as stack:
        for name, value in {
            'LOOKUP_ROOT': lookup,
            'GOLD_ROOT': root / 'gold',
            'SINGLE_CONSUMERS_SILVER_DIR': root / 'silver' / 'single_consumers',
            'MAIN_CONSUMPTION_SILVER_DATASETS_DIR': root / 'silver' / 'main_consumption' / 'datasets',
            'SOLAR_TOTAL_5MIN_PATH': root / 'silver' / 'solar' / 'total_solar_5min.csv',
        }.items():
            stack.enter_context(patch.object(gold_io, name, value))
        stack.enter_context(patch.object(plain_consumption, 'GOLD_DIR', root / 'gold'))
        yield


def gold_frame(
    times: object,
    *,
    device: str = display.EV_CHARGER,
    power: object = 120,
    energy: object = 10,
    resolution: str = '5min',
    flags: object = False,
) -> pd.DataFrame:
    """Supply explicitly chosen measurements and equivalent unit columns."""
    frame = pd.DataFrame(
        {
            'time_local': pd.to_datetime(times, format='mixed'),
            'device': device,
            'power_w': power,
            'energy_wh': energy,
            'has_incomplete_input': flags,
            'is_low_coverage_day': False,
            'resolution': resolution,
        }
    )
    frame['power_kw'] = frame['power_w'] / 1000
    frame['energy_kwh'] = frame['energy_wh'] / 1000
    return frame


def write_silver_devices(root: Path, frames: dict[str, pd.DataFrame], *, legacy: bool = False) -> None:
    """Persist the same supported schema for all three device folders."""
    for folder, _, _ in DEVICE_SPECS:
        for resolution, frame in frames.items():
            path = root / 'silver' / 'single_consumers' / folder / 'datasets' / f'{folder}_consumption_{resolution}.csv'
            path.parent.mkdir(parents=True, exist_ok=True)
            out = frame.copy()
            if legacy:
                out = out.rename(columns={'energy_wh': 'energy_Wh'})
            out.to_csv(path, index=False)


def write_main(
    root: Path, times: object, *, power: object = 1.2, energy: object = 0.1, interpolation: object = False
) -> Path:
    """Supply literal canonical total demand in kW/kWh, with separate provenance flags."""
    path = root / 'silver' / 'main_consumption' / 'datasets' / 'main_consumption_5min.csv'
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            'time_local': times,
            'power_kw': power,
            'energy_kwh': energy,
            'has_interpolated_input': interpolation,
            'is_low_coverage_day': False,
        }
    ).to_csv(path, index=False)
    return path


def write_gold_smoke(root: Path, dates: tuple[str, ...] = SMOKE_DATES) -> None:
    """Six five-minute/two quarter-hour readings per device/date, normally on three dates."""
    all_five = []
    for folder, label, watts in DEVICE_SPECS:
        for resolution, count, step, wh in [('5min', 6, '5min', watts / 12), ('15min', 2, '15min', watts / 4)]:
            frames = []
            for date in dates:
                times = pd.date_range(date + (' 06:05' if resolution == '5min' else ' 06:15'), periods=count, freq=step)
                frames.append(gold_frame(times, device=label, power=watts, energy=wh, resolution=resolution))
                if folder == 'ev_charger' and resolution == '5min':
                    all_five.extend(times)
            path = root / 'silver' / 'single_consumers' / folder / 'datasets' / f'{folder}_consumption_{resolution}.csv'
            path.parent.mkdir(parents=True, exist_ok=True)
            pd.concat(frames, ignore_index=True).to_csv(path, index=False)
    write_main(root, pd.DatetimeIndex(all_five))
