import json
from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Union
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "SATIM Payment Anomaly Intelligence"
    debug: bool = False
    api_prefix: str = "/api"

    # Paths resolved relative to PROJECT_ROOT
    project_root: Path = PROJECT_ROOT
    db_path: Path = PROJECT_ROOT / "data" / "processed" / "satim.db"
    schema_path: Path = PROJECT_ROOT / "schema_sqlite.sql"
    config_seed_path: Path = PROJECT_ROOT / "config_seed.sql"
    ai_export_dir: Path = PROJECT_ROOT / "data" / "processed" / "db"
    raw_dir: Path = PROJECT_ROOT / "data" / "raw"
    anomaly_type_map_path: Path = PROJECT_ROOT / "config" / "anomaly_type_map.json"

    # SQLAlchemy connection string
    database_url: Optional[str] = None

    # Ask the Dashboard Chatbot (E2)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    local_llm_url: str = "http://localhost:11434"
    local_llm_model: str = "qwen2.5:3b"
    chat_mode: str = "hybrid"

    cors_origins: Union[List[str], str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Union[List[str], str]) -> List[str]:
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                try:
                    return json.loads(value)
                except Exception:
                    pass
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    def get_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{self.db_path.as_posix()}"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
