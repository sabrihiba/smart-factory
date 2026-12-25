"""Configuration du backend local configurable par variables d'environnement."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class BackendSettings:
    database_url: str
    database_schema: str | None
    port: int
    cors_origins: tuple[str, ...]

    @classmethod
    def from_env(cls) -> BackendSettings:
        raw_schema = os.getenv("DATABASE_SCHEMA", "").strip()
        raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173")
        origins = tuple(
            origin.strip() for origin in raw_origins.split(",") if origin.strip()
        )
        raw_url = os.getenv("DATABASE_URL", "").strip()
        return cls(
            database_url=raw_url or "sqlite:///./smart_factory.db",
            database_schema=raw_schema or None,
            port=int(os.getenv("BACKEND_PORT", "8000") or "8000"),
            cors_origins=origins or ("http://localhost:5173",),
        )
