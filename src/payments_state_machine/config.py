"""Settings do adaptador SQLite e da CLI."""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuracao via variaveis `LOJA01_PAYMENTS_*`."""

    model_config = SettingsConfigDict(
        env_prefix="LOJA01_PAYMENTS_", env_file=".env", extra="ignore"
    )

    database_path: str = "payments.db"
    hold_ttl_hours: int = Field(default=168, ge=1, le=720)
    pix_ttl_minutes: int = Field(default=30, ge=1, le=1440)
    boleto_due_days: int = Field(default=3, ge=1, le=90)
