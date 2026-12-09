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

"""Shared silver-layer labels, resolutions, and folder names."""

from dataclasses import dataclass

LOCAL_TIMEZONE = 'Europe/Berlin'
TIME_LOCAL_COLUMN = 'time_local'
TIME_UTC_COLUMN = 'time_utc'


@dataclass(frozen=True)
class SilverResolution:
    """Output resolution label and pandas resampling rule."""

    # Stable folder/file label used in silver output names.
    label: str

    # Pandas resampling rule used to derive this resolution.
    rule: str


# Raw native high-frequency label used before aggregation.
SILVER_30S_RESOLUTION = '30s'
# Canonical five-minute resolution used by downstream gold builders.
SILVER_5MIN_RESOLUTION = '5min'
# Canonical fifteen-minute resolution used by peak and profile builders.
SILVER_15MIN_RESOLUTION = '15min'

# Human-readable output label by other resolutions.
SILVER_HOURLY_RESOLUTION = 'hourly'
SILVER_DAILY_RESOLUTION = 'daily'
SILVER_WEEKLY_RESOLUTION = 'weekly'
SILVER_MONTHLY_RESOLUTION = 'monthly'

# Label used when a function or file represents all available resolutions.
SILVER_ALL_RESOLUTIONS_LABEL = 'all_resolutions'

# Silver resolutions derived from finer-grained inputs through resampling.
SILVER_AGGREGATED_RESOLUTIONS = (
    SilverResolution(label=SILVER_15MIN_RESOLUTION, rule='15min'),
    SilverResolution(label=SILVER_HOURLY_RESOLUTION, rule='h'),
    SilverResolution(label=SILVER_DAILY_RESOLUTION, rule='D'),
    SilverResolution(label=SILVER_WEEKLY_RESOLUTION, rule='W-MON'),
    SilverResolution(label=SILVER_MONTHLY_RESOLUTION, rule='MS'),
)

# Output labels expected for total-consumption silver exports.
SILVER_TOTAL_RESOLUTION_LABELS = (
    SILVER_5MIN_RESOLUTION,
    *(resolution.label for resolution in SILVER_AGGREGATED_RESOLUTIONS),
)

# Standard folder name for final per-device or per-plant CSV exports.
DATASETS_DIR_NAME = 'datasets'

# Standard folder name for compact raw-source inventories.
RAW_INVENTORY_DIR_NAME = 'raw_inventory'

# Standard folder name for wide-format solar outputs.
WIDE_FORMAT_DIR_NAME = 'wide_format'

# Standard folder name for normalized/long solar outputs.
LONG_FORMAT_DIR_NAME = 'long_format'

# Standard folder name for cleaned source snapshots.
CLEANED_DIR_NAME = 'cleaned'

# Standard folder name for intermediate pipeline artifacts.
INTERMEDIATE_DIR_NAME = 'intermediate'

# Standard folder name for diagnostic data before gap filling.
BEFORE_GAP_FILL_DIR_NAME = 'before_gap_fill'
