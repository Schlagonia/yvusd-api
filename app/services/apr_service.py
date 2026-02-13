from __future__ import annotations

from dataclasses import asdict
import os
from typing import Any, Dict

from app.config import AprConfig, Settings
from app.models import AprComponent, VaultAprResult, VaultState
from app.services.apr_logic import YvUsdAprEngine
from app.services.sources.onchain import OnchainReader
from app.services.strategy_store import StrategyStore
from app.strategies.registry import get_calculator


class AprService:
    def __init__(self, settings: Settings, service_config: AprConfig) -> None:
        self._settings = settings
        self._config = service_config
        self._sources: Dict[str, object] = self._build_sources()

    async def get_all_vaults_apr(self) -> Dict[str, Dict[str, Any]]:
        results: Dict[str, Dict[str, Any]] = {}
        onchain = self._sources.get("onchain")
        store = self._sources.get("strategy_store")
        shared_engine = None
        if isinstance(onchain, OnchainReader) and isinstance(store, StrategyStore):
            shared_engine = YvUsdAprEngine(onchain, store)

        for vault in self._config.vaults:
            vault_state = await self._get_vault_state(vault.address, vault.chain_id)
            components: list[AprComponent] = []

            for strat in vault.strategies:
                scoped_sources = self._scoped_sources(strat)
                if shared_engine is not None:
                    scoped_sources["apr_engine"] = shared_engine
                calc = get_calculator(strat.type)
                parts = await calc.calculate(vault, strat, scoped_sources, vault_state)
                components.extend(parts)

            total_apr = sum(c.apr for c in components)
            payload = VaultAprResult(
                name=vault.name,
                symbol=vault.symbol,
                address=vault.address,
                chain_id=vault.chain_id,
                apr=total_apr,
                components=components,
            )
            payload_dict = asdict(payload)
            strategies_meta = None
            for comp in payload_dict.get("components", []):
                if not isinstance(comp, dict):
                    continue
                meta = comp.get("meta")
                if isinstance(meta, dict) and "strategies" in meta:
                    if strategies_meta is None:
                        strategies_meta = meta.get("strategies")
                    meta.pop("strategies", None)
            if strategies_meta and vault.symbol.lower() != "lockedyvusd":
                payload_dict.setdefault("meta", {})["strategies"] = strategies_meta
            if vault.symbol.lower() == "yvusd" and isinstance(onchain, OnchainReader):
                asset = await onchain.get_erc4626_asset(vault.address, vault.chain_id)
                if asset:
                    payload_dict.setdefault("meta", {})["asset"] = asset
            results[vault.address] = payload_dict

        return results

    async def _get_vault_state(self, address: str, chain_id: int) -> VaultState:
        onchain = self._sources.get("vault_state") or self._sources.get("onchain")
        if isinstance(onchain, OnchainReader):
            return await onchain.get_vault_state(address, chain_id)
        return VaultState(address=address, chain_id=chain_id)

    def _build_sources(self) -> Dict[str, object]:
        sources: Dict[str, object] = {}
        onchain_reader: OnchainReader | None = None

        for name, cfg in self._config.sources.items():
            if name in {"onchain", "vault_state"}:
                rpc_url = cfg.get("rpc_url")
                if not rpc_url:
                    env_key = cfg.get("rpc_url_env", "ETH_RPC_URL")
                    rpc_url = os.getenv(env_key, self._settings.rpc_url or "")
                reader = OnchainReader(rpc_url, cfg)
                sources[name] = reader
                if name == "onchain":
                    onchain_reader = reader
                continue

            if "rpc_url" in cfg or "rpc_url_env" in cfg:
                rpc_url = cfg.get("rpc_url")
                if not rpc_url:
                    env_key = cfg.get("rpc_url_env", "ETH_RPC_URL")
                    rpc_url = os.getenv(env_key, self._settings.rpc_url or "")
                sources[name] = OnchainReader(rpc_url, cfg)

        if "onchain" not in sources:
            sources["onchain"] = OnchainReader(self._settings.rpc_url)
        if not onchain_reader and isinstance(sources.get("onchain"), OnchainReader):
            onchain_reader = sources.get("onchain")

        if onchain_reader:
            sources["strategy_store"] = StrategyStore(
                self._settings.strategy_cache_path,
                self._settings.strategy_cache_ttl_seconds,
                onchain_reader,
                self._config.strategy_cache,
            )

        return sources

    def _scoped_sources(self, strategy) -> Dict[str, object]:
        if not strategy.sources:
            return self._sources
        scoped = {ref.name: self._sources.get(ref.name) for ref in strategy.sources}
        if "strategy_store" in self._sources:
            scoped["strategy_store"] = self._sources["strategy_store"]
        if "onchain" in self._sources and "onchain" not in scoped:
            scoped["onchain"] = self._sources["onchain"]
        return scoped
