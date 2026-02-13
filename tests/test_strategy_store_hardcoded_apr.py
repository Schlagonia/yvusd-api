from __future__ import annotations

import tempfile
import unittest

from app.services.strategy_store import StrategyStore


class TestStrategyStoreHardcodedApr(unittest.TestCase):
    def test_scalar_hardcoded_apr_forces_offchain_static(self) -> None:
        address = "0x0000000000000000000000000000000000000abc"
        with tempfile.TemporaryDirectory() as tmp:
            store = StrategyStore(
                f"{tmp}/strategies.json",
                3600,
                None,  # type: ignore[arg-type]
                {"hardcoded_aprs": {address: 0.1234}},
            )

            cfg = store.get_strategy_config(address)

            self.assertEqual("offchain", cfg["apr_source"])
            self.assertEqual({"type": "static", "apr": 0.1234}, cfg["offchain"])

    def test_apr_raw_hardcoded_apr_uses_raw_value(self) -> None:
        address = "0x0000000000000000000000000000000000000def"
        with tempfile.TemporaryDirectory() as tmp:
            store = StrategyStore(
                f"{tmp}/strategies.json",
                3600,
                None,  # type: ignore[arg-type]
                {"hardcoded_aprs": {address: {"apr_raw": 42000000000000000}}},
            )

            cfg = store.get_strategy_config(address)

            self.assertEqual("offchain", cfg["apr_source"])
            self.assertEqual(
                {"type": "static", "apr_raw": 42000000000000000},
                cfg["offchain"],
            )

    def test_historical_hardcoded_apr_sets_historical_mode(self) -> None:
        address = "0x0000000000000000000000000000000000000aaa"
        with tempfile.TemporaryDirectory() as tmp:
            store = StrategyStore(
                f"{tmp}/strategies.json",
                3600,
                None,  # type: ignore[arg-type]
                {
                    "hardcoded_aprs": {
                        address: {
                            "type": "historical",
                            "window_seconds": 86400,
                            "shares_raw": 10**18,
                        }
                    }
                },
            )

            cfg = store.get_strategy_config(address)

            self.assertEqual("offchain", cfg["apr_source"])
            self.assertEqual(
                {"type": "historical", "window_seconds": 86400, "shares_raw": 10**18},
                cfg["offchain"],
            )

    def test_explicit_offchain_type_maps_to_static(self) -> None:
        address = "0x0000000000000000000000000000000000000bbb"
        with tempfile.TemporaryDirectory() as tmp:
            store = StrategyStore(
                f"{tmp}/strategies.json",
                3600,
                None,  # type: ignore[arg-type]
                {"hardcoded_aprs": {address: {"type": "offchain", "apr": 0.07}}},
            )

            cfg = store.get_strategy_config(address)

            self.assertEqual("offchain", cfg["apr_source"])
            self.assertEqual({"type": "static", "apr": 0.07}, cfg["offchain"])


if __name__ == "__main__":
    unittest.main()
