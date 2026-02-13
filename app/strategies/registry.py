from __future__ import annotations

from typing import Dict, Type

from app.strategies.base import StrategyCalculator
from app.strategies.locked_yvusd import LockedYvUsdCalculator
from app.strategies.yvusd import YvUsdBaseCalculator


_REGISTRY: Dict[str, Type[StrategyCalculator]] = {
    YvUsdBaseCalculator.type_name: YvUsdBaseCalculator,
    LockedYvUsdCalculator.type_name: LockedYvUsdCalculator,
}


def get_calculator(strategy_type: str) -> StrategyCalculator:
    calculator = _REGISTRY.get(strategy_type)
    if not calculator:
        raise ValueError(f"Unknown strategy type: {strategy_type}")
    return calculator()
