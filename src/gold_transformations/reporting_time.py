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

"""Gold reporting-year boundaries and the summed autumn clock hour."""

import pandas as pd

from src.data_contracts.silver.common import LOCAL_TIMEZONE


def in_analysis_year(ends: pd.Series, year: int) -> pd.Series:
    """Include the midnight closing the reporting year and exclude the one opening it."""
    return ends.between(f'{year}-01-01', f'{year + 1}-01-01', inclusive='right')


def sum_autumn_clock_hour(frame: pd.DataFrame) -> pd.DataFrame:
    """Combine repeated Berlin autumn labels without discarding observed energy.

    Power is summed too: it represents the combined energy per reporting interval,
    not an instantaneous physical load. Already combined sources remain unchanged.
    Other duplicate labels retain their existing handling.
    """
    out = frame.copy()
    times = pd.to_datetime(out['time_local'])
    within_interval = times
    if times.dt.tz is not None:
        local = times.dt.tz_convert(LOCAL_TIMEZONE)
        # The second 02:00 closes the first pass through the repeated hour.
        # On the summed clock both passes end at 03:00.
        minute = pd.Timedelta(minutes=1)
        within_interval = (local - minute).dt.tz_localize(None)
        times = local.dt.tz_localize(None)
        times = times.where(within_interval < times, within_interval + minute)
    out['time_local'] = times
    keys = [column for column in ['device', 'resolution', 'time_local'] if column in out]
    autumn = (
        times.notna()
        & within_interval.dt.tz_localize(LOCAL_TIMEZONE, ambiguous='NaT', nonexistent='shift_forward').isna()
    )
    repeated = autumn & out.duplicated(keys, keep=False)
    if not repeated.any():
        return out

    values = ['power_w', 'power_kw', 'energy_wh', 'energy_kwh']
    values = [column for column in values if column in out]
    flags = ['has_incomplete_input', 'has_interpolated_input', 'is_low_coverage_day']
    components = out.loc[repeated].copy()
    if 'has_incomplete_input' in components:
        components['has_incomplete_input'] = components['has_incomplete_input'].astype('boolean') | components[
            values
        ].isna().any(axis=1)
    operations = {column: 'first' for column in out if column not in keys}
    operations.update({column: lambda series: series.sum(min_count=1) for column in values})
    operations.update(
        {column: lambda series: series.astype('boolean').any(skipna=False) for column in flags if column in out}
    )
    combined = components.groupby(keys, as_index=False).agg(operations)
    return (
        pd.concat([out.loc[~repeated], combined], ignore_index=True)[out.columns]
        .sort_values(keys)
        .reset_index(drop=True)
    )
