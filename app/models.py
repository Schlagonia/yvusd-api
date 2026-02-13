from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class Token:
    address: str
    symbol: str
    decimals: int


@dataclass(frozen=True)
class AprComponent:
    label: str
    apr: float  # decimal, e.g. 0.05 = 5%
    source: str
    token: Optional[Token] = None
    meta: Dict[str, str] = field(default_factory=dict)


@dataclass
class VaultAprResult:
    name: str
    symbol: str
    address: str
    chain_id: int
    apr: float
    components: List[AprComponent] = field(default_factory=list)
    meta: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class VaultState:
    address: str
    chain_id: int
    total_assets: Optional[float] = None
    price_per_share: Optional[float] = None
