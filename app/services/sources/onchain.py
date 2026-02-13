from __future__ import annotations

import asyncio
import math
import os
from typing import Any, Dict, Iterable, List, Optional

from web3 import Web3
from web3.middleware import geth_poa_middleware

from app.models import VaultState

ONE = 10**18
SECONDS_PER_YEAR = 31_536_000

VAULT_ABI = [
    {
        "type": "function",
        "name": "totalAssets",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "uint256"}],
    },
    {
        "type": "function",
        "name": "totalSupply",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "uint256"}],
    },
    {
        "type": "function",
        "name": "strategies",
        "stateMutability": "view",
        "inputs": [{"name": "", "type": "address"}],
        "outputs": [
            {"name": "activation", "type": "uint256"},
            {"name": "last_report", "type": "uint256"},
            {"name": "current_debt", "type": "uint256"},
            {"name": "max_debt", "type": "uint256"},
        ],
    },
]

STRATEGY_CHANGED_EVENT_ABI = {
    "type": "event",
    "name": "StrategyChanged",
    "anonymous": False,
    "inputs": [
        {"name": "strategy", "type": "address", "indexed": True},
        {"name": "change_type", "type": "uint256", "indexed": True},
    ],
}

CROSS_CHAIN_STRATEGY_ABI = [
    {
        "type": "function",
        "name": "REMOTE_CHAIN_ID",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "uint256"}],
    },
    {
        "type": "function",
        "name": "REMOTE_COUNTERPART",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "address"}],
    },
    {
        "type": "function",
        "name": "vault",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "address"}],
    },
]

NAME_ABI = [
    {
        "type": "function",
        "name": "name",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "string"}],
    }
]

TARGET_LEVERAGE_ABI = [
    {
        "type": "function",
        "name": "targetLeverageRatio",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "uint256"}],
    }
]

CURRENT_LEVERAGE_RATIO_ABI = [
    {
        "type": "function",
        "name": "getCurrentLeverageRatio",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "uint256"}],
    }
]

MARKET_ID_ABI = [
    {
        "type": "function",
        "name": "marketId",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "bytes32"}],
    }
]

MORPHO_ABI = [
    {
        "type": "function",
        "name": "morpho",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "address"}],
    }
]

ATOKEN_ABI = [
    {
        "type": "function",
        "name": "aToken",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "address"}],
    }
]

PENDLE_ROUTER_ABI = [
    {
        "type": "function",
        "name": "pendleRouter",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "address"}],
    }
]

COLLATERAL_TOKEN_ABI = [
    {
        "type": "function",
        "name": "collateralToken",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "address"}],
    }
]

APR_ORACLE_ABI = [
    {
        "type": "function",
        "name": "getStrategyApr",
        "stateMutability": "view",
        "inputs": [
            {"name": "_strategy", "type": "address"},
            {"name": "_delta", "type": "int256"},
        ],
        "outputs": [{"name": "", "type": "uint256"}],
    }
]

LOCKED_YVUSD_ABI = [
    {
        "type": "function",
        "name": "feeConfig",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [
            {
                "name": "",
                "type": "tuple",
                "components": [
                    {"name": "managementFee", "type": "uint16"},
                    {"name": "performanceFee", "type": "uint16"},
                    {"name": "lockerBonus", "type": "uint16"},
                ],
            }
        ],
    }
]

ERC4626_ABI = [
    {
        "type": "function",
        "name": "totalAssets",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "uint256"}],
    },
    {
        "type": "function",
        "name": "asset",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"name": "", "type": "address"}],
    },
    {
        "type": "function",
        "name": "convertToAssets",
        "stateMutability": "view",
        "inputs": [{"name": "shares", "type": "uint256"}],
        "outputs": [{"name": "", "type": "uint256"}],
    },
]

MORPHO_MARKET_ABI = [
    {
        "type": "function",
        "name": "idToMarketParams",
        "stateMutability": "view",
        "inputs": [{"name": "id", "type": "bytes32"}],
        "outputs": [
            {
                "name": "",
                "type": "tuple",
                "components": [
                    {"name": "loanToken", "type": "address"},
                    {"name": "collateralToken", "type": "address"},
                    {"name": "oracle", "type": "address"},
                    {"name": "irm", "type": "address"},
                    {"name": "lltv", "type": "uint256"},
                ],
            }
        ],
    },
    {
        "type": "function",
        "name": "market",
        "stateMutability": "view",
        "inputs": [{"name": "id", "type": "bytes32"}],
        "outputs": [
            {
                "name": "",
                "type": "tuple",
                "components": [
                    {"name": "totalSupplyAssets", "type": "uint128"},
                    {"name": "totalSupplyShares", "type": "uint128"},
                    {"name": "totalBorrowAssets", "type": "uint128"},
                    {"name": "totalBorrowShares", "type": "uint128"},
                    {"name": "lastUpdate", "type": "uint128"},
                    {"name": "fee", "type": "uint128"},
                ],
            }
        ],
    },
]

MORPHO_IRM_ABI = [
    {
        "type": "function",
        "name": "borrowRateView",
        "stateMutability": "view",
        "inputs": [
            {
                "name": "marketParams",
                "type": "tuple",
                "components": [
                    {"name": "loanToken", "type": "address"},
                    {"name": "collateralToken", "type": "address"},
                    {"name": "oracle", "type": "address"},
                    {"name": "irm", "type": "address"},
                    {"name": "lltv", "type": "uint256"},
                ],
            },
            {
                "name": "market",
                "type": "tuple",
                "components": [
                    {"name": "totalSupplyAssets", "type": "uint128"},
                    {"name": "totalSupplyShares", "type": "uint128"},
                    {"name": "totalBorrowAssets", "type": "uint128"},
                    {"name": "totalBorrowShares", "type": "uint128"},
                    {"name": "lastUpdate", "type": "uint128"},
                    {"name": "fee", "type": "uint128"},
                ],
            },
        ],
        "outputs": [{"name": "", "type": "uint256"}],
    }
]


class OnchainReader:
    def __init__(self, rpc_url: str | None, config: Optional[Dict[str, Any]] = None) -> None:
        self._default_rpc_url = rpc_url
        self._clients: Dict[int, Web3] = {}
        self._chain_rpcs: Dict[int, str] = {}
        self._poa_chains: set[int] = set()
        self._apr_oracle_default: Optional[str] = None
        self._apr_oracle_by_chain: Dict[int, str] = {}

        if config:
            self._default_rpc_url = self._resolve_rpc_url(config, rpc_url)
            self._apr_oracle_default = config.get("apr_oracle_address")
            for chain_id, chain_cfg in (config.get("chains") or {}).items():
                cid = int(chain_id)
                rpc = self._resolve_rpc_url(chain_cfg, None)
                if rpc:
                    self._chain_rpcs[cid] = rpc
                if chain_cfg.get("poa"):
                    self._poa_chains.add(cid)
                oracle_addr = chain_cfg.get("apr_oracle_address")
                if oracle_addr:
                    self._apr_oracle_by_chain[cid] = oracle_addr

        if not self._apr_oracle_default:
            self._apr_oracle_default = os.getenv("APR_ORACLE_ADDRESS")

    async def get_vault_state(self, address: str, chain_id: int) -> VaultState:
        return VaultState(address=address, chain_id=chain_id)

    def get_apr_oracle_address(self, chain_id: int) -> Optional[str]:
        return self._apr_oracle_by_chain.get(chain_id) or self._apr_oracle_default

    def get_client(self, chain_id: int) -> Optional[Web3]:
        if chain_id in self._clients:
            return self._clients[chain_id]
        rpc_url = self._chain_rpcs.get(chain_id) or self._default_rpc_url
        if not rpc_url:
            return None
        client = Web3(Web3.HTTPProvider(rpc_url))
        if chain_id in self._poa_chains:
            client.middleware_onion.inject(geth_poa_middleware, layer=0)
        self._clients[chain_id] = client
        return client

    async def get_latest_block(self, chain_id: int) -> int:
        client = self.get_client(chain_id)
        if client is None:
            return 0
        try:
            return await asyncio.to_thread(lambda: int(client.eth.block_number))
        except Exception:
            return 0

    async def get_strategy_changed_events(
        self,
        vault: str,
        chain_id: int,
        from_block: int,
        to_block: int,
    ) -> List[Dict[str, Any]]:
        if from_block > to_block:
            return []
        contract = self._contract(vault, chain_id, [STRATEGY_CHANGED_EVENT_ABI])
        if contract is None:
            return []
        try:
            logs = await asyncio.to_thread(
                contract.events.StrategyChanged().get_logs,
                fromBlock=int(from_block),
                toBlock=int(to_block),
            )
        except Exception:
            return []

        events: List[Dict[str, Any]] = []
        for log in logs:
            args = log.get("args", {})
            events.append(
                {
                    "strategy": str(args.get("strategy")),
                    "change_type": int(args.get("change_type", 0)),
                    "block_number": int(log.get("blockNumber", 0)),
                }
            )
        return events

    async def get_vault_total_assets(self, vault: str, chain_id: int) -> int:
        contract = self._vault_contract(vault, chain_id)
        if contract is None:
            return 0
        return await self._call_uint(contract.functions.totalAssets().call)

    async def get_vault_total_supply(self, vault: str, chain_id: int) -> int:
        contract = self._vault_contract(vault, chain_id)
        if contract is None:
            return 0
        return await self._call_uint(contract.functions.totalSupply().call)

    async def get_vault_strategy_params(
        self, vault: str, chain_id: int, strategy: str
    ) -> Optional[Dict[str, int]]:
        contract = self._vault_contract(vault, chain_id)
        if contract is None:
            return None
        try:
            params = await asyncio.to_thread(
                contract.functions.strategies(self._checksum(strategy)).call
            )
        except Exception:
            return None
        return {
            "activation": int(params[0]),
            "last_report": int(params[1]),
            "current_debt": int(params[2]),
            "max_debt": int(params[3]),
        }

    async def get_contract_name(self, address: str, chain_id: int) -> Optional[str]:
        contract = self._contract(address, chain_id, NAME_ABI)
        if contract is None:
            return None
        try:
            result = await asyncio.to_thread(contract.functions.name().call)
        except Exception:
            return None
        return str(result)

    async def get_strategy_metadata(self, strategy: str, chain_id: int) -> Dict[str, Any]:
        meta: Dict[str, Any] = {}
        name = await self.get_contract_name(strategy, chain_id)
        meta["name"] = name or str(strategy)

        classification = await self._classify_address(strategy, chain_id, allow_cross_chain=True)
        if classification:
            meta.update(classification)
        if "type" not in meta:
            meta["type"] = "default"
        return meta

    async def _classify_address(
        self, address: str, chain_id: int, allow_cross_chain: bool
    ) -> Dict[str, Any]:
        meta: Dict[str, Any] = {}

        if allow_cross_chain:
            cross = self._cross_chain_contract(address, chain_id)
            if cross is not None:
                remote_chain_id = await self._call_optional_uint(
                    cross.functions.REMOTE_CHAIN_ID().call
                )
                if remote_chain_id is not None:
                    meta["type"] = "cross-chain"
                    meta["remote_chain_id"] = int(remote_chain_id)
                    counterpart = await self._call_optional_address(
                        cross.functions.REMOTE_COUNTERPART().call
                    )
                    if counterpart:
                        meta["remote_counterpart"] = counterpart
                        if int(remote_chain_id) > 0:
                            remote_client = self.get_client(int(remote_chain_id))
                            if remote_client is not None:
                                try:
                                    remote_cross = remote_client.eth.contract(
                                        address=self._checksum(counterpart),
                                        abi=CROSS_CHAIN_STRATEGY_ABI,
                                    )
                                except Exception:
                                    remote_cross = None
                                if remote_cross is not None:
                                    remote_vault = await self._call_optional_address(
                                        remote_cross.functions.vault().call
                                    )
                                    if remote_vault:
                                        meta["remote_vault"] = remote_vault
                                        remote_vault_name = await self.get_contract_name(
                                            remote_vault, int(remote_chain_id)
                                        )
                                        meta["remote_vault_name"] = (
                                            remote_vault_name or remote_vault
                                        )
                                        remote_meta = await self._classify_address(
                                            remote_vault,
                                            int(remote_chain_id),
                                            allow_cross_chain=False,
                                        )
                                        meta["remote_vault_type"] = (
                                            remote_meta.get("type") or "default"
                                        )
                    return meta

        leverage_ratio = await self._probe_uint(
            address, chain_id, TARGET_LEVERAGE_ABI, "targetLeverageRatio"
        )
        if leverage_ratio is not None:
            morpho_addr = await self._probe_address(address, chain_id, MORPHO_ABI, "morpho")
            atoken_addr = await self._probe_address(address, chain_id, ATOKEN_ABI, "aToken")
            pendle_addr = await self._probe_address(
                address, chain_id, PENDLE_ROUTER_ABI, "pendleRouter"
            )
            market_id = await self._probe_bytes32(address, chain_id, MARKET_ID_ABI, "marketId")

            base_type = "looper"
            if morpho_addr is not None:
                base_type = "morpho-looper"
                meta["morpho"] = morpho_addr
                if market_id:
                    meta["market_id"] = market_id
            elif atoken_addr is not None:
                base_type = "aave-looper"
                meta["aToken"] = atoken_addr

            if pendle_addr is not None:
                meta["pendle_router"] = pendle_addr
                meta["type"] = f"pt-{base_type}"
            else:
                meta["type"] = base_type

            collateral_addr = await self._probe_address(
                address, chain_id, COLLATERAL_TOKEN_ABI, "collateralToken"
            )
            if collateral_addr:
                collateral_name = await self.get_contract_name(collateral_addr, chain_id)
                meta["collateral"] = {
                    "address": collateral_addr,
                    "name": collateral_name or collateral_addr,
                }
            return meta

        pendle_addr = await self._probe_address(
            address, chain_id, PENDLE_ROUTER_ABI, "pendleRouter"
        )
        if pendle_addr is not None:
            meta["type"] = "pt"
            meta["pendle_router"] = pendle_addr
        return meta

    async def get_strategy_apr(self, strategy: str, debt_change: int, chain_id: int) -> Optional[int]:
        oracle_address = self.get_apr_oracle_address(chain_id)
        if not oracle_address:
            return None
        contract = self._apr_oracle_contract(oracle_address, chain_id)
        if contract is None:
            return None
        try:
            return await self._call_uint(
                contract.functions.getStrategyApr(self._checksum(strategy), int(debt_change)).call
            )
        except Exception:
            return None

    async def get_remote_strategy_apr(
        self, strategy: str, debt_change: int, chain_id: int
    ) -> Optional[int]:
        cross = self._cross_chain_contract(strategy, chain_id)
        if cross is None:
            return None
        try:
            remote_chain_id = await self._call_uint(cross.functions.REMOTE_CHAIN_ID().call)
        except Exception:
            return None
        if not remote_chain_id:
            return None

        remote_client = self.get_client(int(remote_chain_id))
        if remote_client is None:
            return None

        try:
            counterpart = await asyncio.to_thread(cross.functions.REMOTE_COUNTERPART().call)
            remote_cross = remote_client.eth.contract(
                address=self._checksum(counterpart),
                abi=CROSS_CHAIN_STRATEGY_ABI,
            )
            remote_vault = await asyncio.to_thread(remote_cross.functions.vault().call)
        except Exception:
            return None

        oracle_address = self.get_apr_oracle_address(int(remote_chain_id))
        if not oracle_address:
            return None
        remote_oracle = remote_client.eth.contract(
            address=self._checksum(oracle_address),
            abi=APR_ORACLE_ABI,
        )
        try:
            return await self._call_uint(
                remote_oracle.functions.getStrategyApr(
                    self._checksum(remote_vault), int(debt_change)
                ).call
            )
        except Exception:
            return None

    async def get_locked_fee_config(
        self, locked_vault: str, chain_id: int
    ) -> Optional[tuple[int, int, int]]:
        contract = self._locked_contract(locked_vault, chain_id)
        if contract is None:
            return None
        try:
            result = await asyncio.to_thread(contract.functions.feeConfig().call)
        except Exception:
            return None
        return int(result[0]), int(result[1]), int(result[2])

    async def get_erc4626_total_assets(self, vault: str, chain_id: int) -> int:
        contract = self._erc4626_contract(vault, chain_id)
        if contract is None:
            return 0
        try:
            return await self._call_uint(contract.functions.totalAssets().call)
        except Exception:
            return 0

    async def get_erc4626_asset(self, vault: str, chain_id: int) -> Optional[str]:
        contract = self._erc4626_contract(vault, chain_id)
        if contract is None:
            return None
        try:
            asset = await asyncio.to_thread(contract.functions.asset().call)
        except Exception:
            return None
        return str(asset)

    async def get_historical_convert_to_assets_apr(
        self,
        vault: str,
        chain_id: int,
        window_seconds: int = 604_800,
        shares_raw: int = ONE,
    ) -> Optional[int]:
        shares = int(shares_raw)
        requested_window = int(window_seconds)
        if requested_window <= 0 or shares <= 0:
            return None

        fallback_windows = [
            requested_window,
            min(requested_window, 86_400),
            min(requested_window, 21_600),
            min(requested_window, 3_600),
            min(requested_window, 900),
        ]
        deduped_windows: list[int] = []
        for window in fallback_windows:
            candidate = int(window)
            if candidate <= 0:
                continue
            if candidate in deduped_windows:
                continue
            deduped_windows.append(candidate)

        for window in deduped_windows:
            apr = await self._historical_convert_to_assets_apr_for_window(
                vault, chain_id, window, shares
            )
            if apr is not None:
                return int(apr)
        return None

    async def get_erc4626_convert_to_assets(
        self,
        vault: str,
        chain_id: int,
        shares_raw: int,
        block_identifier: Optional[int] = None,
    ) -> Optional[int]:
        contract = self._erc4626_contract(vault, chain_id)
        if contract is None:
            return None
        call_fn = contract.functions.convertToAssets(int(shares_raw)).call
        if block_identifier is None:
            return await self._call_optional_uint(call_fn)
        return await self._call_optional_uint_at_block(call_fn, int(block_identifier))

    async def get_strategy_market_id(self, strategy: str, chain_id: int) -> Optional[str]:
        return await self._probe_bytes32(strategy, chain_id, MARKET_ID_ABI, "marketId")

    async def get_strategy_morpho(self, strategy: str, chain_id: int) -> Optional[str]:
        return await self._probe_address(strategy, chain_id, MORPHO_ABI, "morpho")

    async def get_strategy_leverage_ratio(self, strategy: str, chain_id: int) -> Optional[int]:
        current = await self._probe_uint(
            strategy, chain_id, CURRENT_LEVERAGE_RATIO_ABI, "getCurrentLeverageRatio"
        )
        if current is not None:
            return int(current)
        target = await self._probe_uint(strategy, chain_id, TARGET_LEVERAGE_ABI, "targetLeverageRatio")
        if target is not None:
            return int(target)
        return None

    async def get_morpho_market_borrow_apy(
        self, morpho: str, market_id: str, chain_id: int
    ) -> Optional[int]:
        market_id_hex = self._normalize_bytes32(market_id)
        if not market_id_hex:
            return None

        morpho_contract = self._morpho_market_contract(morpho, chain_id)
        if morpho_contract is None:
            return None

        try:
            market_params = await asyncio.to_thread(
                morpho_contract.functions.idToMarketParams(market_id_hex).call
            )
            market = await asyncio.to_thread(morpho_contract.functions.market(market_id_hex).call)
        except Exception:
            return None

        try:
            irm = str(market_params[3])
        except Exception:
            return None
        if not irm:
            return None

        irm_contract = self._morpho_irm_contract(irm, chain_id)
        if irm_contract is None:
            return None
        try:
            borrow_rate_per_second = await self._call_optional_uint(
                irm_contract.functions.borrowRateView(tuple(market_params), tuple(market)).call
            )
        except Exception:
            return None
        if borrow_rate_per_second is None:
            return None
        return self._rate_per_second_to_apy_raw(int(borrow_rate_per_second))

    def _vault_contract(self, address: str, chain_id: int):
        return self._contract(address, chain_id, VAULT_ABI)

    def _cross_chain_contract(self, address: str, chain_id: int):
        return self._contract(address, chain_id, CROSS_CHAIN_STRATEGY_ABI)

    def _apr_oracle_contract(self, address: str, chain_id: int):
        return self._contract(address, chain_id, APR_ORACLE_ABI)

    def _locked_contract(self, address: str, chain_id: int):
        return self._contract(address, chain_id, LOCKED_YVUSD_ABI)

    def _erc4626_contract(self, address: str, chain_id: int):
        return self._contract(address, chain_id, ERC4626_ABI)

    def _morpho_market_contract(self, address: str, chain_id: int):
        return self._contract(address, chain_id, MORPHO_MARKET_ABI)

    def _morpho_irm_contract(self, address: str, chain_id: int):
        return self._contract(address, chain_id, MORPHO_IRM_ABI)

    def _contract(self, address: str, chain_id: int, abi: Iterable[Dict[str, Any]]):
        client = self.get_client(chain_id)
        if client is None:
            return None
        try:
            return client.eth.contract(address=self._checksum(address), abi=list(abi))
        except Exception:
            return None

    def _checksum(self, address: str) -> str:
        return Web3.to_checksum_address(address)

    def _resolve_rpc_url(self, config: Dict[str, Any], fallback: Optional[str]) -> Optional[str]:
        if not config:
            return fallback
        if config.get("rpc_url"):
            return str(config.get("rpc_url"))
        env_key = config.get("rpc_url_env")
        if env_key:
            return os.getenv(env_key, fallback or "") or fallback
        return fallback

    async def _call_uint(self, fn) -> int:
        try:
            return int(await asyncio.to_thread(fn))
        except Exception:
            return 0

    async def _call_optional_uint(self, fn) -> Optional[int]:
        try:
            return int(await asyncio.to_thread(fn))
        except Exception:
            return None

    async def _call_optional_uint_at_block(self, fn, block_identifier: int) -> Optional[int]:
        try:
            return int(await asyncio.to_thread(fn, block_identifier=block_identifier))
        except Exception:
            return None

    async def _call_optional_address(self, fn) -> Optional[str]:
        try:
            return str(await asyncio.to_thread(fn))
        except Exception:
            return None

    async def _call_optional_bytes32(self, fn) -> Optional[str]:
        try:
            value = await asyncio.to_thread(fn)
        except Exception:
            return None
        return self._normalize_bytes32(value)

    async def _probe_uint(
        self, address: str, chain_id: int, abi: Iterable[Dict[str, Any]], method: str
    ) -> Optional[int]:
        contract = self._contract(address, chain_id, abi)
        if contract is None:
            return None
        try:
            fn = getattr(contract.functions, method)().call
        except Exception:
            return None
        return await self._call_optional_uint(fn)

    async def _probe_address(
        self, address: str, chain_id: int, abi: Iterable[Dict[str, Any]], method: str
    ) -> Optional[str]:
        contract = self._contract(address, chain_id, abi)
        if contract is None:
            return None
        try:
            fn = getattr(contract.functions, method)().call
        except Exception:
            return None
        return await self._call_optional_address(fn)

    async def _probe_bytes32(
        self, address: str, chain_id: int, abi: Iterable[Dict[str, Any]], method: str
    ) -> Optional[str]:
        contract = self._contract(address, chain_id, abi)
        if contract is None:
            return None
        try:
            fn = getattr(contract.functions, method)().call
        except Exception:
            return None
        return await self._call_optional_bytes32(fn)

    def _normalize_bytes32(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, (bytes, bytearray)):
            raw = bytes(value)
            if len(raw) != 32:
                return None
            return f"0x{raw.hex()}"
        text = str(value).strip()
        if not text.startswith("0x"):
            return None
        body = text[2:]
        if len(body) != 64:
            return None
        return f"0x{body.lower()}"

    def _rate_per_second_to_apy_raw(self, rate_per_second: int) -> int:
        if rate_per_second <= 0:
            return 0

        linear_apr_raw = int(rate_per_second) * SECONDS_PER_YEAR
        try:
            rps = float(rate_per_second) / float(ONE)
            apy = math.expm1(math.log1p(rps) * SECONDS_PER_YEAR)
            if not math.isfinite(apy):
                raise ValueError("non-finite APY")
            return max(0, int(apy * float(ONE)))
        except Exception:
            return max(0, linear_apr_raw)

    async def _get_block(self, chain_id: int, block_number: int) -> Optional[Dict[str, Any]]:
        client = self.get_client(chain_id)
        if client is None:
            return None
        try:
            block = await asyncio.to_thread(client.eth.get_block, int(block_number))
        except Exception:
            return None
        if not block:
            return None
        return dict(block)

    async def _historical_convert_to_assets_apr_for_window(
        self, vault: str, chain_id: int, window_seconds: int, shares_raw: int
    ) -> Optional[int]:
        window = int(window_seconds)
        shares = int(shares_raw)
        if window <= 0 or shares <= 0:
            return None

        latest_block = await self.get_latest_block(chain_id)
        if latest_block <= 0:
            return None

        latest_block_data = await self._get_block(chain_id, latest_block)
        if not latest_block_data:
            return None
        latest_ts = int(latest_block_data.get("timestamp", 0) or 0)
        if latest_ts <= 0:
            return None

        target_ts = latest_ts - window
        if target_ts <= 0:
            return None

        old_block = await self._find_block_at_or_before_timestamp(chain_id, target_ts, latest_block)
        if old_block is None:
            return None

        old_block_data = await self._get_block(chain_id, int(old_block))
        if not old_block_data:
            return None
        old_ts = int(old_block_data.get("timestamp", 0) or 0)
        elapsed = latest_ts - old_ts
        if elapsed <= 0:
            return None

        latest_assets = await self.get_erc4626_convert_to_assets(
            vault,
            chain_id,
            shares,
            block_identifier=int(latest_block),
        )
        old_assets = await self.get_erc4626_convert_to_assets(
            vault,
            chain_id,
            shares,
            block_identifier=int(old_block),
        )
        if latest_assets is None or old_assets is None or old_assets <= 0:
            return None

        try:
            growth_ratio = float(int(latest_assets)) / float(int(old_assets))
            if growth_ratio <= 0:
                return None
            apy = math.pow(growth_ratio, SECONDS_PER_YEAR / float(elapsed)) - 1.0
            return int(apy * float(ONE))
        except Exception:
            return None

    async def _find_block_at_or_before_timestamp(
        self, chain_id: int, target_ts: int, latest_block: int
    ) -> Optional[int]:
        lo = 0
        hi = int(latest_block)
        best: Optional[int] = None
        while lo <= hi:
            mid = (lo + hi) // 2
            block = await self._get_block(chain_id, mid)
            if not block:
                return best
            ts = int(block.get("timestamp", 0) or 0)
            if ts <= int(target_ts):
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        return best
