from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List

from app.config import StrategyConfig, VaultConfig
from app.models import AprComponent, VaultState


class StrategyCalculator(ABC):
    type_name: str

    @abstractmethod
    async def calculate(
        self,
        vault: VaultConfig,
        strategy: StrategyConfig,
        sources: Dict[str, object],
        vault_state: VaultState,
    ) -> List[AprComponent]:
        raise NotImplementedError
