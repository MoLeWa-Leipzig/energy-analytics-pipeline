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

"""Shared helpers for threshold-based device activity classification."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Optional

import pandas as pd

from src.quality_metrics import complete_interval_mask, reporting_start, valid_local_time_mask

logger = logging.getLogger('energy_pipeline.gold.stats.activity')


@dataclass(frozen=True)
class ActivityThresholdConfig:
    """Configuration for deriving per-device activity thresholds."""

    min_kw: float = 0.05
    frac_of_p95: float = 0.15


def estimate_device_thresholds(
    df_devices: pd.DataFrame,
    config: Optional[ActivityThresholdConfig] = None,
    min_kw: Optional[float] = None,
    frac_of_p95: Optional[float] = None,
) -> dict[str, float]:
    """Estimate one activity threshold in kW for each device."""
    if config is None:
        config = ActivityThresholdConfig()
    if min_kw is not None or frac_of_p95 is not None:
        config = ActivityThresholdConfig(
            min_kw=config.min_kw if min_kw is None else min_kw,
            frac_of_p95=config.frac_of_p95 if frac_of_p95 is None else frac_of_p95,
        )

    thresholds: dict[str, float] = {}

    for device, series in df_devices.groupby('device')['power_kw']:
        series = series.dropna()
        series_pos = series[series > 0]

        if series_pos.empty:
            thresholds[str(device)] = config.min_kw
            logger.info(
                'Device %s: no positive power samples; using minimum activity threshold %s kW', device, config.min_kw
            )
            continue

        p95 = series_pos.quantile(0.95)
        if pd.isna(p95) or p95 <= 0:
            thresholds[str(device)] = config.min_kw
            logger.warning(
                'Device %s: invalid positive-power p95; using minimum activity threshold %s kW', device, config.min_kw
            )
        else:
            thresholds[str(device)] = max(config.min_kw, float(config.frac_of_p95 * p95))

    return thresholds


def require_device_threshold_keys(
    df_devices: pd.DataFrame,
    thresholds: Mapping[str, float],
) -> None:
    """Reject explicit maps that omit any device present in the analysis input."""
    missing_devices = sorted(set(df_devices['device']) - set(thresholds))
    if missing_devices:
        raise ValueError(
            f'Missing device thresholds (kW) for: {", ".join(missing_devices)}. '
            'Provide every analysed device or pass None to estimate thresholds.'
        )


def prepare_device_activity_frame(
    s_devices_df: pd.DataFrame,
    device_thresholds_kw: Optional[Mapping[str, float]] = None,
    threshold_config: Optional[ActivityThresholdConfig] = None,
) -> tuple[pd.DataFrame, dict[str, float]]:
    """Prepare a 5-minute activity frame; explicit maps must cover its devices."""
    df = s_devices_df.copy()
    df = df[df['resolution'] == '5min'].copy()
    if df.empty:
        raise ValueError('No 5min rows found in the combined silver single-consumer device input.')
    if 'has_incomplete_input' not in df.columns:
        raise ValueError('Combined silver device input is missing has_incomplete_input.')

    df['date'] = reporting_start(df['time_local'], 5).dt.date
    df['resolution_int'] = 5
    valid_timestamp = valid_local_time_mask(df['time_local'])
    df['valid'] = df['power_kw'].notna() & valid_timestamp
    df['_is_complete_slot'] = complete_interval_mask(df['power_kw'], df['has_incomplete_input']) & valid_timestamp

    if device_thresholds_kw is None:
        if threshold_config is None:
            threshold_config = ActivityThresholdConfig()
        thresholds = estimate_device_thresholds(df, config=threshold_config)
    else:
        thresholds = dict(device_thresholds_kw)
        require_device_threshold_keys(df, thresholds)

    df['threshold_kw'] = df['device'].map(thresholds)
    df['is_active'] = df['valid'] & (df['power_kw'] > df['threshold_kw'])
    return df, thresholds
