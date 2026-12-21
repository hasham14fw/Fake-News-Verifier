"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve project directories relative to this file so scripts work from any CWD.
BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parent
DATA_DIR = ROOT_DIR / "data"
ARTIFACTS_DIR = BACKEND_DIR / "artifacts"
MODELS_DIR = ARTIFACTS_DIR / "models"


class Settings(BaseSettings):
    """Centralized configuration backed by .env without hardcoded secrets."""

    app_name: str = "SmartVerifier Fake News API"
    model_version: str = "v2.0.0"

    # MongoDB connection settings
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "fake_news_verifier"
    allow_inmemory_db_fallback: bool = False

    # JWT authentication settings (override JWT_SECRET_KEY in .env before production)
    jwt_secret_key: str = "change-me-in-env-dev-secret-key-please"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    # Allowed frontend origin(s) for CORS
    frontend_url: str = "http://localhost:3000"

    # Gemini AI Analyst Chatbot settings
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins(self) -> List[str]:
        # Allow comma-separated origins in FRONTEND_URL and strip trailing slashes to match browser Origin headers.
        return [origin.strip().rstrip("/") for origin in self.frontend_url.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance so env vars are parsed once."""
    return Settings()
