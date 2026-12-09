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

"""Shared constants and helper functions for split gold base-table modules."""

from typing import Optional

import pandas as pd

from src.gold_transformations.constants import (
    COMPRESSOR_DEVICE_LABEL,
    DEVICE_LABELS,
    EV_CHARGER_DEVICE_LABEL,
    HEAT_PUMP_DEVICE_LABEL,
    TOTAL_DEVICE_LABEL,
)
from src.quality_metrics import reporting_start, valid_local_time_mask

RESIDUE_DEVICE_SPECS = [
    (DEVICE_LABELS['compressor_residue'], COMPRESSOR_DEVICE_LABEL),
    (DEVICE_LABELS['ev_residue'], EV_CHARGER_DEVICE_LABEL),
    (DEVICE_LABELS['heatpump_residue'], HEAT_PUMP_DEVICE_LABEL),
    (DEVICE_LABELS['all_residue'], None),
]
EXCLUDED_DEVICE_TOTALS = {TOTAL_DEVICE_LABEL, *(label for label, _ in RESIDUE_DEVICE_SPECS)}


def reporting_dates(df: pd.DataFrame) -> pd.Series:
    """Native readings end at the label. Coarser rows already start there."""
    minutes = df['resolution'].map({'5min': 5, '15min': 15}).fillna(0)
    return reporting_start(df['time_local'], minutes).dt.normalize()


def resample_from_15min(
    df_base: pd.DataFrame,
    rule: str,
    resolution_label: str,
) -> pd.DataFrame:
    """Resample 15-minute device data to a coarser output resolution."""
    if df_base.empty:
        return df_base.copy()

    df_base = df_base.set_index(reporting_start(df_base['time_local'], 15))
    df_base = df_base.loc[df_base.index.notna()]

    agg_spec = {}
    for col, func in [
        ('power_w', 'mean'),
        ('power_kw', 'mean'),
        ('energy_wh', 'sum'),
        ('energy_kwh', 'sum'),
    ]:
        if col in df_base.columns:
            agg_spec[col] = (lambda values: values.sum(min_count=1)) if func == 'sum' else func

    def _agg_bool_any(series: pd.Series) -> bool:
        """Aggregate boolean-like columns safely using an `any` reduction."""
        return series.fillna(False).astype(bool).any()

    for col in ['has_incomplete_input', 'is_low_coverage_day']:
        if col in df_base.columns:
            agg_spec[col] = _agg_bool_any

    df_resampled = (
        df_base.groupby('device', group_keys=True)
        .resample(rule, label='left', closed='left')
        .agg(agg_spec)
        .reset_index()
    )

    df_resampled['resolution'] = resolution_label
    return df_resampled.loc[valid_local_time_mask(df_resampled['time_local'])].reset_index(drop=True)


def calculate_group_residue_value(
    grp: pd.DataFrame,
    total_val: float,
    source_label: Optional[str],
    value_col: str,
) -> float:
    """Require the named device; combined residues retain available-device subtraction."""
    if source_label is None:
        device_values = grp.loc[grp['device'] != TOTAL_DEVICE_LABEL, value_col]
        all_devices_val = device_values.sum(min_count=len(device_values))
        return total_val - all_devices_val

    sub = grp.loc[grp['device'] == source_label]
    source_val = float('nan') if sub.empty else float(sub[value_col].iloc[0])
    return total_val - source_val
