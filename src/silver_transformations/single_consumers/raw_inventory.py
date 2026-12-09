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

"""Build raw-data inventory outputs for single-consumer DS sources."""

import logging
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from src.pipeline_logging import display_log_path
from src.silver_transformations.single_consumers.config import RAW_INVENTORY_START_DATE
from src.silver_transformations.single_consumers.io import list_csv_files, log_date_filter_counts

logger = logging.getLogger('energy_pipeline.devices.inventory')

# DS columns retained for raw inventory and diagnostics.
RAW_INVENTORY_COLUMNS = [
    'time',
    'root.egy_kwh',
    'root.egy_kwh_in',
    'root.egy_kwh_out',
    'root.egy_watt',
    'root.egy_watt_a',
    'root.egy_watt_b',
    'root.egy_watt_c',
    'root.egy_kwh_a',
    'root.egy_kwh_b',
    'root.egy_kwh_c',
]

RAW_READ_KWARGS = dict(
    sep=',',
    header=0,
    low_memory=False,
    encoding='utf-8',
)


def _load_minimal_columns(file_path: Path, min_cols: Optional[list[str]] = None) -> pd.DataFrame:
    """Load an inventory column subset from one raw source file."""
    min_cols = min_cols or RAW_INVENTORY_COLUMNS

    logger.debug(f'Reading source file: {file_path.name}')
    header = pd.read_csv(file_path, nrows=1, **RAW_READ_KWARGS)
    present_columns = [column for column in min_cols if column in header.columns]
    if not present_columns:
        raise RuntimeError(f'No expected columns found in {file_path}. Present (first 10): {list(header.columns)[:10]}')

    df = pd.read_csv(file_path, usecols=present_columns, **RAW_READ_KWARGS)
    df['source_file'] = file_path.name
    df['time'] = pd.to_datetime(df['time'], utc=True, errors='coerce')
    df = df.sort_values('time')

    start = pd.Timestamp(RAW_INVENTORY_START_DATE)
    cut = df[df['time'] >= start].copy()
    log_date_filter_counts(logger, file_path.name, df['time'], len(cut))

    selected_columns = [column for column in cut.columns if column != 'source_file']
    return cut.dropna(how='all', subset=selected_columns)


# Reliability helpers and metrics.


def _series_or_na(df: pd.DataFrame, name: str) -> pd.Series:
    """Return a column if present, otherwise an all-NA series with matching length."""
    if name in df.columns:
        return df[name]
    return pd.Series([pd.NA] * len(df), index=df.index)


def _non_null_count(series: pd.Series) -> int:
    """Count non-null values in a series."""
    return int(series.notna().sum()) if series is not None else 0


def _first_valid_row(series: pd.Series) -> Optional[int]:
    """Return the original zero-based CSV row index of the first retained non-null total."""
    if series is None:
        return None
    idx = series.first_valid_index()
    if idx is None:
        return None
    try:
        return int(idx)
    except Exception:
        mask = series.notna().to_numpy()
        return int(mask.argmax()) if mask.any() else None


def _zero_series(series: pd.Series) -> pd.Series:
    """Mark observed numeric zeros; missing or unparseable values are not zeros."""
    numeric_series = pd.to_numeric(series, errors='coerce')
    return numeric_series.eq(0).fillna(False)


def _nonzero_series(series: pd.Series) -> pd.Series:
    """Return a boolean series marking non-zero values while treating NaN as zero."""
    numeric_series = pd.to_numeric(series, errors='coerce')
    return numeric_series.fillna(0) != 0


def _triplet_presence(a: pd.Series, b: pd.Series, c: pd.Series) -> pd.Series:
    """Return a mask where all three phase columns are present."""
    return a.notna() & b.notna() & c.notna()


def _triplet_any_nonzero(a: pd.Series, b: pd.Series, c: pd.Series) -> pd.Series:
    """Return a mask where any of the three phase columns is non-zero."""
    return _nonzero_series(a) | _nonzero_series(b) | _nonzero_series(c)


def _total_presence_metrics(total_watt: pd.Series, total_kwh: pd.Series, n_rows: int) -> dict[str, Any]:
    """Build total watt and kWh completeness metrics."""
    total_watt_non_null = _non_null_count(total_watt)
    total_kwh_non_null = _non_null_count(total_kwh)
    return {
        'total_watt_non_null': total_watt_non_null,
        'total_watt_ratio': round(total_watt_non_null / n_rows, 6) if n_rows else 0.0,
        'total_watt_first_valid_row': _first_valid_row(total_watt),
        'total_kwh_non_null': total_kwh_non_null,
        'total_kwh_ratio': round(total_kwh_non_null / n_rows, 6) if n_rows else 0.0,
        'total_kwh_first_valid_row': _first_valid_row(total_kwh),
    }


def _phase_presence_metrics(
    watt_a: pd.Series,
    watt_b: pd.Series,
    watt_c: pd.Series,
    kwh_a: pd.Series,
    kwh_b: pd.Series,
    kwh_c: pd.Series,
    n_rows: int,
) -> tuple[dict[str, Any], pd.Series, pd.Series]:
    """Build phase completeness metrics and return phase triplet masks."""
    phase_watt_triplet_mask = _triplet_presence(watt_a, watt_b, watt_c)
    phase_kwh_triplet_mask = _triplet_presence(kwh_a, kwh_b, kwh_c)

    phase_watt_triplet_rows = int(phase_watt_triplet_mask.sum())
    phase_kwh_triplet_rows = int(phase_kwh_triplet_mask.sum())
    phase_triplet_any_rows = int((phase_watt_triplet_mask | phase_kwh_triplet_mask).sum())

    any_phase_watt_present = watt_a.notna() | watt_b.notna() | watt_c.notna()
    partial_phase_watt_rows = int((any_phase_watt_present & ~phase_watt_triplet_mask).sum())

    any_phase_kwh_present = kwh_a.notna() | kwh_b.notna() | kwh_c.notna()
    partial_phase_kwh_rows = int((any_phase_kwh_present & ~phase_kwh_triplet_mask).sum())

    metrics = {
        'phase_watt_triplet_rows': phase_watt_triplet_rows,
        'phase_watt_triplet_ratio': round(phase_watt_triplet_rows / n_rows, 6) if n_rows else 0.0,
        'phase_kwh_triplet_rows': phase_kwh_triplet_rows,
        'phase_kwh_triplet_ratio': round(phase_kwh_triplet_rows / n_rows, 6) if n_rows else 0.0,
        'phase_triplet_any_rows': phase_triplet_any_rows,
        'phase_triplet_any_ratio': round(phase_triplet_any_rows / n_rows, 6) if n_rows else 0.0,
        'partial_phase_watt_rows': partial_phase_watt_rows,
        'partial_phase_kwh_rows': partial_phase_kwh_rows,
    }
    return metrics, phase_watt_triplet_mask, phase_kwh_triplet_mask


def _zero_total_error_metrics(
    total_watt: pd.Series,
    total_kwh: pd.Series,
    watt_a: pd.Series,
    watt_b: pd.Series,
    watt_c: pd.Series,
    kwh_a: pd.Series,
    kwh_b: pd.Series,
    kwh_c: pd.Series,
    phase_watt_triplet_mask: pd.Series,
    phase_kwh_triplet_mask: pd.Series,
) -> dict[str, Any]:
    """Count rows where zero totals conflict with non-zero phase triplets."""
    return {
        'err_watt_total_zero_phase_nonzero': int(
            (_zero_series(total_watt) & phase_watt_triplet_mask & _triplet_any_nonzero(watt_a, watt_b, watt_c)).sum()
        ),
        'err_kwh_total_zero_phase_nonzero': int(
            (_zero_series(total_kwh) & phase_kwh_triplet_mask & _triplet_any_nonzero(kwh_a, kwh_b, kwh_c)).sum()
        ),
    }


def _presence_summary(metrics: dict[str, Any]) -> dict[str, Any]:
    """Summarise which measurement group has the most populated rows."""
    presence_counts = {
        'total_watt': metrics['total_watt_non_null'],
        'total_kwh': metrics['total_kwh_non_null'],
        'phase_triplet': metrics['phase_triplet_any_rows'],
    }
    presence_ranking = sorted(presence_counts.items(), key=lambda kv: kv[1], reverse=True)
    return {
        'most_present_type': max(presence_counts, key=presence_counts.get),
        'presence_ranking': repr(presence_ranking),
    }


def _compute_reliability_metrics(df: pd.DataFrame) -> dict[str, Any]:
    """Compute presence, completeness, and simple consistency metrics for one file."""
    n_rows = int(len(df))

    total_watt = _series_or_na(df, 'root.egy_watt')
    total_kwh = _series_or_na(df, 'root.egy_kwh')

    watt_a = _series_or_na(df, 'root.egy_watt_a')
    watt_b = _series_or_na(df, 'root.egy_watt_b')
    watt_c = _series_or_na(df, 'root.egy_watt_c')

    kwh_a = _series_or_na(df, 'root.egy_kwh_a')
    kwh_b = _series_or_na(df, 'root.egy_kwh_b')
    kwh_c = _series_or_na(df, 'root.egy_kwh_c')

    metrics = {
        'rows': n_rows,
    }
    metrics.update(_total_presence_metrics(total_watt, total_kwh, n_rows))

    phase_metrics, phase_watt_triplet_mask, phase_kwh_triplet_mask = _phase_presence_metrics(
        watt_a,
        watt_b,
        watt_c,
        kwh_a,
        kwh_b,
        kwh_c,
        n_rows,
    )
    metrics.update(phase_metrics)
    metrics.update(
        _zero_total_error_metrics(
            total_watt,
            total_kwh,
            watt_a,
            watt_b,
            watt_c,
            kwh_a,
            kwh_b,
            kwh_c,
            phase_watt_triplet_mask,
            phase_kwh_triplet_mask,
        )
    )
    metrics.update(_presence_summary(metrics))
    return metrics


def _build_inventory_row(df: pd.DataFrame, source_file: str) -> dict[str, Any]:
    """Build one inventory record for a single raw source file."""
    metrics = _compute_reliability_metrics(df)
    metrics['source_file'] = source_file
    return metrics


def _empty_inventory_row() -> dict[str, Any]:
    """Build the inventory record used when no source files exist."""
    return {
        'rows': 0,
        'total_watt_non_null': 0,
        'total_watt_ratio': 0.0,
        'total_watt_first_valid_row': None,
        'total_kwh_non_null': 0,
        'total_kwh_ratio': 0.0,
        'total_kwh_first_valid_row': None,
        'phase_watt_triplet_rows': 0,
        'phase_watt_triplet_ratio': 0.0,
        'phase_kwh_triplet_rows': 0,
        'phase_kwh_triplet_ratio': 0.0,
        'phase_triplet_any_rows': 0,
        'phase_triplet_any_ratio': 0.0,
        'partial_phase_watt_rows': 0,
        'partial_phase_kwh_rows': 0,
        'err_watt_total_zero_phase_nonzero': 0,
        'err_kwh_total_zero_phase_nonzero': 0,
        'most_present_type': None,
        'presence_ranking': '[]',
        'source_file': '(none)',
        'error': 'No input files found',
    }


def _write_empty_inventory_outputs(
    out_dir: Path,
    minimal_name: str,
    inventory_name: str,
    min_cols: list[str],
) -> tuple[Path, Path]:
    """Write empty raw inventory outputs."""
    minimal_path = out_dir / minimal_name
    inventory_path = out_dir / inventory_name
    pd.DataFrame(columns=min_cols + ['source_file']).to_csv(minimal_path, index=False)
    pd.DataFrame([_empty_inventory_row()]).to_csv(inventory_path, index=False)
    return minimal_path, inventory_path


def _load_inventory_inputs(
    input_files: list[Path],
    min_cols: list[str],
) -> tuple[list[pd.DataFrame], list[dict[str, Any]]]:
    """Load reduced source data and inventory rows for all input files."""
    minimal_frames: list[pd.DataFrame] = []
    inventory_rows: list[dict[str, Any]] = []

    for file_path in input_files:
        df = _load_minimal_columns(file_path, min_cols=min_cols)
        minimal_frames.append(df)
        inventory_rows.append(_build_inventory_row(df, file_path.name))

    return minimal_frames, inventory_rows


def _write_minimal_raw_dataset(minimal_frames: list[pd.DataFrame], output_path: Path, min_cols: list[str]) -> None:
    """Write the concatenated reduced raw dataset."""
    if minimal_frames:
        pd.concat(minimal_frames, ignore_index=True).to_csv(output_path, index=False)
    else:
        pd.DataFrame(columns=min_cols + ['source_file']).to_csv(output_path, index=False)


def build_exploration_dataset(
    input_folder: str,
    output_folder: str,
    minimal_name: str = 'raw_minimal.csv',
    inventory_name: str = 'raw_inventory.csv',
    min_cols: Optional[list[str]] = None,
) -> tuple[Path, Path]:
    """Build a reduced raw dataset and per-file inventory for one source folder."""
    min_cols = min_cols or RAW_INVENTORY_COLUMNS
    input_files = list_csv_files(input_folder)
    out_dir = Path(output_folder)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not input_files:
        minimal_path, inventory_path = _write_empty_inventory_outputs(out_dir, minimal_name, inventory_name, min_cols)
        logger.debug(f'No input files found in: {display_log_path(input_folder)}')
        logger.debug(f'Wrote empty minimal dataset to: {display_log_path(minimal_path)}')
        logger.debug(f'Wrote empty inventory dataset to: {display_log_path(inventory_path)}')
        return minimal_path, inventory_path

    logger.debug(f'Building raw inventory from {len(input_files)} source file(s) in: {display_log_path(input_folder)}')

    minimal_frames, inventory_rows = _load_inventory_inputs(input_files, min_cols)

    minimal_path = out_dir / minimal_name
    inventory_path = out_dir / inventory_name

    _write_minimal_raw_dataset(minimal_frames, minimal_path, min_cols)
    pd.DataFrame(inventory_rows).to_csv(inventory_path, index=False)

    logger.debug(f'Saved minimal raw dataset to: {display_log_path(minimal_path)}')
    logger.info(f'Saved inventory dataset to: {display_log_path(inventory_path)}')
    return minimal_path, inventory_path
