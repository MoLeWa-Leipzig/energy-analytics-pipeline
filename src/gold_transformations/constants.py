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

"""Shared labels and reporting scope used by gold transformations."""

from src.data_contracts.output_labels import OUTPUT_LABELS

DEVICE_LABELS = OUTPUT_LABELS['devices']
TOTAL_DEVICE_LABEL = DEVICE_LABELS['site_total']
COMPRESSOR_DEVICE_LABEL = DEVICE_LABELS['main_compressor']
SECOND_COMPRESSOR_DEVICE_LABEL = DEVICE_LABELS['second_compressor']
EV_CHARGER_DEVICE_LABEL = DEVICE_LABELS['ev_charger']
HEAT_PUMP_DEVICE_LABEL = DEVICE_LABELS['heatpump_compressor']
SOLAR_DEVICE_LABEL = DEVICE_LABELS['solar_pv']

WORKDAY_LABEL = OUTPUT_LABELS['day_types']['workday']
NON_WORKDAY_LABEL = OUTPUT_LABELS['day_types']['weekend_or_holiday']
EARLY_SHIFT_LABEL = OUTPUT_LABELS['shifts']['early']
LATE_SHIFT_LABEL = OUTPUT_LABELS['shifts']['late']
NIGHT_SHIFT_LABEL = OUTPUT_LABELS['shifts']['night']

PEAK_LEVEL_LABELS = OUTPUT_LABELS['peak_levels']

# Compressor 2 belongs to a separate February 2026 comparison, not the 2025 site analysis.
ANALYSIS_YEAR = 2025

SILVER_SINGLE_DEVICE_FOLDER_BY_GOLD_LABEL = {
    EV_CHARGER_DEVICE_LABEL: 'ev_charger',
    HEAT_PUMP_DEVICE_LABEL: 'heatpump_compressor',
    COMPRESSOR_DEVICE_LABEL: 'main_compressor',
}
