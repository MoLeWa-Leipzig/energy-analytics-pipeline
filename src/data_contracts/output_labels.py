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

"""Display labels for the German and English pipeline output contracts."""

import os

GERMAN_LABELS = {
    'devices': {
        'site_total': 'Gesamt',
        'main_compressor': 'Kompressor',
        'second_compressor': 'Kompressor 2',
        'ev_charger': 'Ladesteckdose',
        'heatpump_compressor': 'Wärmepumpe',
        'solar_pv': 'Solaranlage',
        'all_residue': 'Gesamt minus alle drei Geräte',
        'compressor_residue': 'Gesamt minus Kompressor',
        'ev_residue': 'Gesamt minus Ladesteckdose',
        'heatpump_residue': 'Gesamt minus Wärmepumpe',
    },
    'day_types': {'workday': 'Werktag', 'weekend_or_holiday': 'Wochenende/Feiertag'},
    'shifts': {'early': 'Frühschicht', 'late': 'Spätschicht', 'night': 'Nachtschicht'},
    'seasons': {
        'winter': 'Winter',
        'spring': 'Frühling',
        'summer': 'Sommer',
        'autumn': 'Herbst',
        'unknown': 'Unbekannt',
    },
    'weekdays': dict(enumerate(('Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'))),
    'months': dict(enumerate(('Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez'), 1)),
    'peak_levels': {
        'unknown': 'unbekannt',
        'very_high': 'sehr hoch',
        'high': 'hoch',
        'elevated': 'erhöht',
        'normal': 'normal',
    },
    'profile_columns': {
        'weekday': 'Tag der Woche',
        'hour': 'Stunde',
        'minute': 'Minute',
        'holiday': 'Feiertag',
        'day_type': 'Tagestyp',
    },
    'profile_report': {
        'title': 'Diagnose des Verbrauchsprofils mit PV-Daten',
        'reference_rows': 'Referenzzeilen',
        'weekday_groups': 'Gruppen nach Wochentag',
        'day_type_groups': 'Gruppen nach Tagestyp',
        'overall_median': 'Gesamtmedian (kWh)',
        'minimum_samples': 'Mindestanzahl an Werten pro Gruppe',
        'weekday_table': 'Gruppen nach Wochentag, Stunde und Minute',
        'day_type_table': 'Gruppen nach Tagestyp, Stunde und Minute',
    },
}

ENGLISH_LABELS = {
    'devices': {
        'site_total': 'Site total',
        'main_compressor': 'Compressor',
        'second_compressor': 'Compressor 2',
        'ev_charger': 'EV charger',
        'heatpump_compressor': 'Heat pump',
        'solar_pv': 'Solar PV',
        'all_residue': 'Site minus all three devices',
        'compressor_residue': 'Site minus compressor',
        'ev_residue': 'Site minus EV charger',
        'heatpump_residue': 'Site minus heat pump',
    },
    'day_types': {'workday': 'Workday', 'weekend_or_holiday': 'Weekend/holiday'},
    'shifts': {'early': 'Early shift', 'late': 'Late shift', 'night': 'Night shift'},
    'seasons': {
        'winter': 'Winter',
        'spring': 'Spring',
        'summer': 'Summer',
        'autumn': 'Autumn',
        'unknown': 'Unknown',
    },
    'weekdays': dict(enumerate(('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'))),
    'months': dict(enumerate(('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'), 1)),
    'peak_levels': {
        'unknown': 'Unknown',
        'very_high': 'Very high',
        'high': 'High',
        'elevated': 'Elevated',
        'normal': 'Normal',
    },
    'profile_columns': {
        'weekday': 'Weekday',
        'hour': 'Hour',
        'minute': 'Minute',
        'holiday': 'Holiday',
        'day_type': 'Day type',
    },
    'profile_report': {
        'title': 'Solar enrichment profile diagnostics',
        'reference_rows': 'Reference rows',
        'weekday_groups': 'Weekday groups',
        'day_type_groups': 'Day-type groups',
        'overall_median': 'Overall median (kWh)',
        'minimum_samples': 'Minimum samples per group',
        'weekday_table': 'Groups by weekday, hour and minute',
        'day_type_table': 'Groups by day type, hour and minute',
    },
}

LABELS_BY_LANGUAGE = {'german': GERMAN_LABELS, 'english': ENGLISH_LABELS}
OUTPUT_LANGUAGE = os.environ.get('PIPELINE_OUTPUT_LANGUAGE', 'german').strip().lower()
if OUTPUT_LANGUAGE not in LABELS_BY_LANGUAGE:
    raise ValueError("PIPELINE_OUTPUT_LANGUAGE must be 'german' or 'english'.")
OUTPUT_LABELS = LABELS_BY_LANGUAGE[OUTPUT_LANGUAGE]
