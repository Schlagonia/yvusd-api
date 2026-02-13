from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, load_service_config
from app.routers.apr import create_router as create_apr_router
from app.routers.health import router as health_router
from app.services.apr_service import AprService
from app.services.data_cache import DataCache

settings = Settings()
service_config = load_service_config(settings.config_path)

apr_service = AprService(settings, service_config.apr)
cache = DataCache(settings.cache_ttl_seconds)

app = FastAPI(title=settings.service_name, version=settings.service_version)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
)


app.include_router(health_router)
if service_config.apr.enabled:
    app.include_router(create_apr_router(apr_service, cache))
