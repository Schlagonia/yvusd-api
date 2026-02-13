from __future__ import annotations

import unittest

from app.services.apr_logic import YvUsdAprEngine
from app.services.strategy_store import StrategyEntry


class _FakeOnchain:
    def __init__(self) -> None:
        self.oracle_calls: list[tuple[str, int, int]] = []
        self.historical_calls: list[tuple[str, int, int, int]] = []

    async def get_strategy_apr(self, strategy: str, debt_change: int, chain_id: int):
        self.oracle_calls.append((strategy.lower(), int(debt_change), int(chain_id)))
        if chain_id == 42161:
            return 555
        return 987654321

    async def get_historical_convert_to_assets_apr(
        self, vault: str, chain_id: int, window_seconds: int, shares_raw: int
    ):
        self.historical_calls.append(
            (str(vault).lower(), int(chain_id), int(window_seconds), int(shares_raw))
        )
        return int(0.11 * 10**18)


class _FakeStore:
    def __init__(self, configs=None) -> None:
        self._configs = {str(k).lower(): v for k, v in (configs or {}).items()}
        self._entries: dict[tuple[str, int], list[StrategyEntry]] = {}

    def get_strategy_config(self, address: str):
        return dict(self._configs.get(str(address).lower(), {}))

    async def get_strategy_entries(self, vault: str, chain_id: int):
        return list(self._entries.get((str(vault).lower(), int(chain_id)), []))

    def set_strategy_entries(self, vault: str, chain_id: int, entries: list[StrategyEntry]) -> None:
        self._entries[(str(vault).lower(), int(chain_id))] = list(entries)


class _FakeMorphoOnchain(_FakeOnchain):
    def __init__(
        self,
        collateral_vault: str,
        collateral_strategy: str,
        collateral_apr_raw: int,
        borrow_apy_raw: int,
        leverage_ratio_raw: int,
    ) -> None:
        super().__init__()
        self._collateral_vault = collateral_vault.lower()
        self._collateral_strategy = collateral_strategy.lower()
        self._collateral_apr_raw = int(collateral_apr_raw)
        self._borrow_apy_raw = int(borrow_apy_raw)
        self._leverage_ratio_raw = int(leverage_ratio_raw)
        self.borrow_calls: list[tuple[str, str, int]] = []

    async def get_strategy_apr(self, strategy: str, debt_change: int, chain_id: int):
        strategy_key = str(strategy).lower()
        self.oracle_calls.append((strategy_key, int(debt_change), int(chain_id)))
        if strategy_key == self._collateral_strategy:
            return self._collateral_apr_raw
        if chain_id == 42161:
            return 555
        return 987654321

    async def get_vault_total_assets(self, vault: str, chain_id: int) -> int:
        if str(vault).lower() == self._collateral_vault:
            return 100
        return 0

    async def get_vault_strategy_params(self, vault: str, chain_id: int, strategy: str):
        if str(vault).lower() == self._collateral_vault:
            return {
                "activation": 0,
                "last_report": 0,
                "current_debt": 100,
                "max_debt": 100,
            }
        return None

    async def get_locked_fee_config(self, locked_vault: str, chain_id: int):
        return None

    async def get_strategy_market_id(self, strategy: str, chain_id: int):
        return "0x" + ("01" * 32)

    async def get_strategy_morpho(self, strategy: str, chain_id: int):
        return "0x0000000000000000000000000000000000000abc"

    async def get_morpho_market_borrow_apy(self, morpho: str, market_id: str, chain_id: int):
        self.borrow_calls.append((str(morpho).lower(), str(market_id).lower(), int(chain_id)))
        return self._borrow_apy_raw

    async def get_strategy_leverage_ratio(self, strategy: str, chain_id: int):
        return self._leverage_ratio_raw


class TestAprLogicDefaults(unittest.IsolatedAsyncioTestCase):
    async def test_pt_type_uses_static_offchain_when_configured(self) -> None:
        onchain = _FakeOnchain()
        engine = YvUsdAprEngine(onchain, _FakeStore())
        entry = StrategyEntry(
            address="0x123",
            active=True,
            apr_source="onchain",
            offchain={"type": "static", "apr_raw": 42},
            meta={"type": "pt-morpho-looper"},
            points=False,
        )

        apr = await engine._get_strategy_apr(entry, 0, 1)

        self.assertEqual(42, apr)
        self.assertEqual([], onchain.oracle_calls)

    async def test_pt_type_falls_back_to_oracle_when_offchain_empty(self) -> None:
        onchain = _FakeOnchain()
        engine = YvUsdAprEngine(onchain, _FakeStore())
        entry = StrategyEntry(
            address="0x456",
            active=True,
            apr_source="onchain",
            offchain={},
            meta={"type": "pt-morpho-looper"},
            points=False,
        )

        apr = await engine._get_strategy_apr(entry, 0, 1)

        self.assertEqual(987654321, apr)
        self.assertEqual([("0x456", 0, 1)], onchain.oracle_calls)

    async def test_default_type_does_not_use_offchain_without_source_override(self) -> None:
        onchain = _FakeOnchain()
        engine = YvUsdAprEngine(onchain, _FakeStore())
        entry = StrategyEntry(
            address="0x789",
            active=True,
            apr_source="onchain",
            offchain={"type": "static", "apr_raw": 42},
            meta={"type": "default"},
            points=False,
        )

        apr = await engine._get_strategy_apr(entry, 0, 1)

        self.assertEqual(987654321, apr)
        self.assertEqual([("0x789", 0, 1)], onchain.oracle_calls)

    async def test_offchain_source_uses_static_value(self) -> None:
        onchain = _FakeOnchain()
        engine = YvUsdAprEngine(onchain, _FakeStore())
        entry = StrategyEntry(
            address="0xabc",
            active=True,
            apr_source="offchain",
            offchain={"type": "static", "apr": 0.2},
            meta={"type": "default"},
            points=False,
        )

        apr = await engine._get_strategy_apr(entry, 0, 1)

        self.assertEqual(int(0.2 * 10**18), apr)
        self.assertEqual([], onchain.oracle_calls)

    async def test_cross_chain_remote_uses_remote_offchain_static_when_available(self) -> None:
        onchain = _FakeOnchain()
        remote_vault = "0x0000000000000000000000000000000000000999"
        store = _FakeStore(
            {
                remote_vault: {
                    "apr_source": "onchain",
                    "offchain": {"type": "static", "apr_raw": 77},
                    "meta": {},
                    "points": False,
                }
            }
        )
        engine = YvUsdAprEngine(onchain, store)
        entry = StrategyEntry(
            address="0xdef",
            active=True,
            apr_source="onchain",
            offchain={},
            meta={
                "type": "cross-chain",
                "remote_chain_id": 42161,
                "remote_vault": remote_vault,
                "remote_vault_type": "pt-morpho-looper",
            },
            points=False,
        )

        apr = await engine._get_strategy_apr(entry, 0, 1)

        self.assertEqual(77, apr)
        self.assertEqual([], onchain.oracle_calls)

    async def test_cross_chain_remote_falls_back_to_remote_oracle(self) -> None:
        onchain = _FakeOnchain()
        remote_vault = "0x0000000000000000000000000000000000000999"
        store = _FakeStore(
            {
                remote_vault: {
                    "apr_source": "onchain",
                    "offchain": {},
                    "meta": {},
                    "points": False,
                }
            }
        )
        engine = YvUsdAprEngine(onchain, store)
        entry = StrategyEntry(
            address="0x987",
            active=True,
            apr_source="onchain",
            offchain={},
            meta={
                "type": "cross-chain",
                "remote_chain_id": 42161,
                "remote_vault": remote_vault,
                "remote_vault_type": "pt-morpho-looper",
            },
            points=False,
        )

        apr = await engine._get_strategy_apr(entry, 0, 1)

        self.assertEqual(555, apr)
        self.assertEqual([(remote_vault.lower(), 0, 42161)], onchain.oracle_calls)

    async def test_morpho_looper_offchain_uses_collateral_vault_and_borrow_apy(self) -> None:
        collateral_vault = "0x0000000000000000000000000000000000000c01"
        collateral_strategy = "0x0000000000000000000000000000000000000c02"
        onchain = _FakeMorphoOnchain(
            collateral_vault=collateral_vault,
            collateral_strategy=collateral_strategy,
            collateral_apr_raw=int(0.08 * 10**18),
            borrow_apy_raw=int(0.04 * 10**18),
            leverage_ratio_raw=int(2 * 10**18),
        )
        store = _FakeStore()
        store.set_strategy_entries(
            collateral_vault,
            1,
            [
                StrategyEntry(
                    address=collateral_strategy,
                    active=True,
                    apr_source="onchain",
                    offchain={},
                    meta={"type": "default"},
                    points=False,
                )
            ],
        )
        engine = YvUsdAprEngine(onchain, store)
        entry = StrategyEntry(
            address="0x0000000000000000000000000000000000000d01",
            active=True,
            apr_source="onchain",
            offchain={"type": "morpho-looper"},
            meta={
                "type": "morpho-looper",
                "collateral": {"address": collateral_vault},
            },
            points=False,
        )

        apr = await engine._get_strategy_apr(entry, 0, 1)

        self.assertEqual(int(0.12 * 10**18), apr)
        self.assertEqual(
            [("0x0000000000000000000000000000000000000abc", "0x" + ("01" * 32), 1)],
            onchain.borrow_calls,
        )
        self.assertEqual([(collateral_strategy.lower(), 0, 1)], onchain.oracle_calls)

    async def test_historical_offchain_uses_convert_to_assets_growth(self) -> None:
        onchain = _FakeOnchain()
        engine = YvUsdAprEngine(onchain, _FakeStore())
        entry = StrategyEntry(
            address="0x0000000000000000000000000000000000000f01",
            active=True,
            apr_source="offchain",
            offchain={"type": "historical", "window_seconds": 86400, "shares_raw": 10**18},
            meta={"type": "default"},
            points=False,
        )

        apr = await engine._get_strategy_apr(entry, 0, 1)

        self.assertEqual(int(0.11 * 10**18), apr)
        self.assertEqual(
            [("0x0000000000000000000000000000000000000f01", 1, 86400, 10**18)],
            onchain.historical_calls,
        )
        self.assertEqual([], onchain.oracle_calls)

    async def test_morpho_looper_uses_historical_override_for_collateral_address(self) -> None:
        collateral_vault = "0xDBDC1Ef57537E34680B898E1FEBD3D68c7389bCB"
        onchain = _FakeMorphoOnchain(
            collateral_vault=collateral_vault,
            collateral_strategy="0x0000000000000000000000000000000000000c02",
            collateral_apr_raw=int(0.08 * 10**18),
            borrow_apy_raw=int(0.04 * 10**18),
            leverage_ratio_raw=int(2 * 10**18),
        )
        store = _FakeStore(
            {
                collateral_vault: {
                    "apr_source": "offchain",
                    "offchain": {
                        "type": "historical",
                        "window_seconds": 86400,
                        "shares_raw": 10**18,
                    },
                    "meta": {},
                    "points": False,
                }
            }
        )
        engine = YvUsdAprEngine(onchain, store)
        entry = StrategyEntry(
            address="0x5f9DBa2805411a8382FDb4E69d4f2Da8EFaF1F89",
            active=True,
            apr_source="onchain",
            offchain={},
            meta={
                "type": "morpho-looper",
                "collateral": {"address": collateral_vault},
                "morpho": "0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb",
                "market_id": "0x" + ("01" * 32),
            },
            points=False,
        )

        apr = await engine._get_strategy_apr(entry, 0, 1)

        self.assertEqual(int(0.18 * 10**18), apr)
        self.assertEqual(
            [(collateral_vault.lower(), 1, 86400, 10**18)],
            onchain.historical_calls,
        )
        self.assertEqual(
            [("0xbbbbbbbbbb9cc5e90e3b3af64bdaf62c37eeffcb", "0x" + ("01" * 32), 1)],
            onchain.borrow_calls,
        )


if __name__ == "__main__":
    unittest.main()
