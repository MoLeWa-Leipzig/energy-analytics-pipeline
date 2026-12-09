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

"""Invented workbook inputs and matching solar and grid-import readings."""

from pathlib import Path

import pandas as pd
from openpyxl import Workbook


def write_main_workbook(
    path: Path, rows: list[tuple], headers: tuple = (' Datum und Zeit ', ' LEISTUNG [kW] ')
) -> None:
    """Write eight preamble rows followed by observed-style German headers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    sheet = workbook.active
    for index in range(8):
        sheet.append([f'Synthetic metadata {index + 1}'])
    sheet.append(headers)
    for stamp, power in rows:
        label = stamp.strftime('%d.%m.%Y, %H:%M') if isinstance(stamp, pd.Timestamp) else stamp
        sheet.append([label, power])
    workbook.save(path)
    workbook.close()


def write_solar_reference(path: Path, timestamps: object, energy_kwh: object, time_column: str = 'time_local') -> Path:
    """Write small supplied PV energies with independently defined five-minute power."""
    path.parent.mkdir(parents=True, exist_ok=True)
    energy = pd.Series(energy_kwh, dtype='float64')
    pd.DataFrame(
        {time_column: pd.to_datetime(timestamps), 'energy_kwh': energy.to_numpy(), 'power_kw': energy.to_numpy() * 12}
    ).to_csv(path, index=False)
    return path


def imported_frame(timestamps: object, energy_kwh: object) -> pd.DataFrame:
    """Make supplied import measurements; expected balances are separate literals."""
    energy = pd.Series(energy_kwh, dtype='float64')
    return pd.DataFrame(
        {
            'timestamp': pd.to_datetime(timestamps),
            'imported_energy_kwh': energy.to_numpy(),
            'imported_power_kw': energy.to_numpy() * 12,
            'imported_energy_wh': energy.to_numpy() * 1000,
            'has_interpolated_input': False,
            'is_low_coverage_day': False,
        }
    )
