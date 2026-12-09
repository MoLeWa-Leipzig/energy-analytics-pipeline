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

"""Invented device readings and writers for platform and logger formats."""

from pathlib import Path

import pandas as pd

DEVICES = ('ev_charger', 'heatpump_compressor', 'main_compressor')
FINAL_COLUMNS = ['time_local', 'time_utc', 'power_w', 'energy_wh', 'has_incomplete_input', 'is_low_coverage_day']


def write_ds(path: Path, times: object, **columns: object) -> Path:
    """Write real CSV or CSV.GZ bytes, including deliberately incomplete schemas."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({'time': times, **columns}).to_csv(path, index=False)
    return path


def write_emonio(path: Path, times: object, phases: object = None) -> Path:
    """Write semicolon/decimal-comma exports with nullable epoch-second timestamps."""
    timestamps = [None if pd.isna(t) else int(pd.Timestamp(t).timestamp()) for t in times]
    rows = phases if phases is not None else [(-20.5, 40, 100)] * len(timestamps)
    frame = pd.DataFrame(rows, columns=['watt_a', 'watt_b', 'watt_c'])
    frame.insert(0, 'timestamp', pd.array(timestamps, dtype='Int64'))
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, sep=';', decimal=',')
    return path


def utc_frame(times: object, powers: object, *, energy: object = None, flags: object = False) -> pd.DataFrame:
    """Supply explicit interval values; callers provide independent expected results."""
    utc = pd.to_datetime(times, utc=True)
    frame = pd.DataFrame({'time_utc': utc, 'time_local': utc.tz_convert('Europe/Berlin'), 'power_w': powers})
    if energy is not None:
        frame['energy_wh'] = energy
    frame['has_incomplete_input'] = flags
    frame['is_low_coverage_day'] = False
    return frame


def write_device_smoke(bronze: Path, device: str) -> Path:
    """Sixty measured half-minutes: -100 + 200 + 300 W => 600 absolute watts."""
    times = pd.date_range('2025-02-03 00:00:30Z', periods=60, freq='30s')
    return write_ds(
        bronze / device / 'platform_data' / 'synthetic.csv',
        times,
        **{'root.egy_watt': 400, 'root.egy_watt_a': -100, 'root.egy_watt_b': 200},
    )
