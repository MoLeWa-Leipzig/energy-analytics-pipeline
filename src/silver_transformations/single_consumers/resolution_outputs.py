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

"""Transform cleaned single-consumer power data into silver time series."""

import logging
from pathlib import Path
from typing import Optional

import pandas as pd

from src.pipeline_logging import display_log_path
from src.quality_metrics import reporting_start
from src.silver_transformations.single_consumers.io import load_emonio_data

logger = logging.getLogger('energy_pipeline.devices.transform')
analysis_logger = logging.getLogger('energy_pipeline.devices.analysis')


def _ensure_utc_index(df: pd.DataFrame, time_col: str = 'time_utc') -> pd.DataFrame:
    """Return a copy indexed by UTC timestamps."""
    out = df.copy()
    if time_col in out.columns:
        out.index = pd.to_datetime(out[time_col], utc=True)
    else:
        out.index = pd.to_datetime(out.index, utc=True)
    return out


def _restore_time_columns(df: pd.DataFrame, tz_local: str) -> pd.DataFrame:
    """Return a copy with timestamp columns rebuilt from the UTC index."""
    out = df.copy()
    out['time_utc'] = out.index
    if 'time_local' in out.columns:
        out['time_local'] = out['time_utc'].dt.tz_convert(tz_local)
    return out


def _log_aggregate_nan_stats(label: str, series: pd.Series, step_minutes: int) -> None:
    """Log NaN density statistics for an aggregated power series."""
    total_rows = len(series)
    if total_rows == 0:
        analysis_logger.debug('[%s] %s', label, 'No rows available for NaN statistics.')
        return

    number_nans = int(series.isna().sum())
    percent = round(number_nans / total_rows * 100, 2)
    minutes_per_day = (number_nans / total_rows) * 1440
    analysis_logger.debug(
        '[%s] %s',
        label,
        f'Found {number_nans} NaN rows out of {total_rows} aggregated {step_minutes}-minute rows '
        f'({percent}%), equivalent to about {minutes_per_day:.2f} missing minutes per day.',
    )


def _build_outage_windows(time_index: pd.Series, gaps: pd.Series, big_gap_cutoff: int) -> list[dict]:
    """Build outage windows from timestamp gaps above the cutoff."""
    outages = []
    for position in range(1, len(time_index)):
        gap_seconds = gaps.iloc[position]
        if gap_seconds >= big_gap_cutoff:
            outages.append(
                {
                    'start': time_index.iloc[position - 1],
                    'end': time_index.iloc[position],
                    'gap_s': float(gap_seconds),
                }
            )
    return outages


def _log_outage_detection_settings(fill_threshold_s: int, factor: int, min_window_s: int, big_gap_cutoff: int) -> None:
    """Log the cutoff settings used for outage detection."""
    analysis_logger.debug(
        '[%s] %s',
        'outages',
        f'Using fill_threshold_s={fill_threshold_s}s, factor={factor}, '
        f'min_window_s={min_window_s}s -> outage cutoff={big_gap_cutoff}s.',
    )


def _log_outage_windows(outages: list[dict]) -> None:
    """Log detected outage windows."""
    if not outages:
        analysis_logger.debug('[%s] %s', 'outages', 'No outage windows detected with the current threshold settings.')
        return

    analysis_logger.debug('[%s] %s', 'outages', f'Detected {len(outages)} outage window(s). Showing up to the first 5:')
    for row in outages[:5]:
        duration_min = row['gap_s'] / 60.0
        analysis_logger.debug(
            '[%s] %s', 'outages', f'{row["start"]} -> {row["end"]} | {row["gap_s"]:.0f}s (~{duration_min:.1f} min)'
        )

    biggest = max(outages, key=lambda row: row['gap_s'])
    analysis_logger.debug(
        '[%s] %s',
        'outages',
        f'Largest outage: {biggest["gap_s"]:.0f}s (~{biggest["gap_s"] / 3600:.2f} h) '
        f'from {biggest["start"]} to {biggest["end"]}',
    )


def compute_outage_windows(
    timestamps: pd.Series,
    *,
    fill_threshold_s: int,
    min_window_s: int = 600,
    factor: int = 5,
) -> list[dict]:
    """Detect large outage windows from unusually large timestamp gaps.

    The input timestamps are converted to UTC, sorted, and compared pairwise. A gap
    is reported as an outage when its duration is at least the larger of
    `factor * fill_threshold_s` and `min_window_s`.

    Returns a list of dictionaries with the timestamp before the gap (`start`), the
    timestamp after the gap (`end`), and the gap duration in seconds (`gap_s`). The
    function only reports outage metadata; it does not mask or modify any data.
    """
    logger.debug('Detecting large outage windows from timestamp gaps')

    if timestamps.empty:
        logger.debug('No timestamps provided.')
        return []

    time_index = pd.to_datetime(timestamps, utc=True).sort_values().reset_index(drop=True)
    gaps = time_index.diff().dt.total_seconds().fillna(0)
    big_gap_cutoff = max(factor * fill_threshold_s, min_window_s)
    outages = _build_outage_windows(time_index, gaps, big_gap_cutoff)

    _log_outage_detection_settings(fill_threshold_s, factor, min_window_s, big_gap_cutoff)
    _log_outage_windows(outages)
    return outages


def resample_to_30s(df: pd.DataFrame, tz_local: str = 'Europe/Berlin') -> pd.DataFrame:
    """Resample cleaned readings to a regular right-labelled 30-second UTC grid.

    The function keeps the transformation-relevant columns, coerces `power_w` to a
    numeric dtype when present, averages duplicate readings within the same
    right-closed 30-second bucket, and reindexes to a complete 30-second range. Newly
    introduced gaps remain as NaN and can be handled by later outage masking or
    interpolation steps.
    """
    logger.debug('Resampling cleaned data to a uniform 30-second grid')

    if df.empty:
        logger.debug('Input dataframe is empty.')
        return df

    out = _ensure_utc_index(df)

    cols = []
    if 'power_w' in out.columns:
        out['power_w'] = pd.to_numeric(out['power_w'], errors='coerce')
        cols.append('power_w')

    out = out[cols] if cols else pd.DataFrame(index=out.index)
    resampled = out.resample('30s', label='right', closed='right').mean()
    start = resampled.index.min().floor('30s')
    end = resampled.index.max().ceil('30s')
    full_idx = pd.date_range(start, end, freq='30s', tz='UTC')
    resampled = resampled.reindex(full_idx)
    resampled['time_utc'] = resampled.index
    resampled['time_local'] = resampled['time_utc'].dt.tz_convert(tz_local)

    logger.debug(f'Built {len(resampled)} rows on a 30-second grid from {start} to {end}.')
    return resampled


def mask_outages(df_30s: pd.DataFrame, outages: list[dict]) -> pd.DataFrame:
    """Set `power_w` to missing inside detected outage windows.

    Each outage dictionary contains the last observation before a gap (`start`)
    and the first observation after it (`end`). Both are mapped to their existing
    right-labelled 30-second buckets. Only buckets strictly between them are
    masked, preserving observed boundary values even for fractional timestamps.
    Only `power_w` is modified; time columns and derived energy are unchanged.
    """
    logger.debug('Masking detected outage windows on the 30-second grid')

    if df_30s.empty:
        logger.debug('Input dataframe is empty.')
        return df_30s

    out = df_30s.copy()
    if 'power_w' not in out.columns:
        logger.debug("Column 'power_w' is missing; no outage masking can be applied.")
        return out

    masked_steps = 0
    for outage in outages or []:
        start = pd.to_datetime(outage['start'], utc=True).ceil('30s')
        end = pd.to_datetime(outage['end'], utc=True).ceil('30s')
        selected = (out.index > start) & (out.index < end)
        count = int(selected.sum())
        if count:
            out.loc[selected, 'power_w'] = pd.NA
            masked_steps += count

    logger.debug(f'Masked {masked_steps} 30-second rows across {len(outages or [])} outage window(s).')
    return out


def interpolate_short_gaps(df: pd.DataFrame, *, fill_threshold_s: int) -> pd.DataFrame:
    """Interpolate short internal `power_w` gaps on the 30-second grid.

    `fill_threshold_s` is converted into a maximum number of consecutive 30-second
    missing rows that may be filled as one whole gap. Longer runs remain entirely
    missing. Interpolation is time-based and limited to gaps between known values
    (`limit_area='inside'`), so leading and trailing NaN runs remain missing. The
    function returns a copy of the input dataframe.
    """
    logger.debug('Interpolating short gaps on the 30-second grid')

    if df.empty:
        logger.debug('Input dataframe is empty.')
        return df

    out = df.copy()
    if 'power_w' not in out.columns:
        logger.debug("Column 'power_w' is missing; no interpolation can be applied.")
        return out

    step_s = 30
    limit = int(fill_threshold_s // step_s)
    if limit <= 0:
        logger.debug(
            f'Interpolation threshold {fill_threshold_s}s results in limit=0 at 30-second resolution. '
            'No interpolation performed.'
        )
        return out

    power = out['power_w'].astype('float64')
    missing = power.isna()
    gap_groups = missing.ne(missing.shift()).cumsum()
    gap_lengths = missing.groupby(gap_groups).transform('sum')
    eligible = missing & gap_lengths.le(limit)

    before_nans = int(missing.sum())
    interpolated = power.interpolate(method='time', limit_area='inside')
    out['power_w'] = power.where(~eligible, interpolated)
    after_nans = int(out['power_w'].isna().sum())
    filled = before_nans - after_nans
    logger.debug(f'Filled {filled} short-gap rows using a limit of {limit} step(s) at 30-second resolution.')
    return out


def compute_wh_per_step(df_30s: pd.DataFrame, step_seconds: int = 30) -> pd.DataFrame:
    """Derive per-step energy in Wh from `power_w`.

    Energy is computed as `power_w * step_seconds / 3600`. Missing power values
    remain missing in `energy_wh`. If `power_w` is unavailable, the function creates
    an empty `energy_wh` column filled with missing values.
    """
    logger.debug('Deriving per-step energy values')

    if df_30s.empty:
        logger.debug('Input dataframe is empty.')
        return df_30s

    out = df_30s.copy()
    if 'power_w' not in out.columns:
        logger.debug("Column 'power_w' is missing; energy cannot be derived.")
        out['energy_wh'] = pd.NA
        return out

    factor = float(step_seconds) / 3600.0
    out['energy_wh'] = out['power_w'] * factor
    nonnull = int(out['energy_wh'].notna().sum())
    logger.debug(f'Computed `energy_wh` for {nonnull} row(s) using a {step_seconds}-second step size.')
    return out


def aggregate_to_5min(df_30s: pd.DataFrame, tz_local: str = 'Europe/Berlin') -> pd.DataFrame:
    """Aggregate 30-second power and energy data into 5-minute bins.

    The aggregation uses right-labelled, right-closed 5-minute intervals. `power_w`
    is averaged across available 30-second rows, while `energy_wh` is summed.
    Missing source readings are tracked via `missing_minutes` and
    `has_incomplete_input`. Days with more than 180 missing minutes are marked as
    `is_low_coverage_day`.
    """
    logger.debug('Aggregating 30-second data to 5-minute bins')

    if df_30s.empty:
        logger.debug('Input dataframe is empty.')
        return df_30s

    out = _ensure_utc_index(df_30s)
    expected = int(pd.Timedelta('5min') / pd.Timedelta('30s'))
    valid_counts = out['power_w'].notna().resample('5min', label='right', closed='right').sum()
    agg = pd.DataFrame(index=valid_counts.index)

    agg['missing_minutes'] = (expected - valid_counts) / 2
    agg['has_incomplete_input'] = valid_counts < expected
    agg['power_w'] = out['power_w'].resample('5min', label='right', closed='right').mean()
    agg['energy_wh'] = out['energy_wh'].resample('5min', label='right', closed='right').sum(min_count=1)
    agg['time_utc'] = agg.index
    agg['time_local'] = agg.index.tz_convert(tz_local)

    logger.debug(f'Built {len(agg)} 5-minute rows from {agg.index.min()} to {agg.index.max()}.')
    _log_aggregate_nan_stats('agg_5min', agg['power_w'], step_minutes=5)

    agg['date'] = reporting_start(agg['time_local'], 5).dt.date
    missing_minutes_per_day = agg.groupby('date')['missing_minutes'].sum()
    low_coverage_dates = missing_minutes_per_day[missing_minutes_per_day > 180].index
    agg['is_low_coverage_day'] = agg['date'].isin(low_coverage_dates)
    agg = agg.drop(columns=['date'])

    return agg.reset_index(drop=True)


def aggregate_to_15min(df_5min: pd.DataFrame, tz_local: str = 'Europe/Berlin') -> pd.DataFrame:
    """Aggregate 5-minute data into right-closed 15-minute bins.

    `power_w` is averaged and `energy_wh` is summed across the available 5-minute
    rows. Fewer than three contributing rows marks a quarter incomplete, including
    partial dataset edges. Existing incomplete-input and low-coverage-day flags
    are also propagated with `any()`; observed power and energy are retained.
    """
    logger.debug('Aggregating 5-minute data to 15-minute bins')

    if df_5min.empty:
        logger.debug('Input dataframe is empty.')
        return df_5min

    out = _ensure_utc_index(df_5min)
    grouped = out.resample('15min', label='right', closed='right')
    agg = pd.DataFrame(index=grouped.mean().index)
    agg['power_w'] = grouped['power_w'].mean()
    agg['energy_wh'] = grouped['energy_wh'].sum(min_count=1)
    agg['has_incomplete_input'] = grouped['has_incomplete_input'].any() | grouped.size().lt(3)
    agg['is_low_coverage_day'] = grouped['is_low_coverage_day'].any()
    agg['time_utc'] = agg.index
    agg['time_local'] = agg.index.tz_convert(tz_local)

    logger.debug(f'Built {len(agg)} 15-minute rows from {agg.index.min()} to {agg.index.max()}.')
    _log_aggregate_nan_stats('agg_15min', agg['power_w'], step_minutes=15)

    flagged_count = int(agg['has_incomplete_input'].sum())
    total_rows = len(agg)
    if total_rows > 0:
        percent = round(flagged_count / total_rows * 100, 2)
        minutes_per_day = (flagged_count / total_rows) * 1440
        analysis_logger.debug(
            '[%s] %s',
            'agg_15min',
            f'Found {flagged_count} 15-minute rows with `has_incomplete_input=True` out of {total_rows} rows '
            f'({percent}%), equivalent to about {minutes_per_day:.2f} affected minutes per day.',
        )

    return agg


def _incomplete_input_flag_column(df: pd.DataFrame) -> Optional[str]:
    """Return the incomplete-input flag column name when present."""
    return 'has_incomplete_input' if 'has_incomplete_input' in df.columns else None


def _incomplete_input_flags(df: pd.DataFrame, flag_col: Optional[str]) -> pd.Series:
    """Return incomplete-input flags, or false when the column is absent."""
    if flag_col:
        return df[flag_col]
    return pd.Series(False, index=df.index)


def _log_power_update_samples(prefix: str, df: pd.DataFrame, update_mask: pd.Series, label: str) -> None:
    """Log up to five updated timestamp samples."""
    sample_updates = df.index[update_mask][:5]
    if len(sample_updates) == 0:
        return

    analysis_logger.debug('[%s] %s', prefix, label)
    for ts in sample_updates:
        power_w = df.at[ts, 'power_w']
        energy_wh = df.at[ts, 'energy_wh'] if 'energy_wh' in df.columns else None
        analysis_logger.debug('[%s] %s', prefix, f'{ts} -> power_w={power_w}, energy_wh={energy_wh}')


def _filter_emonio_to_range(emonio: pd.DataFrame, target_index: pd.Index) -> pd.DataFrame:
    """Limit Emonio rows to the timestamp range of the target dataframe."""
    emonio = _ensure_utc_index(emonio)
    tmin, tmax = target_index.min(), target_index.max()
    return emonio.loc[(emonio.index >= tmin) & (emonio.index <= tmax)]


def _build_15min_backfill_candidates(out: pd.DataFrame, flag_col: Optional[str]) -> tuple[pd.Series, pd.Series]:
    """Return candidate and quality-flag masks for 15-minute backfilling."""
    is_zero_or_nan = out['power_w'].isna() | (out['power_w'] == 0)
    has_flag = _incomplete_input_flags(out, flag_col)
    return is_zero_or_nan | has_flag, has_flag


def _log_15min_backfill_candidates(out: pd.DataFrame, candidates_mask: pd.Series, has_flag: pd.Series) -> None:
    """Log candidate counts for 15-minute Emonio backfilling."""
    n_total = len(out)
    n_candidates = int(candidates_mask.sum())
    n_zero = int((out['power_w'] == 0).sum())
    n_nan = int(out['power_w'].isna().sum())
    n_flag = int(has_flag.sum())
    analysis_logger.debug(
        '[%s] %s',
        'emonio_fill',
        f'Identified {n_candidates} candidate row(s) out of {n_total} '
        f'(power_w==0: {n_zero}, power_w NaN: {n_nan}, has_incomplete_input: {n_flag}).',
    )


def _select_emonio_fill_columns(emonio: pd.DataFrame) -> pd.DataFrame:
    """Select and rename Emonio columns used for 15-minute backfilling."""
    return emonio[[column for column in ['power_w', 'energy_wh'] if column in emonio.columns]].rename(
        columns={'power_w': 'power_w_emonio', 'energy_wh': 'energy_wh_emonio'}
    )


def _apply_emonio_backfill(
    out: pd.DataFrame,
    joined: pd.DataFrame,
    update_mask: pd.Series,
    flag_col: Optional[str],
) -> pd.DataFrame:
    """Apply exact Emonio matches to candidate 15-minute rows."""
    out.loc[update_mask, 'power_w'] = joined.loc[update_mask, 'power_w_emonio'].values
    if 'energy_wh' in out.columns:
        out.loc[update_mask, 'energy_wh'] = joined.loc[update_mask, 'energy_wh_emonio'].values
    else:
        out['energy_wh'] = pd.NA
        out.loc[update_mask, 'energy_wh'] = joined.loc[update_mask, 'energy_wh_emonio'].values

    if flag_col:
        out.loc[update_mask, flag_col] = False
    # Keep exact logger-replacement provenance in memory, without changing CSV columns.
    out.attrs['emonio_filled_timestamps'] = tuple(out.index[update_mask])
    return out


def _log_15min_backfill_summary(
    out: pd.DataFrame,
    flag_col: Optional[str],
    before_nan: int,
    before_zero: int,
    before_flag: int,
) -> None:
    """Log before-and-after quality counts for 15-minute backfilling."""
    after_nan = int(out['power_w'].isna().sum()) if 'power_w' in out.columns else 0
    after_zero = int((out['power_w'] == 0).sum()) if 'power_w' in out.columns else 0
    after_flag = int(out[flag_col].sum()) if flag_col else 0

    analysis_logger.debug(
        '[%s] %s',
        'emonio_fill',
        f'Backfill summary: NaN {before_nan} -> {after_nan} (change {before_nan - after_nan}), '
        f'Zero {before_zero} -> {after_zero} (change {before_zero - after_zero}), '
        f'has_incomplete_input {before_flag} -> {after_flag} (change {before_flag - after_flag}).',
    )


def _join_emonio_backfill_values(
    out: pd.DataFrame,
    emonio: pd.DataFrame,
    candidates_mask: pd.Series,
) -> tuple[pd.DataFrame, pd.Series]:
    """Join Emonio fill values and return the update mask."""
    emonio_small = _select_emonio_fill_columns(emonio)
    joined = out.join(emonio_small, how='left')
    emonio_available = joined['power_w_emonio'].notna()
    update_mask = candidates_mask & emonio_available

    logger.info(
        f'Found {int(emonio_available.sum())} exact Emonio matches in range. Updated {int(update_mask.sum())} row(s).'
    )
    return joined, update_mask


def backfill_15min_with_emonio(
    df_15min: pd.DataFrame,
    emonio_dir: str,
    emonio_cleaned_output_path: Optional[str] = None,
    tz_local: str = 'Europe/Berlin',
) -> pd.DataFrame:
    """Backfill poor-quality 15-minute rows from exact Emonio logger timestamps.

    Candidate rows are those where `power_w` is missing, `power_w` is zero, or
    `has_incomplete_input` is true. The function loads Emonio logger data, joins it by
    exact UTC timestamp, and replaces candidate rows only when a matching Emonio
    value is available. Updated rows have their `has_incomplete_input` flag cleared.
    """
    logger.debug('Backfilling 15-minute data from Emonio logger files')

    if df_15min is None or df_15min.empty:
        logger.debug('Input 15-minute dataframe is empty; nothing to backfill.')
        return df_15min

    emonio = load_emonio_data(
        emonio_dir,
        tz_local=tz_local,
        cleaned_output_path=Path(emonio_cleaned_output_path) if emonio_cleaned_output_path else None,
    )
    out = _ensure_utc_index(df_15min)
    out.attrs['emonio_filled_timestamps'] = ()

    before_nan = int(out['power_w'].isna().sum()) if 'power_w' in out.columns else 0
    before_zero = int((out['power_w'] == 0).sum()) if 'power_w' in out.columns else 0
    has_flag_col = _incomplete_input_flag_column(out)
    before_flag = int(out[has_flag_col].sum()) if has_flag_col else 0

    if emonio is None or emonio.empty:
        logger.debug(
            f'No Emonio data found in: {display_log_path(emonio_dir)}. Returning the original 15-minute dataframe.'
        )
        return _restore_time_columns(out, tz_local).reset_index(drop=True)

    emonio = _filter_emonio_to_range(emonio, out.index)
    candidates_mask, has_flag = _build_15min_backfill_candidates(out, has_flag_col)
    _log_15min_backfill_candidates(out, candidates_mask, has_flag)

    if int(candidates_mask.sum()) == 0:
        logger.debug('No candidate rows require backfilling. Returning the original dataframe.')
        return _restore_time_columns(out, tz_local).reset_index(drop=True)

    joined, update_mask = _join_emonio_backfill_values(out, emonio, candidates_mask)
    if int(update_mask.sum()) > 0:
        out = _apply_emonio_backfill(out, joined, update_mask, has_flag_col)
        _log_power_update_samples('emonio_fill', out, update_mask, 'Sample of updated timestamps (UTC, first 5):')

    _log_15min_backfill_summary(out, has_flag_col, before_nan, before_zero, before_flag)
    return _restore_time_columns(out, tz_local).reset_index(drop=True)


def _filter_15min_to_5min_range(out_15min: pd.DataFrame, out_5min: pd.DataFrame) -> pd.DataFrame:
    """Limit 15-minute rows to the 5-minute dataframe range."""
    tmin, tmax = out_5min.index.min(), out_5min.index.max()
    return out_15min.loc[(out_15min.index >= tmin) & (out_15min.index <= tmax)]


def _select_complete_15min_rows(out_15min: pd.DataFrame) -> pd.DataFrame:
    """Return 15-minute rows with power and no incomplete-input flag."""
    flag_col = _incomplete_input_flag_column(out_15min)
    good_mask = out_15min['power_w'].notna()
    if flag_col:
        good_mask &= ~out_15min[flag_col]
    return out_15min[good_mask]


def _energy_wh_per_5min(power_w_15: float, energy_wh_15: float) -> float:
    """Convert one 15-minute energy or power value into a 5-minute fill value."""
    if pd.notna(energy_wh_15):
        return energy_wh_15 / 3.0
    return power_w_15 * (5.0 / 60.0)


def _build_5min_fill_dataframe(good_15min: pd.DataFrame) -> Optional[pd.DataFrame]:
    """Expand usable 15-minute rows into matching right-labelled 5-minute fills."""
    records = []
    for ts_15min, row in good_15min.iterrows():
        power_w_15 = row.get('power_w')
        energy_wh_15 = row.get('energy_wh')
        if pd.isna(power_w_15):
            continue

        energy_wh_5 = _energy_wh_per_5min(power_w_15, energy_wh_15)
        for offset_min in (-10, -5, 0):
            ts_5min = ts_15min + pd.Timedelta(minutes=offset_min)
            records.append((ts_5min, power_w_15, energy_wh_5))

    if not records:
        return None

    fill_index, fill_power, fill_energy = zip(*records)
    return pd.DataFrame(
        {'power_w_fill': fill_power, 'energy_wh_fill': fill_energy},
        index=pd.to_datetime(fill_index, utc=True),
    ).sort_index()


def _build_5min_fill_candidates(out_5min: pd.DataFrame, flag_col: Optional[str]) -> tuple[pd.Series, pd.Series]:
    """Return candidate and quality-flag masks for 5-minute propagation."""
    is_nan = out_5min['power_w'].isna()
    has_flag = _incomplete_input_flags(out_5min, flag_col)
    return is_nan | has_flag, has_flag


def _log_5min_fill_candidates(out_5min: pd.DataFrame, candidates_mask: pd.Series, has_flag: pd.Series) -> None:
    """Log candidate counts for 5-minute fill propagation."""
    n_total_5 = len(out_5min)
    n_candidates_5 = int(candidates_mask.sum())
    n_nan_5 = int(out_5min['power_w'].isna().sum())
    n_flag_5 = int(has_flag.sum())
    analysis_logger.debug(
        '[%s] %s',
        '15min_to_5min',
        f'Identified {n_candidates_5} candidate 5-minute row(s) out of {n_total_5} '
        f'(power_w NaN: {n_nan_5}, has_incomplete_input: {n_flag_5}).',
    )


def _apply_5min_fill(
    out_5min: pd.DataFrame,
    joined: pd.DataFrame,
    update_mask: pd.Series,
    flag_col: Optional[str],
) -> pd.DataFrame:
    """Apply propagated 15-minute fill values to candidate 5-minute rows."""
    out_5min.loc[update_mask, 'power_w'] = joined.loc[update_mask, 'power_w_fill'].values
    if 'energy_wh' in out_5min.columns:
        out_5min.loc[update_mask, 'energy_wh'] = joined.loc[update_mask, 'energy_wh_fill'].values
    else:
        out_5min['energy_wh'] = pd.NA
        out_5min.loc[update_mask, 'energy_wh'] = joined.loc[update_mask, 'energy_wh_fill'].values

    if flag_col:
        out_5min.loc[update_mask, flag_col] = False
    return out_5min


def _log_5min_fill_summary(
    out_5min: pd.DataFrame,
    flag_col: Optional[str],
    before_nan_5: int,
    before_flag_5: int,
) -> None:
    """Log before-and-after quality counts for 5-minute propagation."""
    after_nan_5 = int(out_5min['power_w'].isna().sum())
    after_flag_5 = int(out_5min[flag_col].sum()) if flag_col else 0
    analysis_logger.debug(
        '[%s] %s',
        '15min_to_5min',
        f'Propagation summary: NaN {before_nan_5} -> {after_nan_5} (change {before_nan_5 - after_nan_5}), '
        f'has_incomplete_input {before_flag_5} -> {after_flag_5} (change {before_flag_5 - after_flag_5}).',
    )


def _prepare_5min_fill_values(out_15min: pd.DataFrame, out_5min: pd.DataFrame) -> Optional[pd.DataFrame]:
    """Build 5-minute fill values from overlapping usable 15-minute rows."""
    out_15min = _filter_15min_to_5min_range(out_15min, out_5min)
    if out_15min.empty:
        logger.debug('No overlapping 15-minute data found. Returning the original 5-minute dataframe.')
        return None

    good_15min = _select_complete_15min_rows(out_15min)
    # Propagation consumes provenance separately; do not copy it into every expanded row.
    good_15min.attrs.clear()
    if good_15min.empty:
        logger.debug('No usable 15-minute rows remain after filtering. Returning the original 5-minute dataframe.')
        return None

    fill_df = _build_5min_fill_dataframe(good_15min)
    if fill_df is None:
        logger.debug('No 5-minute fill records could be derived. Returning the original dataframe.')
    return fill_df


def _apply_available_5min_fills(
    out_5min: pd.DataFrame, fill_df: pd.DataFrame, emonio_filled_timestamps: tuple = ()
) -> pd.DataFrame:
    """Apply available propagated fill values to candidate 5-minute rows."""
    has_flag_col_5 = _incomplete_input_flag_column(out_5min)
    candidates_mask_5, has_flag_5 = _build_5min_fill_candidates(out_5min, has_flag_col_5)
    # An accepted logger quarter replaces all three slots, including good primary readings.
    candidates_mask_5 |= out_5min.index.ceil('15min').isin(emonio_filled_timestamps)
    _log_5min_fill_candidates(out_5min, candidates_mask_5, has_flag_5)

    if int(candidates_mask_5.sum()) == 0:
        logger.debug('No candidate rows require propagation. Returning the original dataframe.')
        return out_5min

    joined = out_5min.join(fill_df, how='left')
    fill_available = joined['power_w_fill'].notna()
    update_mask = candidates_mask_5 & fill_available

    logger.info(
        f'Derived fill values for {int(fill_available.sum())} 5-minute row(s). Updated {int(update_mask.sum())} row(s).'
    )

    if int(update_mask.sum()) == 0:
        logger.debug('No 5-minute rows were updated from propagated 15-minute values.')
        return out_5min

    before_nan_5 = int(out_5min['power_w'].isna().sum())
    before_flag_5 = int(has_flag_5.sum())
    out_5min = _apply_5min_fill(out_5min, joined, update_mask, has_flag_col_5)
    _log_power_update_samples(
        '15min_to_5min',
        out_5min,
        update_mask,
        'Sample of updated 5-minute timestamps (UTC, first 5):',
    )
    _log_5min_fill_summary(out_5min, has_flag_col_5, before_nan_5, before_flag_5)
    return out_5min


def propagate_15min_fill_to_5min(
    df_5min: pd.DataFrame,
    df_15min_filled: pd.DataFrame,
    tz_local: str = 'Europe/Berlin',
) -> pd.DataFrame:
    """Propagate usable filled 15-minute values back to matching 5-minute rows.

    Each valid 15-minute row is expanded to the three right-labelled 5-minute
    timestamps that make up the interval: `T-10min`, `T-5min`, and `T`. Candidate
    5-minute rows are rows with missing power or an active `has_incomplete_input` flag.
    Propagated energy is split evenly across the three 5-minute rows when available,
    otherwise it is derived from the 15-minute power value. Quarters actually
    replaced by `backfill_15min_with_emonio` replace all three existing slots with
    the logger average. Other quarters retain selective missing/flagged-row fills.
    Logger replacement timestamps are carried in dataframe attrs within the
    pipeline; they do not add columns to persisted files.
    """
    logger.debug('Propagating filled 15-minute values back to 5-minute data')

    if df_5min is None or df_5min.empty:
        logger.debug('Input 5-minute dataframe is empty; nothing to update.')
        return df_5min

    if df_15min_filled is None or df_15min_filled.empty:
        logger.debug('Input filled 15-minute dataframe is empty; nothing to propagate.')
        return df_5min

    out_5min = _ensure_utc_index(df_5min)
    out_15min = _ensure_utc_index(df_15min_filled)

    fill_df = _prepare_5min_fill_values(out_15min, out_5min)
    if fill_df is None:
        return out_5min.reset_index(drop=True)

    out_5min = _apply_available_5min_fills(out_5min, fill_df, out_15min.attrs.get('emonio_filled_timestamps', ()))
    out_5min = _restore_time_columns(out_5min, tz_local)
    return out_5min.reset_index(drop=True)
