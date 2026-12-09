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

"""Shared column-enrichment helpers for gold table construction.

This module provides reusable helpers for weekday, season, workday/day-type,
month labels, and shift assignment.
"""

from typing import Optional

import numpy as np
import pandas as pd

from src.data_contracts.output_labels import OUTPUT_LABELS
from src.gold_transformations.constants import (
    EARLY_SHIFT_LABEL,
    LATE_SHIFT_LABEL,
    NIGHT_SHIFT_LABEL,
    NON_WORKDAY_LABEL,
    WORKDAY_LABEL,
)
from src.gold_transformations.io import read_lookup_table
from src.project_paths import HOLIDAYS_PATH


# ----- shared datetime validation helper -----
def _prepare_date_column(
    df: pd.DataFrame,
    date_col: str,
    inplace: bool,
) -> pd.DataFrame:
    """Validate and convert a date-like column for downstream helper logic."""
    if not inplace:
        df = df.copy()

    if date_col not in df.columns:
        raise ValueError(f"Column '{date_col}' not found in DataFrame.")

    df[date_col] = pd.to_datetime(df[date_col])
    return df


# ----- functions for weekday calculation -----
def add_weekday_columns(
    df: pd.DataFrame,
    date_col: str = 'date',
    inplace: bool = False,
) -> pd.DataFrame:
    """Add numeric and short weekday columns."""
    df = _prepare_date_column(df, date_col, inplace=inplace)
    df['weekday'] = df[date_col].dt.weekday
    df['weekday_str'] = df['weekday'].map(OUTPUT_LABELS['weekdays'])
    return df


# ----- functions for season calculation -----
def add_season_column(
    df: pd.DataFrame,
    date_col: str = 'date',
    inplace: bool = False,
) -> pd.DataFrame:
    """Add season name and numeric season order columns."""
    df = _prepare_date_column(df, date_col, inplace=inplace)
    month = df[date_col].dt.month

    seasons = OUTPUT_LABELS['seasons']
    df['season'] = np.select(
        [
            month.isin([12, 1, 2]),
            month.isin([3, 4, 5]),
            month.isin([6, 7, 8]),
            month.isin([9, 10, 11]),
        ],
        [seasons['winter'], seasons['spring'], seasons['summer'], seasons['autumn']],
        default=seasons['unknown'],
    )
    df['season_nr'] = np.select(
        [
            month.isin([12, 1, 2]),
            month.isin([3, 4, 5]),
            month.isin([6, 7, 8]),
            month.isin([9, 10, 11]),
        ],
        [1, 2, 3, 4],
        default=0,
    )
    return df


# ----- functions for workday and day-type calculation -----
def add_is_day_type_column(
    df: pd.DataFrame,
    date_col: str = 'date',
    holidays: Optional[list[str]] = None,
    inplace: bool = False,
) -> pd.DataFrame:
    """Add day-type information using weekdays and whole local holiday dates."""
    if holidays is None:
        holidays = read_lookup_table(HOLIDAYS_PATH.name)['holidays'].tolist()

    df = _prepare_date_column(df, date_col, inplace=inplace)
    weekday = df[date_col].dt.weekday
    df['is_workday'] = weekday < 5

    if holidays:
        holiday_dates = pd.to_datetime(holidays, format='%m/%d/%Y')
        df.loc[df[date_col].dt.date.isin(holiday_dates.date), 'is_workday'] = False

    df['day_type'] = df['is_workday'].apply(lambda is_workday: WORKDAY_LABEL if is_workday else NON_WORKDAY_LABEL)
    df.drop(columns=['is_workday'], inplace=True)
    return df


# ----- functions for month label calculation -----
def add_month_str(
    df: pd.DataFrame,
    date_col: str = 'date',
    inplace: bool = False,
) -> pd.DataFrame:
    """Add short month labels."""
    df = _prepare_date_column(df, date_col, inplace=inplace)
    df['month_str'] = df[date_col].dt.month.map(OUTPUT_LABELS['months'])
    return df


# ----- functions for shift calculation -----
def get_shift(hour: int) -> str:
    """Map an hour of day to the configured shift label."""
    if 6 <= hour < 14:
        return EARLY_SHIFT_LABEL
    if 14 <= hour < 22:
        return LATE_SHIFT_LABEL
    return NIGHT_SHIFT_LABEL
