from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    feed_password: str = Field(default="changeme")
    feed_db_path: str = Field(default="~/feed/feed.db")

    ollama_host: str = Field(default="http://127.0.0.1:11434")
    ollama_model: str = Field(default="deepseek-r1:8b")

    supabase_url: str = Field(default="")
    supabase_key: str = Field(default="")

    feed_cors_origins: str = Field(default="http://localhost:5173")

    @property
    def db_path(self) -> Path:
        return Path(self.feed_db_path).expanduser()

    @property
    def sqlite_url(self) -> str:
        return f"sqlite:///{self.db_path}"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.feed_cors_origins.split(",") if o.strip()]

    @property
    def supabase_enabled(self) -> bool:
        return bool(self.supabase_url and self.supabase_key)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
