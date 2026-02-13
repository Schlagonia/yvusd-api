from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.services.sources.onchain import OnchainReader


@dataclass(frozen=True)
class StrategyEntry:
    address: str
    active: bool
    apr_source: str
    offchain: Dict[str, Any]
    meta: Dict[str, Any]
    points: bool


class StrategyStore:
    def __init__(
        self,
        path: str,
        ttl_seconds: int,
        onchain: OnchainReader,
        config: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._path = Path(path)
        self._ttl = ttl_seconds
        self._onchain = onchain
        self._lock = asyncio.Lock()
        self._loaded = False
        self._entries: Dict[str, Dict[str, Any]] = {}

        self._config = config or {}
        self._defaults = dict(self._config.get("defaults", {}))
        self._vault_overrides = {
            str(addr).lower(): cfg
            for addr, cfg in (self._config.get("vaults", {}) or {}).items()
        }
        self._strategy_overrides = {
            str(addr).lower(): cfg
            for addr, cfg in (self._config.get("strategies", {}) or {}).items()
        }
        self._hardcoded_aprs = {
            str(addr).lower(): value
            for addr, value in (self._config.get("hardcoded_aprs", {}) or {}).items()
        }
        self._start_block = int(self._config.get("start_block", 0))
        self._chunk_size = int(self._config.get("chunk_size", 5_000))
        self._chain_overrides = {
            int(cid): cfg for cid, cfg in (self._config.get("chains", {}) or {}).items()
        }

    async def get_strategy_entries(self, vault: str, chain_id: int) -> List[StrategyEntry]:
        async with self._lock:
            self._load()
            entry = self._normalize_entry(self._get_or_create_entry(vault, chain_id))
            self._apply_config_overrides(entry)

            strategies = entry.get("strategies", {})
            if not isinstance(strategies, dict):
                return []
            return [
                self._to_entry(item)
                for item in strategies.values()
                if isinstance(item, dict) and item.get("active")
            ]

    async def sync(self, vault: str, chain_id: int) -> Dict[str, Any]:
        async with self._lock:
            self._load()
            entry = self._normalize_entry(self._get_or_create_entry(vault, chain_id))
            await self._sync_from_events(entry)
            await self._hydrate_onchain_metadata(entry)
            self._apply_config_overrides(entry)
            self._save()
            return entry

    async def sync_all(self, vaults: List[Dict[str, Any]]) -> Dict[str, Any]:
        results: Dict[str, Any] = {}
        for vault in vaults:
            address = str(vault["address"])
            chain_id = int(vault["chain_id"])
            results[self._key(address, chain_id)] = await self.sync(address, chain_id)
        return results

    def get_strategy_config(self, address: str) -> Dict[str, Any]:
        return self._strategy_config(address)

    def _normalize_entry(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        strategies = entry.get("strategies")
        if isinstance(strategies, list):
            normalized: Dict[str, Any] = {}
            for item in strategies:
                if isinstance(item, dict) and item.get("address"):
                    normalized[str(item["address"]).lower()] = item
            entry["strategies"] = normalized
        elif not isinstance(strategies, dict):
            entry["strategies"] = {}
        return entry

    def _get_or_create_entry(self, vault: str, chain_id: int) -> Dict[str, Any]:
        key = self._key(vault, chain_id)
        entry = self._entries.get(key)
        if entry:
            return entry
        entry = {
            "chain_id": int(chain_id),
            "vault": str(vault),
            "strategies": {},
            "last_block": 0,
            "updated_at": 0.0,
        }
        self._entries[key] = entry
        return entry

    def _key(self, vault: str, chain_id: int) -> str:
        return f"{chain_id}:{vault.lower()}"

    async def _sync_from_events(self, entry: Dict[str, Any]) -> None:
        chain_id = int(entry["chain_id"])
        vault = str(entry["vault"])
        latest_block = await self._onchain.get_latest_block(chain_id)
        if latest_block == 0:
            return

        start_block = self._start_block_for_vault(chain_id, vault)
        last_block = int(entry.get("last_block", 0))
        from_block = last_block + 1 if last_block > 0 else start_block
        if from_block > latest_block:
            entry["updated_at"] = time.time()
            return

        cap_block = latest_block

        chunk = max(1, self._chunk_size)
        while from_block <= cap_block:
            to_block = min(from_block + chunk - 1, cap_block)
            events = await self._onchain.get_strategy_changed_events(
                vault, chain_id, from_block, to_block
            )
            events.sort(key=lambda item: int(item.get("block_number", 0)))
            for event in events:
                self._apply_event(entry, event)
            entry["last_block"] = int(to_block)
            from_block = to_block + 1

        entry["updated_at"] = time.time()

    async def _hydrate_onchain_metadata(self, entry: Dict[str, Any]) -> None:
        vault_name = entry.get("vault_name")
        vault_address = str(entry.get("vault", ""))
        chain_id = int(entry.get("chain_id", 0))
        if not vault_name and vault_address and chain_id:
            name = await self._onchain.get_contract_name(vault_address, chain_id)
            entry["vault_name"] = name or vault_address

        strategies = entry.get("strategies", {})
        if not isinstance(strategies, dict):
            return
        if chain_id == 0:
            return
        for item in strategies.values():
            if not isinstance(item, dict):
                continue
            if item.get("onchain_loaded"):
                continue
            address = str(item.get("address", ""))
            if not address:
                continue
            meta: Dict[str, Any] = {}
            try:
                meta = await self._onchain.get_strategy_metadata(address, chain_id)
            except Exception:
                meta = {}
            if meta:
                merged = dict(item.get("meta", {}) or {})
                merged.update(meta)
                item["meta"] = merged
            item["onchain_loaded"] = True

    def _apply_event(self, entry: Dict[str, Any], event: Dict[str, Any]) -> None:
        strategy = str(event.get("strategy", ""))
        if not strategy:
            return
        change_type = int(event.get("change_type", 0))
        strategies = entry["strategies"]
        key = strategy.lower()

        if change_type in (0, 1):
            if key not in strategies:
                strategies[key] = self._new_strategy_record(strategy)
            strategies[key]["active"] = True
        elif change_type == 2:
            if key in strategies:
                strategies[key]["active"] = False

    def _new_strategy_record(self, strategy: str) -> Dict[str, Any]:
        config = self._strategy_config(strategy)
        return {
            "address": strategy,
            "active": True,
            "apr_source": config["apr_source"],
            "offchain": config["offchain"],
            "meta": config.get("meta", {}),
            "points": bool(config.get("points", False)),
            "onchain_loaded": False,
        }

    def _strategy_config(self, strategy: str) -> Dict[str, Any]:
        cfg = dict(self._defaults)
        override = self._strategy_overrides.get(strategy.lower(), {})
        meta = dict(cfg.get("meta", {}) or {})
        override_meta = override.get("meta")
        if isinstance(override_meta, dict):
            meta.update(override_meta)
        cfg.update(override)
        cfg["meta"] = meta
        hardcoded = self._hardcoded_aprs.get(strategy.lower())
        offchain_cfg = self._build_hardcoded_offchain_config(hardcoded)
        if offchain_cfg:
            cfg["apr_source"] = "offchain"
            cfg["offchain"] = offchain_cfg
        return {
            "apr_source": str(cfg.get("apr_source", "onchain")).lower(),
            "offchain": dict(cfg.get("offchain", {}) or {}),
            "meta": dict(cfg.get("meta", {}) or {}),
            "points": cfg.get("points", False),
        }

    def _build_hardcoded_offchain_config(self, value: Any) -> Dict[str, Any]:
        if value is None:
            return {}
        if isinstance(value, dict):
            mode = str(value.get("type", "")).strip().lower().replace("_", "-")
            if mode in {"", "offchain", "static"}:
                if "apr_raw" in value:
                    return {"type": "static", "apr_raw": value.get("apr_raw")}
                if "apr" in value:
                    return {"type": "static", "apr": value.get("apr")}
            if mode == "historical":
                cfg: Dict[str, Any] = {"type": "historical"}
                for key in ("address", "window_seconds", "shares_raw"):
                    if key in value:
                        cfg[key] = value.get(key)
                return cfg
            return {}
        return {"type": "static", "apr": value}

    def _apply_config_overrides(self, entry: Dict[str, Any]) -> None:
        strategies = entry.get("strategies", {})
        if not isinstance(strategies, dict):
            return
        for item in strategies.values():
            if not isinstance(item, dict):
                continue
            config = self._strategy_config(str(item.get("address", "")))
            item["apr_source"] = config["apr_source"]
            item["offchain"] = config["offchain"]
            if "points" in config:
                item["points"] = bool(config.get("points", False))
            meta = dict(item.get("meta", {}) or {})
            override_meta = config.get("meta", {}) or {}
            if override_meta:
                meta.update(override_meta)
            item["meta"] = meta

    def _start_block_for_vault(self, chain_id: int, vault: str) -> int:
        override = self._vault_overrides.get(vault.lower(), {})
        if isinstance(override, dict) and "start_block" in override:
            return int(override.get("start_block", 0))
        return self._start_block_for(chain_id)

    def _start_block_for(self, chain_id: int) -> int:
        override = self._chain_overrides.get(chain_id, {})
        return int(override.get("start_block", self._start_block))

    def _to_entry(self, item: Dict[str, Any]) -> StrategyEntry:
        return StrategyEntry(
            address=str(item.get("address")),
            active=bool(item.get("active")),
            apr_source=str(item.get("apr_source", "onchain")).lower(),
            offchain=dict(item.get("offchain", {}) or {}),
            meta=dict(item.get("meta", {}) or {}),
            points=bool(item.get("points", False)),
        )

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text())
        except Exception:
            return
        if not isinstance(raw, dict):
            return
        for key, entry in raw.items():
            if isinstance(entry, dict):
                self._entries[key] = self._normalize_entry(entry)

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._entries, indent=2))
