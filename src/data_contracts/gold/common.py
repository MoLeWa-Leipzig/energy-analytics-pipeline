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

"""Shared contract primitives for gold-layer output tables."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    import pandas as pd


@dataclass(frozen=True)
class GoldTableContract:
    """Runtime contract for one Power BI-facing gold output table."""

    # Stable table name without file extension, for example gold_consumption_daily.
    name: str

    # Folder below data/gold where the CSV is written.
    group: str

    # Exact required CSV column order for validation and documentation generation.
    columns: tuple[str, ...]

    # Columns that should be parsed as datetimes when the CSV is read back.
    date_columns: tuple[str, ...] = ()

    # Whether this table is part of the public downstream reporting boundary.
    power_bi_facing: bool = True

    # Legacy or external names that may appear in stale docs or old reports.
    aliases: tuple[str, ...] = ()

    @property
    def filename(self) -> str:
        """Return the CSV filename for this gold table."""
        return f'{self.name}.csv'

    def relative_path(self) -> Path:
        """Return the path below the gold data root."""
        return Path(self.group) / self.filename

    def path(self, gold_root: Path) -> Path:
        """Return the absolute or project-relative output path below a gold root."""
        return gold_root / self.relative_path()


def build_contract_index(contracts: Iterable[GoldTableContract]) -> dict[tuple[str, str], GoldTableContract]:
    """Index contracts by their group and table name."""
    return {(contract.group, contract.name): contract for contract in contracts}


def validate_gold_columns(df: pd.DataFrame, contract: GoldTableContract) -> None:
    """Validate that a dataframe exactly matches the configured gold table columns."""
    actual_columns = tuple(df.columns)
    if actual_columns == contract.columns:
        return

    expected = list(contract.columns)
    actual = list(actual_columns)
    missing = [column for column in expected if column not in actual_columns]
    unexpected = [column for column in actual_columns if column not in contract.columns]

    details = [f"Gold table '{contract.name}' does not match its contract."]
    if missing:
        details.append(f'Missing columns: {missing}')
    if unexpected:
        details.append(f'Unexpected columns: {unexpected}')
    if not missing and not unexpected:
        details.append(f'Expected column order: {expected}')
        details.append(f'Actual column order: {actual}')

    raise ValueError(' '.join(details))


def parse_gold_date_columns(df: pd.DataFrame, contract: GoldTableContract) -> pd.DataFrame:
    """Parse date-like columns declared by a gold table contract."""
    if not contract.date_columns:
        return df

    import pandas as pd

    df = df.copy()
    for column in contract.date_columns:
        if column in df.columns:
            df[column] = pd.to_datetime(df[column])
    return df


def get_contract_by_name(
    contracts_by_group_and_name: Mapping[tuple[str, str], GoldTableContract],
    group: str,
    name: str,
) -> Optional[GoldTableContract]:
    """Return a gold contract by group/name, if one is registered."""
    return contracts_by_group_and_name.get((group, name))
