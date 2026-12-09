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

"""Invented partial and complete days for the public pipeline example."""

from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pandas as pd
from openpyxl import Workbook

from support.isolation import write_holiday_lookup
from support.solar_fixtures import write_raw_export

EXAMPLE_SOLAR_ENV = {
    'SOLAR_PLANT_IDS': 'pv1,pv2',
    'SOLAR_PLANT_PV1_FOLDER_NAME': 'plant_a',
    'SOLAR_PLANT_PV1_SOURCE_NAME': 'Source A',
    'SOLAR_PLANT_PV1_DISPLAY_LABEL': 'Plant A',
    'SOLAR_PLANT_PV2_FOLDER_NAME': 'plant_b',
    'SOLAR_PLANT_PV2_SOURCE_NAME': 'Source B',
    'SOLAR_PLANT_PV2_DISPLAY_LABEL': 'Plant B',
}


def write_bronze_example(checkout: Path) -> None:
    """Write the original half-hour case and a complete following day."""
    bronze = checkout / 'data/bronze'
    _write_solar_example(bronze / 'solar_plants')
    _write_site_example(bronze / 'main_consumption/raw/invented.xlsx')
    _write_device_examples(bronze / 'single_consumers')
    write_holiday_lookup(checkout / 'data/lookup')


def _write_solar_example(folder: Path) -> None:
    """Keep the partial-day readings; use one hour of generation on the full day."""
    partial = pd.date_range('2025-02-03 23:05', periods=11, freq='5min')
    complete = pd.date_range('2025-02-04 00:00', periods=288, freq='5min')
    for filename, name, power in [('a.csv', 'Source A', 1.2), ('nested/b.csv', 'Source B', 2.4)]:
        rows = [(str(stamp), name, power) for stamp in partial]
        rows.extend((str(stamp), name, power if stamp.hour == 12 else 0.0) for stamp in complete)
        write_raw_export(folder / filename, list(reversed(rows)))


def _write_site_example(path: Path) -> None:
    """Write 9 kWh for the partial day and 288 kWh for the full day."""
    rows = [('03.02.2025, 23:15', 12), ('03.02.2025, 23:30', 24)]
    # Existing expansion labels each quarter at T-10, T-5 and T. These raw
    # labels therefore cover every five-minute label from 00:00 to 23:55.
    quarters = pd.date_range('2025-02-04 00:10', periods=96, freq='15min')
    rows.extend((stamp.strftime('%d.%m.%Y, %H:%M'), 12) for stamp in quarters)
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_site_workbook(path, rows)


def _write_site_workbook(path: Path, rows: list[tuple[str, int]]) -> None:
    """Keep the site export header on row 9, below an example title."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Site grid import'
    sheet['A1'] = 'Invented site grid import'
    sheet['A9'], sheet['B9'] = 'Datum und Zeit', 'Leistung [kW]'
    sheet.column_dimensions['A'].width = 28
    sheet.column_dimensions['B'].width = 16
    for stamp, power in rows:
        sheet.append((stamp, power))
    workbook.save(path)
    workbook.close()
    _normalise_workbook_metadata(path)


def _write_device_examples(folder: Path) -> None:
    """Give each device a different daily load and one diagnostic example."""
    partial = pd.date_range('2025-02-03 22:00:30Z', periods=60, freq='30s')
    # The first ten samples belong to the bin ending at 2025-02-04 00:00 in Berlin.
    complete = pd.date_range('2025-02-03 22:55:30Z', periods=2880, freq='30s')
    times = partial.append(complete)
    full_day_readings = {
        'ev_charger': [4800] * 720 + [0] * 2160,
        'heatpump_compressor': ([1200] * 60 + [3600] * 60) * 24,
        'main_compressor': [2400] * 1440 + [4800] * 1440,
    }
    partial_day_watts = {'ev_charger': 1200, 'heatpump_compressor': 2400, 'main_compressor': 3600}
    for device, full_day in full_day_readings.items():
        path = folder / device / 'platform_data/invented.csv'
        path.parent.mkdir(parents=True, exist_ok=True)
        watts = pd.array([partial_day_watts[device]] * len(partial) + full_day, dtype='Int64')
        readings = pd.DataFrame(
            {'time': times, 'root.egy_watt': watts, 'root.egy_watt_a': watts // 3, 'root.egy_watt_b': watts // 3}
        )
        _add_device_diagnostic_example(device, readings)
        readings.to_csv(path, index=False)


def _add_device_diagnostic_example(device: str, readings: pd.DataFrame) -> None:
    """Put each diagnostic on an interior reading of the half-hour example."""
    if device == 'ev_charger':
        readings.loc[12, 'root.egy_watt_a'] = pd.NA
    elif device == 'heatpump_compressor':
        readings.loc[24, 'root.egy_watt'] = pd.NA
    elif device == 'main_compressor':
        # Inferred phase C is 2100 W, giving 3600 W in absolute power.
        readings.loc[36, ['root.egy_watt', 'root.egy_watt_a']] = [3000, -300]


def _normalise_workbook_metadata(path: Path) -> None:
    """Use fixed example dates in workbook properties and ZIP member metadata."""
    namespaces = {
        'cp': 'http://schemas.openxmlformats.org/package/2006/metadata/core-properties',
        'dc': 'http://purl.org/dc/elements/1.1/',
        'dcterms': 'http://purl.org/dc/terms/',
        'xsi': 'http://www.w3.org/2001/XMLSchema-instance',
    }
    for prefix, uri in namespaces.items():
        ElementTree.register_namespace(prefix, uri)
    with ZipFile(path) as workbook:
        members = {member.filename: workbook.read(member) for member in workbook.infolist()}
    properties = ElementTree.fromstring(members['docProps/core.xml'])
    date_tags = {f'{{{namespaces["dcterms"]}}}{name}' for name in ('created', 'modified')}
    for property_element in properties:
        if property_element.tag in date_tags:
            property_element.text = '2025-02-04T00:00:00Z'
        elif property_element.tag == f'{{{namespaces["dc"]}}}creator':
            property_element.text = 'Synthetic energy example'
    members['docProps/core.xml'] = ElementTree.tostring(properties, encoding='utf-8')
    with ZipFile(path, 'w', compression=ZIP_DEFLATED) as workbook:
        for name, content in members.items():
            member = ZipInfo(name, date_time=(2025, 2, 4, 0, 0, 0))
            member.compress_type = ZIP_DEFLATED
            workbook.writestr(member, content)
