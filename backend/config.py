"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central settings for CommitSherlock backend."""

    model_config = SettingsConfigDict(
        env_file=("key.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    max_tool_calls: int = 12
    max_repo_size_mb: int = 200
    max_file_size_bytes: int = 512 * 1024  # 512 KB
    max_file_count: int = 2500
    max_clone_timeout_seconds: int = 120
    max_git_depth: int = 200

    embedding_model: str = "all-MiniLM-L6-v2"

    sqlite_db_path: str = "data/commitsherlock.db"
    temp_clone_dir: str = "data/tmp_repos"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    github_token: str = ""

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_db_path(self) -> Path:
        path = Path(self.sqlite_db_path)
        if not path.is_absolute():
            path = Path(os.getcwd()) / path
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def resolved_temp_dir(self) -> Path:
        path = Path(self.temp_clone_dir)
        if not path.is_absolute():
            path = Path(os.getcwd()) / path
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
