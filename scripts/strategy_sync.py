from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT))

from app.config import Settings, load_service_config
from app.services.sources.onchain import OnchainReader
from app.services.strategy_store import StrategyStore

MORPHO_LOOPER_TYPES = {"morpho-looper", "pt-morpho-looper"}


def _discover_collateral_vaults(results: dict[str, dict]) -> list[dict[str, object]]:
    discovered: dict[str, dict[str, object]] = {}
    for entry in results.values():
        if not isinstance(entry, dict):
            continue
        chain_id = int(entry.get("chain_id", 0) or 0)
        if chain_id <= 0:
            continue
        strategies = entry.get("strategies", {})
        if not isinstance(strategies, dict):
            continue
        for item in strategies.values():
            if not isinstance(item, dict):
                continue
            meta = item.get("meta", {})
            if not isinstance(meta, dict):
                continue
            strategy_type = str(meta.get("type", "")).lower().replace("_", "-")
            if strategy_type not in MORPHO_LOOPER_TYPES:
                continue
            collateral = meta.get("collateral", {})
            if not isinstance(collateral, dict):
                continue
            collateral_address = str(collateral.get("address", "")).strip()
            if not collateral_address:
                continue
            key = f"{chain_id}:{collateral_address.lower()}"
            discovered[key] = {
                "address": collateral_address,
                "chain_id": chain_id,
                "symbol": str(collateral.get("name") or "collateral"),
            }
    return list(discovered.values())


async def main() -> None:
    settings = Settings()
    config_path = ROOT / settings.config_path
    config = load_service_config(str(config_path))
    onchain_cfg = config.apr.sources.get("onchain", {})
    onchain = OnchainReader(settings.rpc_url, onchain_cfg)
    store = StrategyStore(
        str((ROOT / settings.strategy_cache_path).resolve()),
        settings.strategy_cache_ttl_seconds,
        onchain,
        config.apr.strategy_cache,
    )

    cache_cfg = config.apr.strategy_cache.get("vaults", {})
    vaults = []
    for v in config.apr.vaults:
        if v.address.lower() in cache_cfg:
            vaults.append({"address": v.address, "chain_id": v.chain_id, "symbol": v.symbol})

    results = await store.sync_all(vaults)
    seen = {f"{int(v['chain_id'])}:{str(v['address']).lower()}" for v in vaults}
    collateral_vaults = [
        item
        for item in _discover_collateral_vaults(results)
        if f"{int(item['chain_id'])}:{str(item['address']).lower()}" not in seen
    ]
    if collateral_vaults:
        collateral_results = await store.sync_all(collateral_vaults)
        results.update(collateral_results)

    for key, entry in results.items():
        count = len((entry.get("strategies") or {}).keys())
        print(f"{key} strategies: {count} last_block={entry.get('last_block')}")


if __name__ == "__main__":
    asyncio.run(main())
