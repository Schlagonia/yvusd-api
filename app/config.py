from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class SourceRef(BaseModel):
    kind: Literal["onchain", "offchain"]
    name: str
    params: Dict[str, Any] = Field(default_factory=dict)


class StrategyConfig(BaseModel):
    id: str
    type: str
    sources: List[SourceRef] = Field(default_factory=list)
    params: Dict[str, Any] = Field(default_factory=dict)


class VaultConfig(BaseModel):
    name: str
    symbol: str
    address: str
    chain_id: int
    strategies: List[StrategyConfig] = Field(default_factory=list)


class AprConfig(BaseModel):
    enabled: bool = True
    vaults: List[VaultConfig] = Field(default_factory=list)
    sources: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    strategy_cache: Dict[str, Any] = Field(default_factory=dict)


class ServiceConfig(BaseModel):
    apr: AprConfig = Field(default_factory=AprConfig)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "local"
    service_name: str = "yvUSD API"
    service_version: str = "0.1.0"
    rpc_url: Optional[str] = None
    cache_ttl_seconds: int = 900
    config_path: str = "config/config.yaml"
    strategy_cache_path: str = "cache/strategies.json"
    strategy_cache_ttl_seconds: int = 3600


def load_service_config(path: str) -> ServiceConfig:
    config_path = Path(path)
    raw = yaml.safe_load(config_path.read_text()) or {}
    return ServiceConfig.model_validate(raw)
