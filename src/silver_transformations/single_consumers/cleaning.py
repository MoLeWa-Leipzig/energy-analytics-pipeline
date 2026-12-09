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

"""Clean and diagnose raw single-consumer DS data before silver transformations."""

import logging
from pathlib import Path
from typing import Optional, Union

import numpy as np
import pandas as pd

from src.data_contracts.silver.single_consumers import (
    consumer_cleaned_filename,
    consumer_missing_phase_rows_filename,
    consumer_missing_total_power_rows_filename,
    consumer_power_mismatch_filename,
    consumer_reconstructed_phase_rows_filename,
)
from src.pipeline_logging import display_log_path
from src.silver_transformations.single_consumers.io import load_ds_directory

logger = logging.getLogger('energy_pipeline.devices.clean')
analysis_logger = logging.getLogger('energy_pipeline.devices.analysis')


def _prepare_timestamps(df: pd.DataFrame) -> pd.DataFrame:
    """Parse raw timestamps and add UTC and local timestamp columns."""
    df['time_utc'] = pd.to_datetime(df['time'], utc=True, errors='coerce')
    df = df.drop(columns=['time'])
    df['time_local'] = df['time_utc'].dt.tz_convert(tz='Europe/Berlin')
    df = df.sort_values('time_utc')
    return df


def _drop_or_export_missing_power_rows(
    df: pd.DataFrame,
    save_dir: str,
    device_key: str,
    drop_missing_phase_rows: bool = True,
) -> pd.DataFrame:
    """Persist and optionally remove rows with missing phase or total power values.

    The function always exports rows where phase A or B is missing. When phase C
    is absent, rows with missing total power are exported and removed because
    total power is required to reconstruct the missing phase in later stages.
    """
    initial_len = len(df)
    missing_phase_mask = df['root.egy_watt_a'].isna() | df['root.egy_watt_b'].isna()
    missing_phase_rows = df[missing_phase_mask]
    missing_phase_path = Path(save_dir) / consumer_missing_phase_rows_filename(device_key)
    missing_phase_rows.to_csv(missing_phase_path, index=False)
    missing_phase_action = 'Removed' if drop_missing_phase_rows else 'Exported'
    logger.log(
        logging.INFO if len(missing_phase_rows) else logging.DEBUG,
        f'{missing_phase_action} {len(missing_phase_rows):,} rows out of {initial_len:,} '
        f'({round(len(missing_phase_rows) / initial_len, ndigits=2) * 100}%) because phase A or B was missing. '
        f'Exported affected rows to: {display_log_path(missing_phase_path)}',
    )
    if drop_missing_phase_rows:
        df = df[~missing_phase_mask]

    if 'root.egy_watt_c' not in df.columns:
        missing_total_mask = df['root.egy_watt'].isna()
        missing_total_rows = df[missing_total_mask]
        missing_total_path = Path(save_dir) / consumer_missing_total_power_rows_filename(device_key)
        missing_total_rows.to_csv(missing_total_path, index=False)
        logger.log(
            logging.INFO if len(missing_total_rows) else logging.DEBUG,
            f'Removed {len(missing_total_rows):,} rows out of {initial_len:,} '
            f'({round(len(missing_total_rows) / initial_len, ndigits=2) * 100}%) because total power was missing. '
            f'Exported affected rows to: {display_log_path(missing_total_path)}',
        )
        return df[~missing_total_mask]
    return df


def _update_power_for_missing_phase_rows(df: pd.DataFrame, save_path: str) -> pd.DataFrame:
    """Rebuild absolute power for rows with incomplete phase A/B data."""
    df = df.copy()
    missing_phase_mask = df['root.egy_watt_a'].isna() | df['root.egy_watt_b'].isna()
    absolute_subset = df.loc[missing_phase_mask, ['root.egy_watt', 'root.egy_watt_a', 'root.egy_watt_b']].abs()
    if len(absolute_subset) > 0:
        existing_phase = absolute_subset['root.egy_watt_a'].combine_first(absolute_subset['root.egy_watt_b'])
        phase_c_values = absolute_subset['root.egy_watt'] - existing_phase
        reconstructed_power = existing_phase.abs() + phase_c_values.abs()
        df.loc[missing_phase_mask, 'power_watt_abs'] = reconstructed_power
        df.loc[missing_phase_mask, 'power_filled_from_ab_nan'] = True
    if save_path:
        df.loc[missing_phase_mask].to_csv(save_path, index=False)
        logger.log(
            logging.INFO if missing_phase_mask.any() else logging.DEBUG,
            f'Reconstructed absolute power for {missing_phase_mask.sum():,} rows with missing phase data. '
            f'Saved subset to: {display_log_path(save_path)}',
        )
    return df


def _log_series_summary(label: str, series: pd.Series) -> None:
    """Log a labelled `describe()` summary for one numeric series."""
    analysis_logger.debug('[%s] %s', 'clean', f'Summary for {label}:\n{series.describe()}\n')


def _calculate_absolute_power(df: pd.DataFrame, save_path: str) -> pd.DataFrame:
    """Derive phase C if needed and calculate the absolute total consumer power.

    The raw total power column is compared against the absolute sum of phases A,
    B, and C. Any mismatches are exported as a diagnostic side output, while the
    cleaned dataframe keeps the recalculated absolute total in `power_watt_abs`.
    """
    if 'root.egy_watt_c' not in df.columns:
        df['root.egy_watt_c'] = df['root.egy_watt'] - df['root.egy_watt_a'] - df['root.egy_watt_b']

    for column_name in ['root.egy_watt_a', 'root.egy_watt_b', 'root.egy_watt_c']:
        _log_series_summary(column_name, df[column_name])

    df['power_watt_abs'] = (
        df['root.egy_watt_a'].abs().fillna(0)
        + df['root.egy_watt_b'].abs().fillna(0)
        + df['root.egy_watt_c'].abs().fillna(0)
    )

    mismatch_mask = df['root.egy_watt'] != df['power_watt_abs']
    mismatched_rows = df[mismatch_mask]
    mismatched_rows.to_csv(save_path, index=False)
    logger.log(
        logging.INFO if len(mismatched_rows) else logging.DEBUG,
        f'Found {len(mismatched_rows):,} rows where the stored total power differed '
        f'from the recalculated absolute sum. '
        f'Kept these rows and exported the comparison to: {display_log_path(save_path)}',
    )

    return df


def _select_cleaned_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Reorder the cleaned dataframe to the expected canonical column layout."""
    df = df[
        [
            'time_utc',
            'time_local',
            'root.egy_watt',
            'power_watt_abs',
            'root.egy_watt_a',
            'root.egy_watt_b',
            'root.egy_watt_c',
        ]
    ]
    return df.sort_values('time_utc')


def _save_cleaned_df(df: pd.DataFrame, save_dir: str, main_name: str) -> None:
    """Save the cleaned raw dataset into the configured cleaning output folder."""
    data_dir = Path(save_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    save_file = data_dir / consumer_cleaned_filename(main_name)
    df.to_csv(save_file, index=False)
    logger.debug(f'Saved cleaned dataset to: {display_log_path(save_file)}')


def _build_largest_gaps(s: pd.Series, gap_s: pd.Series, nominal_step: float, top_n_big_gaps: int) -> pd.DataFrame:
    """Build the largest timestamp-gap diagnostic table."""
    prev_ts = s.shift(1)
    curr_ts = s
    largest_gaps = (
        pd.DataFrame(
            {
                'prev_ts': prev_ts.values[1:],
                'curr_ts': curr_ts.values[1:],
                'gap_seconds': gap_s.values,
            }
        )
        .sort_values('gap_seconds', ascending=False)
        .head(top_n_big_gaps)
        .reset_index(drop=True)
    )
    if not np.isnan(nominal_step) and nominal_step > 0:
        largest_gaps['approx_rows_skipped'] = (largest_gaps['gap_seconds'] / nominal_step).round().astype(int) - 1
    return largest_gaps


def _build_gap_summary(s: pd.Series, gap_s: pd.Series, nominal_step: float) -> pd.Series:
    """Build timestamp-gap summary statistics."""
    return pd.Series(
        {
            'n_rows': len(s),
            'n_gaps': len(gap_s),
            'min_gap_s': float(gap_s.min()),
            'p25_gap_s': float(gap_s.quantile(0.25)),
            'median_gap_s': float(gap_s.median()),
            'p75_gap_s': float(gap_s.quantile(0.75)),
            'max_gap_s': float(gap_s.max()),
            'mean_gap_s': float(gap_s.mean()),
            'std_gap_s': float(gap_s.std(ddof=1)),
            'nominal_step_s': float(nominal_step),
            'share_nominal': float((gap_s.round().astype(int) == nominal_step).mean()),
        }
    )


def _build_gap_histogram(gap_s: pd.Series, bins_seconds: tuple[int, ...]) -> pd.Series:
    """Build histogram counts for timestamp gaps."""
    bin_edges = np.unique(np.clip(np.array(bins_seconds, dtype=float), 1, None))
    return pd.cut(gap_s, bins=np.r_[0, bin_edges, np.inf]).value_counts().sort_index()


def _analyze_time_gaps(
    df: pd.DataFrame,
    ts_col: str = 'time_utc',
    top_n_big_gaps: int = 20,
    bins_seconds=(1, 2, 5, 10, 15, 20, 30, 60, 120, 300, 600, 1800, 3600),
) -> dict[str, Union[pd.Series, pd.DataFrame]]:
    """Summarise timestamp spacing and identify irregular gaps."""
    s = pd.Series(pd.to_datetime(df[ts_col], utc=True, errors='coerce').dropna().sort_values())
    if s.empty or len(s) < 2:
        raise ValueError('Not enough valid timestamps to analyze.')

    deltas = s.diff().dropna()
    gap_s = deltas.dt.total_seconds()

    per_gap_counts = gap_s.round().astype(int).value_counts().sort_index()
    common_steps = per_gap_counts.sort_values(ascending=False)
    nominal_step = common_steps.index[0] if not common_steps.empty else np.nan

    return {
        'summary': _build_gap_summary(s, gap_s, nominal_step),
        'common_steps': common_steps.head(10),
        'bin_counts': _build_gap_histogram(gap_s, bins_seconds),
        'big_gaps': _build_largest_gaps(s, gap_s, nominal_step, top_n_big_gaps),
        'per_gap_counts': per_gap_counts,
    }


def _summarise_time_gaps(df: pd.DataFrame) -> None:
    """Log a compact summary of the timestamp-gap diagnostics."""
    analysis_logger.debug('[%s] %s', 'time_gaps', 'Running time gap analysis')
    diagnostics = _analyze_time_gaps(df, ts_col='time_utc')
    analysis_logger.debug('[%s] %s', 'time_gaps', f'Summary statistics:\n{diagnostics["summary"]}')
    analysis_logger.debug('[%s] %s', 'time_gaps', f'Most common step sizes (seconds):\n{diagnostics["common_steps"]}')
    analysis_logger.debug('[%s] %s', 'time_gaps', f'Largest detected gaps:\n{diagnostics["big_gaps"].head(10)}')
    analysis_logger.debug('[%s] %s', 'time_gaps', f'Gap histogram:\n{diagnostics["bin_counts"]}')


def _run_cleaning_diagnostics(df: pd.DataFrame) -> None:
    """Run timestamp-gap diagnostics for the cleaned dataframe."""
    _summarise_time_gaps(df)


def clean_raw_ds(
    input_dir: str,
    save_dir: str = '',
    main_name: str = '',
    drop_ab_nans: bool = True,
) -> Optional[pd.DataFrame]:
    """Load, clean, diagnose, and save raw DS consumer data."""
    cleaning_columns = [
        'time',
        'root.egy_watt',
        'root.egy_watt_a',
        'root.egy_watt_b',
    ]

    logger.debug(f'Starting raw data load from: {display_log_path(input_dir)}')
    df = load_ds_directory(input_dir, cleaning_columns)
    if df is None:
        logger.debug(f'No source data found in: {display_log_path(input_dir)}. Skipping cleaning run.')
        return None
    if df.empty:
        logger.debug('No valid rows remained after applying the configured date range. Skipping cleaning run.')
        return None

    power_diff_path = Path(save_dir) / consumer_power_mismatch_filename(main_name)

    logger.debug('Preparing timestamps and cleaning raw phase data')
    df = _prepare_timestamps(df)
    df = _drop_or_export_missing_power_rows(
        df,
        save_dir=save_dir,
        device_key=main_name,
        drop_missing_phase_rows=drop_ab_nans,
    )
    df = _calculate_absolute_power(df, save_path=str(power_diff_path))

    if not drop_ab_nans:
        logger.debug('Missing phase rows are being retained and reconstructed where possible.')
        df = _update_power_for_missing_phase_rows(
            df,
            save_path=str(Path(save_dir) / consumer_reconstructed_phase_rows_filename(main_name)),
        )

    logger.debug('Finalising cleaned dataframe structure')
    df = _select_cleaned_columns(df)
    _run_cleaning_diagnostics(df)
    _save_cleaned_df(df, save_dir=save_dir, main_name=main_name)
    return df
