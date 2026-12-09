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

"""Expected display labels for the language selected when the tests start."""

import os

LANGUAGE = os.environ.get('PIPELINE_OUTPUT_LANGUAGE', 'german').strip().lower()


def _label(german: str, english: str) -> str:
    return english if LANGUAGE == 'english' else german


EV_CHARGER = _label('Ladesteckdose', 'EV charger')
HEAT_PUMP = _label('Wärmepumpe', 'Heat pump')
COMPRESSOR = _label('Kompressor', 'Compressor')
SITE_TOTAL = _label('Gesamt', 'Site total')
SOLAR_PV = _label('Solaranlage', 'Solar PV')
ALL_RESIDUE = _label('Gesamt minus alle drei Geräte', 'Site minus all three devices')
COMPRESSOR_RESIDUE = _label('Gesamt minus Kompressor', 'Site minus compressor')
EV_RESIDUE = _label('Gesamt minus Ladesteckdose', 'Site minus EV charger')
HEAT_PUMP_RESIDUE = _label('Gesamt minus Wärmepumpe', 'Site minus heat pump')

WORKDAY = _label('Werktag', 'Workday')
WEEKEND = _label('Wochenende/Feiertag', 'Weekend/holiday')
EARLY_SHIFT = _label('Frühschicht', 'Early shift')
LATE_SHIFT = _label('Spätschicht', 'Late shift')
NIGHT_SHIFT = _label('Nachtschicht', 'Night shift')
WINTER = 'Winter'
SPRING = _label('Frühling', 'Spring')
SUMMER = _label('Sommer', 'Summer')
AUTUMN = _label('Herbst', 'Autumn')
WEEKDAYS = _label('Mo Di Mi Do Fr Sa So', 'Mon Tue Wed Thu Fri Sat Sun').split()
MONTHS = _label(
    'Jan Feb Mär Apr Mai Jun Jul Aug Sep Okt Nov Dez', 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'
).split()

PEAK_UNKNOWN = _label('unbekannt', 'Unknown')
PEAK_VERY_HIGH = _label('sehr hoch', 'Very high')
PEAK_HIGH = _label('hoch', 'High')
PEAK_ELEVATED = _label('erhöht', 'Elevated')
PEAK_NORMAL = _label('normal', 'Normal')

SOLAR_PROFILE_REPORT_TITLE = _label(
    'Diagnose des Verbrauchsprofils mit PV-Daten', 'Solar enrichment profile diagnostics'
)
