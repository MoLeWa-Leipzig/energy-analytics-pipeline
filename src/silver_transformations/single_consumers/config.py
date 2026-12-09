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

"""Configuration for the single-consumer preprocessing pipeline."""

# Devices in the shared analysis. Compressor 2 is a separate February 2026 comparison.
# Names must match the folder names under the single-consumer root.
DEVICES_TO_CALC = [
    'ev_charger',
    'heatpump_compressor',
    'main_compressor',
]

# Global date window applied when loading raw single-consumer data.
# The loaded range is also limited by the available source data.
START_DATE = '2025-02-01T00:00:00Z'
END_DATE = '2026-06-01T00:00:00Z'

# Separate exploratory inventory window; no upper bound.
RAW_INVENTORY_START_DATE = '2025-01-20T09:00:00Z'

# Maximum interpolation gap per device, expressed in seconds.
# The thresholds are derived from each device's nominal source resolution.
DEVICE_FILL_THRESHOLDS_S = {
    'main_compressor': 60,  # 5s nominal -> fill up to 60s
    'second_compressor': 60,
    'heatpump_compressor': 90,  # 15s nominal -> fill up to 90s
    'ev_charger': 30,  # 1s nominal -> fill up to 30s
}
