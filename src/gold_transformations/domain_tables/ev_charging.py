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

"""Build gold-layer domain tables for EV charging analysis.

This module detects EV charging events from charger power data and optionally
quantifies how much of each charging session could be covered by PV production.
"""

import logging
from typing import Optional

import numpy as np
import pandas as pd

from src.data_contracts.gold.domain_tables import (
    GOLD_EV_CHARGING_EVENTS_COLUMNS,
    GOLD_EV_CHARGING_EVENTS_TABLE,
    GOLD_EV_CHARGING_GROUP,
)
from src.gold_transformations.constants import EV_CHARGER_DEVICE_LABEL
from src.gold_transformations.domain_tables.device_statistics.activity import (
    estimate_device_thresholds,
    require_device_threshold_keys,
)
from src.gold_transformations.io import read_all_silver_devices, read_silver_solar, save_gold_table
from src.quality_metrics import complete_interval_mask, has_missing_pv_data

logger = logging.getLogger('energy_pipeline.gold.ev')


# ----- top-level EV charging table build -----
def build_gold_ev_charging_tables() -> None:
    """Build and save the gold EV charging tables."""
    logger.info('Building Gold EV charging events')

    logger.debug('Reading 5-minute Silver device consumption without total')
    s_devices_df = read_all_silver_devices(resolutions=['5min'], including_total=False)

    logger.debug('Filtering Silver device data to EV charger rows')
    s_devices_df = s_devices_df.loc[s_devices_df['device'] == EV_CHARGER_DEVICE_LABEL].copy()

    logger.debug('Reading 5-minute Silver solar production')
    s_pv_df = read_silver_solar(resolutions=['5min'])

    logger.debug('Detecting EV charging events and calculating PV alignment')
    df_ev_charging = _build_gold_ev_charging_events(s_devices_df, s_pv_df)
    save_gold_table(df_ev_charging, GOLD_EV_CHARGING_GROUP, GOLD_EV_CHARGING_EVENTS_TABLE)

    logger.debug('Finished Gold EV charging build')


# ----- functions for EV charging event calculation -----
def _build_gold_ev_charging_events(
    s_devices_df: pd.DataFrame,
    s_pv_df: Optional[pd.DataFrame] = None,
    device_thresholds_kw: Optional[dict[str, float]] = None,
    min_duration_min: int = 10,
    min_energy_kwh: float = 0.3,
) -> pd.DataFrame:
    """Build the `gold_ev_charging_events` table.

    Detect and summarise EV charging sessions from EV charger power time series
    and optionally calculate PV-covered energy during each charging event.
    None estimates device thresholds; an explicit map must cover every input device.
    """
    df_ev = _prepare_ev_event_input(s_devices_df)
    df_ev = _add_ev_thresholds(df_ev, device_thresholds_kw)
    df_ev = _add_ev_on_state(df_ev)
    on_rows = _extract_ev_on_rows(df_ev)

    if on_rows.empty:
        return _empty_ev_events_frame()

    on_rows = _add_ev_pv_alignment(on_rows, s_pv_df)
    events = _aggregate_ev_events(on_rows)
    events = _filter_ev_events(events, min_duration_min, min_energy_kwh)

    if events.empty:
        return _empty_ev_events_frame()

    return _finalise_ev_events_output(events)


def _prepare_ev_event_input(s_devices_df: pd.DataFrame) -> pd.DataFrame:
    """Prepare EV charger input rows for event detection."""
    df_ev = s_devices_df.copy()
    df_ev['time_local'] = pd.to_datetime(df_ev['time_local'])
    return df_ev.sort_values(['device', 'time_local'])


def _add_ev_thresholds(
    df_ev: pd.DataFrame,
    device_thresholds_kw: Optional[dict[str, float]],
) -> pd.DataFrame:
    """Add per-device power thresholds used to classify charger on-states."""
    df_ev = df_ev.copy()
    if device_thresholds_kw is None:
        device_thresholds_kw = estimate_device_thresholds(df_ev)
    else:
        require_device_threshold_keys(df_ev, device_thresholds_kw)

    df_ev['threshold_kw'] = df_ev['device'].map(device_thresholds_kw)
    return df_ev


def _add_ev_on_state(df_ev: pd.DataFrame) -> pd.DataFrame:
    """Split EV blocks on state/time changes; unknown completeness cannot be active."""
    df_ev = df_ev.copy()
    df_ev['valid'] = complete_interval_mask(df_ev['power_kw'], df_ev['has_incomplete_input'])
    df_ev['is_on'] = df_ev['valid'] & (df_ev['power_kw'] >= df_ev['threshold_kw'])
    state_changed = df_ev['is_on'].ne(df_ev.groupby('device')['is_on'].shift())
    continuity_broken = df_ev.groupby('device')['time_local'].diff().ne(pd.Timedelta(minutes=5))
    df_ev['block_id'] = (state_changed | continuity_broken).groupby(df_ev['device']).cumsum()
    return df_ev


def _extract_ev_on_rows(df_ev: pd.DataFrame) -> pd.DataFrame:
    """Return only rows that belong to active EV charging blocks."""
    return df_ev[df_ev['is_on']].copy()


def _add_ev_pv_alignment(
    on_rows: pd.DataFrame,
    s_pv_df: Optional[pd.DataFrame],
) -> pd.DataFrame:
    """Add PV-covered energy estimates to active EV charging rows."""
    on_rows = on_rows.copy()
    pv = _prepare_ev_pv_input(s_pv_df)
    if pv['time_local'].duplicated().any():
        raise ValueError('Duplicate five-minute Solar timestamps in the EV PV input.')
    on_rows = on_rows.merge(pv, on='time_local', how='left')
    on_rows['pv_power_kw'] = on_rows['pv_power_kw'].clip(lower=0)

    interval_hours = 5.0 / 60.0
    on_rows['pv_covered_kwh'] = np.minimum(on_rows['power_kw'].clip(lower=0), on_rows['pv_power_kw']) * interval_hours
    return on_rows


def _prepare_ev_pv_input(s_pv_df: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Prepare PV input rows used for EV charging alignment calculations."""
    if s_pv_df is None:
        return pd.DataFrame(columns=['time_local', 'pv_power_kw'])

    pv = s_pv_df.copy()
    pv = pv[pv['resolution'] == '5min'].copy()
    pv['time_local'] = pd.to_datetime(pv['time_local'])
    pv['pv_power_kw'] = pv['power_kw']
    return pv[['time_local', 'pv_power_kw']]


def _aggregate_ev_events(on_rows: pd.DataFrame) -> pd.DataFrame:
    """Aggregate active EV rows into event-level charging sessions."""
    grp = on_rows.groupby(['device', 'block_id'])

    events = grp['time_local'].agg(start_time='min', end_time='max').reset_index()
    events['n_slots'] = grp.size().values
    events['energy_kwh'] = grp['energy_kwh'].sum().values
    events['avg_power_kw'] = grp['power_kw'].mean().values
    events['pv_alignment_kwh'] = grp['pv_covered_kwh'].sum().values
    events['has_missing_pv_data'] = grp['pv_power_kw'].apply(has_missing_pv_data).values
    events['duration_min'] = events['n_slots'] * 5
    return events


def _filter_ev_events(
    events: pd.DataFrame,
    min_duration_min: int,
    min_energy_kwh: float,
) -> pd.DataFrame:
    """Filter out tiny or insignificant EV charging events."""
    return events[(events['duration_min'] >= min_duration_min) & (events['energy_kwh'] >= min_energy_kwh)].copy()


def _finalise_ev_events_output(events: pd.DataFrame) -> pd.DataFrame:
    """Create event IDs and select the final output columns for EV events."""
    events = events.copy()
    # Keep the same event key when the charger display label changes.
    device_key = events['device'].replace(EV_CHARGER_DEVICE_LABEL, 'ev_charger')
    events['event_id'] = device_key.astype(str) + '_' + events['start_time'].dt.strftime('%Y%m%dT%H%M%S')
    return events[list(GOLD_EV_CHARGING_EVENTS_COLUMNS)].sort_values(['start_time', 'device'])


def _empty_ev_events_frame() -> pd.DataFrame:
    """Return an empty EV charging events dataframe with the target schema."""
    return pd.DataFrame(columns=GOLD_EV_CHARGING_EVENTS_COLUMNS)
