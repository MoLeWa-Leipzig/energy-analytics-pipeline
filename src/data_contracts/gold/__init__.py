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

"""Gold-layer data contracts grouped by table family."""

from __future__ import annotations

from typing import Optional

from src.data_contracts.gold.base_tables import GOLD_BASE_TABLE_CONTRACTS
from src.data_contracts.gold.common import GoldTableContract, build_contract_index, get_contract_by_name
from src.data_contracts.gold.domain_tables import GOLD_DOMAIN_TABLE_CONTRACTS
from src.data_contracts.gold.profile_tables import GOLD_PROFILE_TABLE_CONTRACTS

# Flat registry of every implemented gold output contract.
GOLD_TABLE_CONTRACTS: tuple[GoldTableContract, ...] = (
    *GOLD_BASE_TABLE_CONTRACTS,
    *GOLD_PROFILE_TABLE_CONTRACTS,
    *GOLD_DOMAIN_TABLE_CONTRACTS,
)

# Fast lookup used by IO validation when a builder writes or reads a gold table.
GOLD_CONTRACTS_BY_GROUP_AND_NAME = build_contract_index(GOLD_TABLE_CONTRACTS)


def iter_gold_contracts(power_bi_facing: Optional[bool] = None) -> tuple[GoldTableContract, ...]:
    """Return registered gold table contracts, optionally filtered for Power BI outputs."""
    if power_bi_facing is None:
        return GOLD_TABLE_CONTRACTS

    return tuple(contract for contract in GOLD_TABLE_CONTRACTS if contract.power_bi_facing == power_bi_facing)


def get_gold_contract(group: str, name: str) -> Optional[GoldTableContract]:
    """Return a registered gold table contract by output group and table name."""
    return get_contract_by_name(GOLD_CONTRACTS_BY_GROUP_AND_NAME, group, name)
