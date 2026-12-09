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

"""Build gold-layer peak analytics tables.

This module classifies every 15-minute site interval and joins device-level
consumption and solar production contributions.
"""

import logging
from typing import Optional

import pandas as pd

from src.data_contracts.gold.domain_tables import (
    GOLD_CONSUMPTION_PEAK_CLASSIFICATION_BY_DEVICE_15MIN_COLUMNS,
    GOLD_CONSUMPTION_PEAK_CLASSIFICATION_BY_DEVICE_15MIN_TABLE,
    GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_TABLE,
    GOLD_PEAK_ANALYTICS_GROUP,
)
from src.gold_transformations.calendar_columns import add_season_column, add_weekday_columns
from src.gold_transformations.constants import SOLAR_DEVICE_LABEL
from src.gold_transformations.domain_tables.peak_analytics.peak_classification_tables import (
    build_peak_classification_tables,
)
from src.gold_transformations.io import read_all_silver_devices, read_gold_table, read_silver_solar, save_gold_table
from src.project_paths import MAIN_CONSUMPTION_SILVER_DATASETS_DIR
from src.quality_metrics import reporting_start

logger = logging.getLogger('energy_pipeline.gold.peaks')

CONS_ORIGIN_DIR = MAIN_CONSUMPTION_SILVER_DATASETS_DIR


# ----- top-level peak analytics table build -----
def build_gold_peak_analytics_tables() -> None:
    """Build and save the gold peak analytics tables."""
    logger.info('Building Gold peak analytics tables')

    build_peak_classification_tables(str(CONS_ORIGIN_DIR))
    logger.debug('Adding device and solar contributions to peak classification')
    logger.debug('Reading 15-minute Silver device consumption including total')
    df_devices_15min = read_all_silver_devices(resolutions=['15min'], including_total=True)

    logger.debug('Reading 15-minute Silver solar production')
    df_solar_15min = read_silver_solar(resolutions=['15min'])

    logger.debug('Reading 15-minute total-power classification')
    df_classification = _read_total_power_classification()

    logger.debug('Building 15-minute classification by device and solar source')
    df_gold_classification = _build_gold_consumption_peak_classification_by_device_15min(
        df_devices_15min, df_solar_15min, df_classification
    )
    save_gold_table(
        df_gold_classification,
        group=GOLD_PEAK_ANALYTICS_GROUP,
        file_name=GOLD_CONSUMPTION_PEAK_CLASSIFICATION_BY_DEVICE_15MIN_TABLE,
    )

    logger.info('Finished Gold peak-analytics build')


# ----- functions for 15-minute peak table calculation -----
def _build_gold_consumption_peak_classification_by_device_15min(
    s_devices_df: Optional[pd.DataFrame],
    s_pv_df: Optional[pd.DataFrame],
    s_classification_df: Optional[pd.DataFrame],
) -> pd.DataFrame:
    """Build the `gold_consumption_peak_classification_by_device_15min` table.

    Merge classified 15-minute intervals with device consumption and solar
    production. The table includes normal intervals as well as elevated peaks.
    """
    devices_df, pv_df, classification_df = _prepare_peak_inputs(s_devices_df, s_pv_df, s_classification_df)
    combined_devices_df = _build_peak_device_comparison_frame(devices_df, pv_df)
    combined_df = _merge_classification_with_device_data(classification_df, combined_devices_df)
    combined_df = _add_peak_context_columns(combined_df)
    return _finalise_classification_output(combined_df)


def _prepare_peak_inputs(
    s_devices_df: Optional[pd.DataFrame],
    s_pv_df: Optional[pd.DataFrame],
    s_classification_df: Optional[pd.DataFrame],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Validate and copy the peak analytics input dataframes."""
    if s_devices_df is None or s_pv_df is None or s_classification_df is None:
        raise ValueError('Peak table inputs must not be None.')

    devices_df = s_devices_df.copy()
    pv_df = s_pv_df.copy()
    classification_df = s_classification_df.copy()
    return devices_df, pv_df, classification_df


def _build_peak_device_comparison_frame(
    devices_df: pd.DataFrame,
    pv_df: pd.DataFrame,
) -> pd.DataFrame:
    """Combine solar with device rows explicitly marked free of aggregation gaps."""
    pv_df = pv_df[['time_local', 'power_kw']].copy()
    pv_df['device'] = SOLAR_DEVICE_LABEL

    devices_df = devices_df.loc[devices_df['has_incomplete_input'].eq(False).fillna(False)].copy()
    devices_df = devices_df[['time_local', 'power_kw', 'device']]

    return pd.concat([devices_df, pv_df], ignore_index=True)


def _merge_classification_with_device_data(
    classification_df: pd.DataFrame,
    combined_devices_df: pd.DataFrame,
) -> pd.DataFrame:
    """Merge identified peak intervals with device and solar comparison data."""
    return classification_df.merge(combined_devices_df, on='time_local', how='left')


def _add_peak_context_columns(combined_df: pd.DataFrame) -> pd.DataFrame:
    """Add calendar context columns required for the gold peak table."""
    combined_df = combined_df.copy()
    combined_df['date'] = reporting_start(combined_df['time_local'], 15).dt.normalize()
    combined_df = add_weekday_columns(combined_df)
    combined_df = add_season_column(combined_df)
    return combined_df


def _finalise_classification_output(combined_df: pd.DataFrame) -> pd.DataFrame:
    """Select and order the final columns of the 15-minute peak table."""
    combined_df = combined_df.rename(columns={'power_kw': 'device_kw_avg'})
    return combined_df[list(GOLD_CONSUMPTION_PEAK_CLASSIFICATION_BY_DEVICE_15MIN_COLUMNS)]


# ----- functions for peak interval input IO -----
def _read_total_power_classification() -> pd.DataFrame:
    """Read the prepared 15-minute total-power classification."""
    df_total_classification = read_gold_table(
        GOLD_CONSUMPTION_PEAK_CLASSIFICATION_TOTAL_POWER_KW_15MIN_TABLE,
        GOLD_PEAK_ANALYTICS_GROUP,
    )
    df_total_classification = _prepare_total_power_classification_frame(df_total_classification)
    return df_total_classification


def _prepare_total_power_classification_frame(df_total_classification: pd.DataFrame) -> pd.DataFrame:
    """Prepare the gold total-power classification for device comparisons."""
    df_total_classification = df_total_classification.copy()
    df_total_classification = df_total_classification.drop(columns=['has_interpolated_input'])
    df_total_classification = df_total_classification.rename(
        columns={
            'timestamp': 'time_local',
            'avg_power_kw': 'total_kw_avg',
            'has_incomplete_input': 'has_incomplete_total_input',
        }
    )
    df_total_classification['time_local'] = pd.to_datetime(df_total_classification['time_local'])
    return df_total_classification
