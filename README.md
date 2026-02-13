# yvUSD API (Python)

Generic yvUSD API. APR is the first component.

## Endpoints
- `GET /health` — status and timestamp.
- `GET /apr/vaults` — APR payload for configured vaults.

## Quick start
```bash
cd yvusd-api
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export ETH_RPC_URL="https://..."
uvicorn app.main:app --reload
```

## Config
- Service config: `config/config.yaml`.
- RPC envs: `ETH_RPC_URL`, `ARB_RPC_URL`, `KAT_RPC_URL` (add more chains the same way).
- Strategy cache config lives under `apr.strategy_cache`.
- Hardcode per-strategy APRs under `apr.strategy_cache.hardcoded_aprs`.

```yaml
apr:
  strategy_cache:
    hardcoded_aprs:
      "0xYourStrategyAddress":
        type: offchain
        apr: 0.15
      "0xAnotherStrategyAddress":
        apr_raw: 150000000000000000
      "0xHistoricalAddress":
        type: historical
        window_seconds: 604800
        shares_raw: 1000000000000000000
```

## Strategy cache
- APR reads use cached strategies only. No syncing at request time.
- Run the sync script when you want to refresh.
- Sync also hydrates onchain metadata (name, type, remote chain info, collateral, asset).

```bash
.venv/bin/python scripts/strategy_sync.py
```

## Strategy metadata
On sync, strategies are classified onchain:
- `REMOTE_CHAIN_ID` → cross-chain. Store `REMOTE_COUNTERPART`, remote `vault()`, and remote vault name/type (one hop).
- `targetLeverageRatio` → looper. `morpho()` vs `aToken()` picks the flavor. `pendleRouter()` adds `pt-`. `collateralToken()` is cached.
- `pendleRouter()` only → `pt`.
- Otherwise default.

Strategy and vault `name()` are cached on first discovery.

## APR behavior
- Responses are decimal APRs; raw 1e18 values live in component `meta`.
- Strategies with zero debt are still listed with `weighted_apr_raw = 0`.
- Looper/PT types try offchain APR first, then fall back to oracle.
- Offchain `static` mode supports `apr` / `apr_raw`.
- Offchain `historical` mode computes APY from ERC4626 `convertToAssets(shares_raw)` growth over `window_seconds`.
- Offchain `morpho-looper` mode computes net APR from collateral vault expected APR and current Morpho market borrow APY.
- No APR caps or floors.
- yvUSD exposes the underlying asset at `meta.asset`; strategies do not.
