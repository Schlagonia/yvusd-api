from __future__ import annotations

from fastapi import APIRouter

from app.services.apr_service import AprService
from app.services.data_cache import DataCache


def create_router(apr_service: AprService, cache: DataCache) -> APIRouter:
    router = APIRouter(prefix="/apr", tags=["apr"])

    @router.get("/vaults")
    async def vaults() -> dict:
        return await cache.get_or_refresh(apr_service.get_all_vaults_apr)

    return router
