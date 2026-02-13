from __future__ import annotations

import types
import unittest

from app.services.sources.onchain import OnchainReader


class TestOnchainHistoricalFallback(unittest.IsolatedAsyncioTestCase):
    async def test_historical_apr_tries_smaller_windows_when_needed(self) -> None:
        reader = OnchainReader(None, {})
        calls: list[int] = []

        async def fake_window(self, vault, chain_id, window_seconds, shares_raw):
            calls.append(int(window_seconds))
            if int(window_seconds) == 21600:
                return 123
            return None

        reader._historical_convert_to_assets_apr_for_window = types.MethodType(  # type: ignore[attr-defined]
            fake_window,
            reader,
        )

        value = await reader.get_historical_convert_to_assets_apr(
            "0x0000000000000000000000000000000000000001",
            1,
            604800,
            10**18,
        )

        self.assertEqual(123, value)
        self.assertEqual([604800, 86400, 21600], calls)

    async def test_historical_apr_dedupes_small_window_candidates(self) -> None:
        reader = OnchainReader(None, {})
        calls: list[int] = []

        async def fake_window(self, vault, chain_id, window_seconds, shares_raw):
            calls.append(int(window_seconds))
            return 77

        reader._historical_convert_to_assets_apr_for_window = types.MethodType(  # type: ignore[attr-defined]
            fake_window,
            reader,
        )

        value = await reader.get_historical_convert_to_assets_apr(
            "0x0000000000000000000000000000000000000001",
            1,
            600,
            10**18,
        )

        self.assertEqual(77, value)
        self.assertEqual([600], calls)


if __name__ == "__main__":
    unittest.main()
