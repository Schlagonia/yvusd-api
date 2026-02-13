from __future__ import annotations

from typing import Dict, List

from app.config import StrategyConfig, VaultConfig
from app.models import AprComponent, VaultState
from app.services.apr_logic import YvUsdAprEngine, apr_to_float
from app.services.sources.onchain import OnchainReader
from app.services.strategy_store import StrategyStore
from app.strategies.base import StrategyCalculator


class YvUsdBaseCalculator(StrategyCalculator):
    type_name = "yvusd_base"

    async def calculate(
        self,
        vault: VaultConfig,
        strategy: StrategyConfig,
        sources: Dict[str, object],
        vault_state: VaultState,
    ) -> List[AprComponent]:
        engine = sources.get("apr_engine")
        if not isinstance(engine, YvUsdAprEngine):
            onchain = sources.get("onchain")
            store = sources.get("strategy_store")
            if not isinstance(onchain, OnchainReader) or not isinstance(store, StrategyStore):
                return []
            engine = YvUsdAprEngine(onchain, store)
        locked_vault = str(strategy.params.get("locked_vault", "")) or None
        delta = int(strategy.params.get("delta", 0) or 0)

        gross_apr, net_apr, fee_config, strategy_meta = await engine.get_custom_expected_apr(
            vault.address, locked_vault, vault.chain_id, delta
        )
        if net_apr is None:
            return []

        meta = {
            "strategy_id": strategy.id,
            "apr_decimals": 18,
            "gross_apr_raw": int(gross_apr or 0),
            "net_apr_raw": int(net_apr),
            "strategies": strategy_meta,
        }
        if fee_config:
            meta.update(
                {
                    "management_fee_bps": fee_config.management_fee,
                    "performance_fee_bps": fee_config.performance_fee,
                    "locker_bonus_bps": fee_config.locker_bonus,
                }
            )

        return [
            AprComponent(
                label="net_apr",
                apr=apr_to_float(int(net_apr)),
                source="onchain",
                meta=meta,
            )
        ]
