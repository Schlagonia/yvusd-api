from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional

from app.services.sources.onchain import OnchainReader
from app.services.strategy_store import StrategyEntry, StrategyStore

MAX_BPS = 10_000
APR_DECIMALS = 18
BPS_TO_APR = 10 ** (APR_DECIMALS - 4)
ONE = 10 ** APR_DECIMALS
OFFCHAIN_TYPES = {
    "looper",
    "morpho-looper",
    "aave-looper",
    "pt-looper",
    "pt-morpho-looper",
    "pt-aave-looper",
    "pt",
}
MORPHO_LOOPER_TYPES = {"morpho", "morpho-looper"}
MORPHO_STRATEGY_TYPES = {"morpho-looper", "pt-morpho-looper"}
DEFAULT_HISTORICAL_WINDOW_SECONDS = 7 * 24 * 60 * 60


@dataclass(frozen=True)
class FeeConfig:
    management_fee: int
    performance_fee: int
    locker_bonus: int


def apr_to_float(value: int) -> float:
    return value / float(ONE)


class YvUsdAprEngine:
    def __init__(self, onchain: OnchainReader, store: StrategyStore) -> None:
        self._onchain = onchain
        self._store = store
        self._custom_cache: Dict[
            tuple[str, str, int, int],
            tuple[Optional[int], Optional[int], Optional[FeeConfig], list[Dict[str, Any]]],
        ] = {}
        self._locked_cache: Dict[tuple[str, str, int, int], int] = {}
        self._custom_inflight: set[tuple[str, str, int, int]] = set()

    async def get_custom_expected_apr(
        self,
        vault_address: str,
        locked_vault_address: Optional[str],
        chain_id: int,
        delta: int = 0,
    ) -> tuple[Optional[int], Optional[int], Optional[FeeConfig], list[Dict[str, Any]]]:
        cache_key = (
            vault_address.lower(),
            (locked_vault_address or "").lower(),
            int(chain_id),
            int(delta),
        )
        cached = self._custom_cache.get(cache_key)
        if cached is not None:
            return cached
        if cache_key in self._custom_inflight:
            return (None, None, None, [])

        self._custom_inflight.add(cache_key)
        try:
            strategies = await self._store.get_strategy_entries(vault_address, chain_id)
            if not strategies:
                result = (None, None, None, [])
                self._custom_cache[cache_key] = result
                return result

            total_assets = await self._onchain.get_vault_total_assets(vault_address, chain_id)
            if total_assets == 0:
                result = (0, 0, FeeConfig(0, 0, 0), [])
                self._custom_cache[cache_key] = result
                return result

            total_apr = 0
            strategy_meta: list[Dict[str, Any]] = []

            for entry in strategies:
                params = await self._onchain.get_vault_strategy_params(
                    vault_address, chain_id, entry.address
                )
                if not params:
                    continue
                current_debt = params.get("current_debt", 0)

                debt_change = (int(delta) * int(current_debt)) // int(total_assets)

                raw_strategy_apr = 0
                net_strategy_apr = 0
                weighted = 0
                strategy_apr = await self._get_strategy_apr(entry, debt_change, chain_id)
                if strategy_apr is not None:
                    raw_strategy_apr = int(strategy_apr)
                    net_strategy_apr = raw_strategy_apr
                    weighted = (raw_strategy_apr * int(current_debt)) // int(total_assets)
                    total_apr += weighted

                strategy_meta.append(
                    {
                        "address": entry.address,
                        "apr_source": entry.apr_source,
                        "offchain": entry.offchain,
                        "meta": self._prune_strategy_meta(entry.meta),
                        "points": entry.points,
                        "apr_raw": int(raw_strategy_apr),
                        "net_apr_raw": int(net_strategy_apr),
                        "weighted_apr_raw": int(weighted),
                        "weight": float(current_debt) / float(total_assets),
                        "debt": int(current_debt),
                    }
                )

            fee_config = await self._get_fee_config(locked_vault_address, chain_id)
            net_apr = self._apply_locked_fees(total_apr, fee_config)
            result = (total_apr, net_apr, fee_config, strategy_meta)
            self._custom_cache[cache_key] = result
            return result
        finally:
            self._custom_inflight.discard(cache_key)

    async def get_locked_expected_apr(
        self,
        vault_address: str,
        locked_vault_address: str,
        chain_id: int,
        delta: int = 0,
    ) -> int:
        cache_key = (
            vault_address.lower(),
            locked_vault_address.lower(),
            int(chain_id),
            int(delta),
        )
        cached = self._locked_cache.get(cache_key)
        if cached is not None:
            return cached

        base_apr, _, fee_config, _ = await self.get_custom_expected_apr(
            vault_address, locked_vault_address, chain_id, 0
        )
        if not base_apr:
            self._locked_cache[cache_key] = 0
            return 0

        total_yvusd_shares = await self._onchain.get_vault_total_supply(vault_address, chain_id)
        if total_yvusd_shares == 0:
            self._locked_cache[cache_key] = 0
            return 0

        locked_shares = await self._onchain.get_erc4626_total_assets(locked_vault_address, chain_id)
        locked_shares = int(locked_shares) + int(delta)
        if locked_shares <= 0:
            self._locked_cache[cache_key] = 0
            return 0

        locker_bonus_bps = 0
        if fee_config:
            locker_bonus_bps = fee_config.locker_bonus
        if not locker_bonus_bps:
            self._locked_cache[cache_key] = 0
            return 0

        locked_ratio = (locked_shares * ONE) // int(total_yvusd_shares)
        if locked_ratio == 0:
            self._locked_cache[cache_key] = 0
            return 0

        bonus_apr = (int(base_apr) * int(locker_bonus_bps)) // MAX_BPS
        bonus_apr = (bonus_apr * ONE) // int(locked_ratio)
        bonus_value = int(bonus_apr)
        self._locked_cache[cache_key] = bonus_value
        return bonus_value

    async def _get_strategy_apr(
        self, entry: StrategyEntry, debt_change: int, chain_id: int
    ) -> Optional[int]:
        strategy_type = str(entry.meta.get("type", "") or "").lower()
        normalized_type = strategy_type.replace("_", "-")
        prefer_offchain = normalized_type in OFFCHAIN_TYPES
        if prefer_offchain:
            offchain_apr = await self._get_offchain_strategy_apr(entry, chain_id)
            if offchain_apr is not None:
                return offchain_apr

        if normalized_type == "cross-chain":
            remote_vault = str(entry.meta.get("remote_vault", "") or "").strip()
            remote_chain_id = entry.meta.get("remote_chain_id")
            try:
                remote_chain_id = int(remote_chain_id) if remote_chain_id is not None else None
            except Exception:
                remote_chain_id = None
            if remote_vault:
                remote_meta = dict(entry.meta.get("remote_meta", {}) or {})
                remote_type = str(
                    entry.meta.get("remote_vault_type") or remote_meta.get("type") or ""
                ).lower()
                remote_type = remote_type.replace("_", "-")
                remote_cfg = self._store.get_strategy_config(remote_vault)
                remote_entry = StrategyEntry(
                    address=remote_vault,
                    active=True,
                    apr_source=str(remote_cfg.get("apr_source", "onchain")).lower(),
                    offchain=dict(remote_cfg.get("offchain", {}) or {}),
                    meta={
                        **(remote_cfg.get("meta", {}) or {}),
                        **remote_meta,
                        **({"type": remote_type} if remote_type else {}),
                    },
                    points=bool(remote_cfg.get("points", False)),
                )
                remote_prefer_offchain = remote_type in OFFCHAIN_TYPES
                if remote_prefer_offchain or remote_entry.apr_source == "offchain":
                    offchain_apr = await self._get_offchain_strategy_apr(
                        remote_entry, int(remote_chain_id or chain_id)
                    )
                    if offchain_apr is not None:
                        return offchain_apr
                if remote_chain_id:
                    remote_apr = await self._onchain.get_strategy_apr(
                        remote_vault, debt_change, int(remote_chain_id)
                    )
                    if remote_apr is not None:
                        return remote_apr

        if entry.apr_source == "offchain":
            offchain_apr = await self._get_offchain_strategy_apr(entry, chain_id)
            if offchain_apr is not None:
                return offchain_apr

        return await self._onchain.get_strategy_apr(entry.address, debt_change, chain_id)

    async def _get_offchain_strategy_apr(
        self, entry: StrategyEntry, chain_id: int
    ) -> Optional[int]:
        cfg = dict(entry.offchain or {})
        mode = str(cfg.get("type", "")).strip().lower().replace("_", "-")
        strategy_type = str(entry.meta.get("type", "") or "").strip().lower().replace("_", "-")
        if not mode and strategy_type in MORPHO_STRATEGY_TYPES:
            mode = "morpho-looper"
        if mode == "static":
            return self._parse_apr(cfg, "apr_raw", "apr")

        if mode == "historical":
            return await self._get_historical_offchain_apr(entry, chain_id, cfg)

        if mode in MORPHO_LOOPER_TYPES:
            return await self._get_morpho_looper_offchain_apr(entry, chain_id, cfg)

        return None

    async def _get_morpho_looper_offchain_apr(
        self, entry: StrategyEntry, chain_id: int, cfg: Dict[str, Any]
    ) -> Optional[int]:
        collateral_apr = self._parse_apr(cfg, "collateral_apr_raw", "collateral_apr")
        if collateral_apr is None:
            collateral_apr = await self._get_collateral_vault_apr(entry, chain_id)
        if collateral_apr is None:
            return None

        borrow_apy = self._parse_apr(cfg, "borrow_apy_raw", "borrow_apy")
        if borrow_apy is None:
            borrow_apy = await self._get_morpho_borrow_apy(entry, chain_id, cfg)
        if borrow_apy is None:
            return None

        leverage_ratio = await self._get_strategy_leverage_ratio(entry, chain_id, cfg)
        if leverage_ratio is None:
            return None
        leverage_ratio = max(int(leverage_ratio), 0)
        borrow_weight = max(0, leverage_ratio - ONE)

        supply_component = (int(collateral_apr) * leverage_ratio) // ONE
        borrow_component = (int(borrow_apy) * borrow_weight) // ONE
        return int(supply_component - borrow_component)

    async def _get_historical_offchain_apr(
        self, entry: StrategyEntry, chain_id: int, cfg: Dict[str, Any]
    ) -> Optional[int]:
        address = str(cfg.get("address") or entry.address or "").strip()
        if not address:
            return None

        window_seconds = self._parse_int(cfg.get("window_seconds"))
        if window_seconds is None or window_seconds <= 0:
            window_seconds = DEFAULT_HISTORICAL_WINDOW_SECONDS

        shares_raw = self._parse_int(cfg.get("shares_raw"))
        if shares_raw is None or shares_raw <= 0:
            shares_raw = ONE

        apr = await self._call_onchain_optional(
            "get_historical_convert_to_assets_apr",
            address,
            chain_id,
            int(window_seconds),
            int(shares_raw),
        )
        if apr is None:
            return None
        return int(apr)

    async def _get_collateral_vault_apr(self, entry: StrategyEntry, chain_id: int) -> Optional[int]:
        meta = dict(entry.meta or {})
        collateral = meta.get("collateral")
        if not isinstance(collateral, dict):
            return None
        collateral_vault = str(collateral.get("address", "") or "").strip()
        if not collateral_vault:
            return None

        hardcoded = await self._get_address_override_apr(collateral_vault, chain_id)
        if hardcoded is not None:
            return int(hardcoded)

        _, net_apr, _, _ = await self.get_custom_expected_apr(
            collateral_vault,
            None,
            chain_id,
            0,
        )
        if net_apr is None:
            return None
        return int(net_apr)

    async def _get_address_override_apr(self, address: str, chain_id: int) -> Optional[int]:
        cfg = self._store.get_strategy_config(address)
        apr_source = str(cfg.get("apr_source", "")).strip().lower()
        offchain = dict(cfg.get("offchain", {}) or {})
        if apr_source != "offchain" or not offchain:
            return None
        mode = str(offchain.get("type", "")).strip().lower().replace("_", "-")
        if mode in MORPHO_LOOPER_TYPES:
            return None

        entry = StrategyEntry(
            address=address,
            active=True,
            apr_source="offchain",
            offchain=offchain,
            meta=dict(cfg.get("meta", {}) or {}),
            points=bool(cfg.get("points", False)),
        )
        return await self._get_offchain_strategy_apr(entry, chain_id)

    async def _get_morpho_borrow_apy(
        self, entry: StrategyEntry, chain_id: int, cfg: Dict[str, Any]
    ) -> Optional[int]:
        market_id = str(cfg.get("market_id") or entry.meta.get("market_id") or "").strip()
        morpho = str(cfg.get("morpho") or entry.meta.get("morpho") or "").strip()

        if not market_id:
            market_id = (
                await self._call_onchain_optional(
                    "get_strategy_market_id", entry.address, chain_id
                )
                or ""
            ).strip()
        if not morpho:
            morpho = (
                await self._call_onchain_optional("get_strategy_morpho", entry.address, chain_id)
                or ""
            ).strip()
        if not market_id or not morpho:
            return None

        return await self._call_onchain_optional(
            "get_morpho_market_borrow_apy", morpho, market_id, chain_id
        )

    async def _get_strategy_leverage_ratio(
        self, entry: StrategyEntry, chain_id: int, cfg: Dict[str, Any]
    ) -> Optional[int]:
        manual = self._parse_int(cfg.get("leverage_ratio_raw"))
        if manual is not None:
            return manual
        leverage_ratio = await self._call_onchain_optional(
            "get_strategy_leverage_ratio", entry.address, chain_id
        )
        if leverage_ratio is None:
            return None
        return int(leverage_ratio)

    def _parse_apr(
        self, cfg: Dict[str, Any], raw_key: str, float_key: str
    ) -> Optional[int]:
        if raw_key in cfg:
            return self._parse_int(cfg.get(raw_key))
        if float_key in cfg:
            try:
                return int(float(cfg.get(float_key)) * ONE)
            except Exception:
                return None
        return None

    def _parse_int(self, value: Any) -> Optional[int]:
        if value is None:
            return None
        try:
            return int(value)
        except Exception:
            return None

    async def _call_onchain_optional(self, method: str, *args: Any) -> Optional[Any]:
        fn = getattr(self._onchain, method, None)
        if not callable(fn):
            return None
        try:
            return await fn(*args)
        except Exception:
            return None

    async def _get_fee_config(
        self, locked_vault_address: Optional[str], chain_id: int
    ) -> FeeConfig:
        if not locked_vault_address:
            return FeeConfig(0, 0, 0)
        raw = await self._onchain.get_locked_fee_config(locked_vault_address, chain_id)
        if not raw:
            return FeeConfig(0, 0, 0)
        return FeeConfig(int(raw[0]), int(raw[1]), int(raw[2]))

    def _apply_locked_fees(self, gross_apr: int, fee_config: FeeConfig) -> int:
        management_fee, performance_fee, locker_bonus = (
            fee_config.management_fee,
            fee_config.performance_fee,
            fee_config.locker_bonus,
        )

        net_apr = int(gross_apr)
        fee_cut = int(performance_fee) + int(locker_bonus)
        if fee_cut:
            net_apr = (net_apr * (MAX_BPS - fee_cut)) // MAX_BPS

        if management_fee:
            net_apr = net_apr - (int(management_fee) * BPS_TO_APR)

        return int(net_apr)

    def _prune_strategy_meta(self, meta: Dict[str, Any]) -> Dict[str, Any]:
        cleaned = dict(meta or {})
        cleaned.pop("asset", None)
        return cleaned
