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

"""Helpers for final silver timestamp columns."""

import pandas as pd

from src.data_contracts.silver.common import LOCAL_TIMEZONE, TIME_LOCAL_COLUMN, TIME_UTC_COLUMN


def add_silver_time_columns(
    df: pd.DataFrame,
    source_col: str,
    *,
    drop_source: bool = False,
) -> pd.DataFrame:
    """Add final silver time columns from a Europe/Berlin source timestamp."""
    out = df.copy()
    time_local = pd.to_datetime(out[source_col], errors='coerce')

    out[TIME_LOCAL_COLUMN] = time_local
    out[TIME_UTC_COLUMN] = (
        time_local.dt.tz_localize(LOCAL_TIMEZONE, ambiguous=True, nonexistent='shift_forward')
        .dt.tz_convert('UTC')
        .dt.tz_localize(None)
    )

    if drop_source and source_col not in {TIME_LOCAL_COLUMN, TIME_UTC_COLUMN}:
        out = out.drop(columns=[source_col])
    return out


def normalise_silver_time_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Rebuild `time_local` from `time_utc` before writing final silver files."""
    out = df.copy()
    time_utc = pd.to_datetime(out[TIME_UTC_COLUMN], utc=True, errors='coerce')
    out[TIME_UTC_COLUMN] = time_utc.dt.tz_localize(None)
    out[TIME_LOCAL_COLUMN] = time_utc.dt.tz_convert(LOCAL_TIMEZONE).dt.tz_localize(None)
    return out
