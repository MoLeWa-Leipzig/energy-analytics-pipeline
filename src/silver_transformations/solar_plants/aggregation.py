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

"""Retain observed solar energy and report missing five-minute inputs separately."""

import pandas as pd

from src.data_contracts.silver.common import LOCAL_TIMEZONE
from src.quality_metrics import reporting_start, resample_local_quarters, valid_local_time_mask, valid_to_expected_ratio


def _coverage_columns(frame: pd.DataFrame) -> dict[str, str]:
    """Map each plant prefix and the unprefixed total to their coverage columns."""
    prefixes = [col.removesuffix('energy_wh') for col in frame if col.endswith('energy_wh')]
    return {prefix: f'{prefix}coverage_ratio' if prefix else 'pv_coverage_ratio' for prefix in prefixes}


def add_solar_quality_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """Add completeness and coverage for each plant and the combined total."""
    out = frame.copy()
    for prefix, coverage_column in _coverage_columns(frame).items():
        complete = frame[f'{prefix}energy_wh'].notna() & frame[f'{prefix}power_w'].notna()
        out[f'{prefix}has_incomplete_input'] = ~complete
        out[coverage_column] = complete.astype(float)
    return out


def aggregate_solar_energy(frame: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Sum available energy; keep empty periods null and expose their coverage.

    Coverage counts complete five-minute inputs against scheduled Berlin slots.
    The spring clock jump adds no slots; the autumn hour is one summed clock hour.
    Power is the mean of available readings, not an estimate for missing slots.
    """
    source = frame.loc[valid_local_time_mask(pd.Series(frame.index)).to_numpy()].copy()
    value_columns = [
        column for column in source.columns if column.endswith(('energy_wh', 'energy_kwh', 'power_w', 'power_kw'))
    ]
    operations = {}
    for col in value_columns:
        if 'energy_' in col:
            operations[col] = (col, lambda values: values.sum(min_count=1))
        else:
            operations[col] = (col, 'mean')

    # Sum the 0/1 coverage values in the same bins as the energy.
    source = add_solar_quality_columns(source)
    coverage = _coverage_columns(source)
    for col in coverage.values():
        operations[col] = (col, 'sum')

    if rule == '15min':
        grouped = resample_local_quarters(source, **operations)
        expected = pd.Series(3, index=grouped.index)
    else:
        source.index = reporting_start(source.index.to_series(), 5)
        grouped = source.resample(rule, label='left', closed='left').agg(**operations)
        grouped = grouped.loc[valid_local_time_mask(grouped.index.to_series())]
        expected = _expected_slots(grouped.index, rule)

    result = grouped[value_columns].copy()
    for prefix, col in coverage.items():
        result[f'{prefix}has_incomplete_input'] = grouped[col] < expected
        result[col] = valid_to_expected_ratio(grouped[col], expected)
    return result.reset_index()


def _expected_slots(index: pd.DatetimeIndex, rule: str) -> pd.Series:
    """Count scheduled five-minute slots, including unobserved boundary slots and clock changes."""
    end = index[-1] + pd.tseries.frequencies.to_offset(rule)
    expected_index = (
        pd.date_range(
            index[0],
            end,
            freq='5min',
            tz=LOCAL_TIMEZONE,
            inclusive='left',
            ambiguous=True,
            nonexistent='shift_forward',
        )
        .tz_localize(None)
        .drop_duplicates()
    )
    expected = pd.Series(1, index=expected_index).resample(rule, label='left', closed='left').sum()
    return expected.reindex(index)
