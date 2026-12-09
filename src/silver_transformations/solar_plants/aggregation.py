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
from src.quality_metrics import valid_local_time_mask, valid_to_expected_ratio


def add_solar_quality_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """Add completeness and coverage for each plant and the combined total."""
    out = frame.copy()
    for column in frame.columns:
        if not column.endswith('energy_wh'):
            continue
        prefix = column[: -len('energy_wh')]
        complete = frame[[column, f'{prefix}power_w']].notna().all(axis=1)
        out[f'{prefix}has_incomplete_input'] = ~complete
        coverage_column = f'{prefix}coverage_ratio' if prefix else 'pv_coverage_ratio'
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
    operations = {
        column: (lambda values: values.sum(min_count=1)) if 'energy_' in column else 'mean' for column in value_columns
    }
    result = source.resample(rule, label='left', closed='left').agg(operations)
    result = result.loc[valid_local_time_mask(pd.Series(result.index)).to_numpy()]

    # Count full output periods, including unobserved boundary slots and DST.
    end = result.index[-1] + pd.tseries.frequencies.to_offset(rule)
    expected_index = (
        pd.date_range(
            result.index[0],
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
    expected = expected.reindex(result.index)
    quality = add_solar_quality_columns(source)
    for column in quality.columns:
        if not column.endswith('has_incomplete_input'):
            continue
        prefix = column[: -len('has_incomplete_input')]
        valid_slots = (~quality[column]).resample(rule, label='left', closed='left').sum().reindex(result.index)
        result[column] = valid_slots < expected
        coverage_column = f'{prefix}coverage_ratio' if prefix else 'pv_coverage_ratio'
        result[coverage_column] = valid_to_expected_ratio(valid_slots, expected)
    return result.reset_index()
