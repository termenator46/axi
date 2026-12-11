from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, RedisDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AXI_", extra="ignore")
    environment: Literal["local", "test", "production"] = "local"
    database_url: SecretStr | None = None
    redis_url: SecretStr | None = None
    secret_dir: Path = Path("/run/axi")
    cookie_secure: bool = False
    session_seconds: int = Field(default=3600, ge=60, le=86400)
    login_limit: int = Field(default=12, ge=1, le=100)
    worker_poll_seconds: float = Field(default=1, ge=0.1, le=30)

    @model_validator(mode="after")
    def validate_settings(self) -> "Settings":
        if self.environment == "production" and not self.cookie_secure:
            raise ValueError("Production requires secure cookies")
        if self.database_url:
            url = PostgresDsn(self.database_url.get_secret_value())
            if url.scheme != "postgresql+psycopg":
                raise ValueError("Use the postgresql+psycopg driver")
        if self.redis_url:
            RedisDsn(self.redis_url.get_secret_value())
        return self

    def database(self, migration: bool = False) -> str:
        if self.database_url:
            return self.database_url.get_secret_value()
        role = "axi_owner" if migration else "axi_app"
        password = (self.secret_dir / role / "value").read_text().strip()
        return URL.create(
            "postgresql+psycopg", username=role, password=password, host="postgres", database="axi"
        ).render_as_string(hide_password=False)

    def cache(self) -> str:
        if self.redis_url:
            return self.redis_url.get_secret_value()
        password = (self.secret_dir / "redis_password" / "value").read_text().strip()
        return f"redis://:{password}@redis:6379/0"
