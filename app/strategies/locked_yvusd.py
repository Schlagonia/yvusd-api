from __future__ import annotations

from typing import Dict, List

from app.config import StrategyConfig, VaultConfig
from app.models import AprComponent, VaultState
from app.services.apr_logic import YvUsdAprEngine, apr_to_float
from app.services.sources.onchain import OnchainReader
from app.services.strategy_store import StrategyStore
from app.strategies.base import StrategyCalculator


class LockedYvUsdCalculator(StrategyCalculator):
    type_name = "locked_yvusd"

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
        base_vault = str(strategy.params.get("base_vault", "")) or None
        delta = int(strategy.params.get("delta", 0) or 0)

        if not base_vault:
            onchain = sources.get("onchain")
            if isinstance(onchain, OnchainReader):
                base_vault = await onchain.get_erc4626_asset(vault.address, vault.chain_id)
        if not base_vault:
            return []

        gross_apr, net_apr, fee_config, strategy_meta = await engine.get_custom_expected_apr(
            base_vault, vault.address, vault.chain_id, 0
        )
        bonus_apr = await engine.get_locked_expected_apr(
            base_vault, vault.address, vault.chain_id, delta
        )

        meta = {
            "strategy_id": strategy.id,
            "apr_decimals": 18,
            "gross_apr_raw": int(gross_apr or 0),
            "net_apr_raw": int(net_apr or 0),
            "bonus_apr_raw": int(bonus_apr or 0),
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

        components: List[AprComponent] = []
        if net_apr is not None:
            components.append(
                AprComponent(
                    label="base_net_apr",
                    apr=apr_to_float(int(net_apr)),
                    source="onchain",
                    meta=meta,
                )
            )
        components.append(
            AprComponent(
                label="locker_bonus_apr",
                apr=apr_to_float(int(bonus_apr)),
                source="onchain",
                meta=meta,
            )
        )
        return components
