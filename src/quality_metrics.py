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

"""Shared interval and coverage calculations for Silver and Gold."""

from functools import cache
from functools import lru_cache as lru_cache
from typing import Union

import pandas as pd

from src.data_contracts.silver.common import LOCAL_TIMEZONE

LOW_COVERAGE_DAY_MAX_MISSING_MINUTES = 180


def complete_interval_mask(values: pd.Series, incomplete_input_flags: pd.Series) -> pd.Series:
    """Count a value as covered only when its aggregation inputs are complete."""
    return values.notna() & incomplete_input_flags.eq(False).fillna(False)


@cache
def local_day_slots(local_date: object, interval_minutes: int = 5) -> pd.DatetimeIndex:
    """Return reporting clock slots: sum the autumn fold, retain the spring gap."""
    if interval_minutes <= 0:
        raise ValueError('interval_minutes must be positive.')
    day = pd.Timestamp(local_date).date()
    start = pd.Timestamp(day).tz_localize(LOCAL_TIMEZONE)
    end = (pd.Timestamp(day) + pd.Timedelta(days=1)).tz_localize(LOCAL_TIMEZONE)
    slots = pd.date_range(start, end, freq=f'{interval_minutes}min', inclusive='left')
    return slots[~slots.tz_localize(None).duplicated()]


def expected_slots_for_local_date(local_date: object, interval_minutes: int = 5) -> int:
    """Count reporting slots on a local day (276 in spring, otherwise 288 at five minutes)."""
    return len(local_day_slots(local_date, interval_minutes))


def expected_slots_for_local_hours(
    dates: object,
    hours: set[int],
    interval_minutes: int = 5,
) -> int:
    """Count scheduled slots in selected local hours across supplied calendar dates."""
    return sum(int(local_day_slots(day, interval_minutes).hour.isin(hours).sum()) for day in dates)


def daily_slot_coverage_ratio(
    dates: pd.Series,
    valid_slots: pd.Series,
    interval_minutes: int = 5,
) -> pd.Series:
    """Divide valid slot counts by the scheduled slots on each row's local date."""
    expected = dates.map(lambda day: expected_slots_for_local_date(day, interval_minutes))
    return valid_to_expected_ratio(valid_slots, expected)


def valid_to_expected_ratio(valid_slots: pd.Series, expected_slots: pd.Series) -> pd.Series:
    """Calculate bounded coverage and reject duplicate or impossible slot counts."""
    if expected_slots.le(0).any():
        raise ValueError('Expected slot counts must be positive.')
    if valid_slots.lt(0).any() or valid_slots.gt(expected_slots).any():
        raise ValueError('Valid slot counts must be between zero and expected slots.')
    return valid_slots / expected_slots


def exceeds_daily_missing_minutes(
    dates: pd.Series,
    valid_slots: pd.Series,
    interval_minutes: int = 5,
) -> pd.Series:
    """Apply the existing three-hour missing-data rule using local-day slot counts."""
    expected = dates.map(lambda day: expected_slots_for_local_date(day, interval_minutes))
    return (expected - valid_slots) * interval_minutes > LOW_COVERAGE_DAY_MAX_MISSING_MINUTES


def has_missing_pv_data(values: pd.Series) -> bool:
    """Flag an EV event or heat-pump day if any aligned PV value is absent."""
    return bool(values.isna().any())


def valid_local_time_mask(values: pd.Series) -> pd.Series:
    """Filter out null timestamps and times skipped by the spring daylight saving jump."""
    timestamps = pd.to_datetime(values)
    if timestamps.dt.tz is not None:
        return timestamps.notna()
    return timestamps.dt.tz_localize(LOCAL_TIMEZONE, ambiguous=True, nonexistent='NaT').notna()


def reporting_start(ends: pd.Series, minutes: Union[int, pd.Series]) -> pd.Series:
    """Map interval ends to starts on the Berlin reporting clock, leaving measurement labels intact."""
    ends = pd.to_datetime(ends)
    duration = pd.to_timedelta(minutes, unit='min')
    if ends.dt.tz is not None:
        return ends - duration
    # Subtract elapsed time across the spring jump. Invalid end labels stay missing.
    local = ends.dt.tz_localize(LOCAL_TIMEZONE, ambiguous=True, nonexistent='NaT')
    return (local - duration).dt.tz_localize(None)


def resample_local_quarters(df: pd.DataFrame, **aggregations: tuple[str, object]) -> pd.DataFrame:
    """Aggregate right-closed quarters without splitting the spring clock jump.

    For naive Berlin labels, 01:50/01:55 belong to the quarter ending 03:00 when
    02:00 is skipped. Adjust only the temporary grouping index; preserve the
    existing naive autumn interpretation. Already zoned indexes resample directly.
    """
    grouped = df.copy()
    # A schema-bearing empty CSV can arrive with a plain, non-datetime index.
    if grouped.empty:
        grouped.index = pd.DatetimeIndex(grouped.index)
    if grouped.index.tz is None:
        quarter_ends = grouped.index.ceil('15min')
        valid_ends = quarter_ends.tz_localize(LOCAL_TIMEZONE, ambiguous=True, nonexistent='shift_forward').tz_localize(
            None
        )
        grouped.index = grouped.index + (valid_ends - quarter_ends)
    result = grouped.resample('15min', label='right', closed='right').agg(**aggregations)
    if grouped.empty:
        # pandas 2.2 gives empty named aggregations a spurious two-level index.
        result.index = grouped.index
    return result.loc[valid_local_time_mask(result.index.to_series())]
