"""Environment-driven settings for the AEGIS 360 API."""

from functools import lru_cache
from pathlib import Path
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET_PLACEHOLDER = "dev-only-change-before-production"


class Settings(BaseSettings):
    """Validated runtime configuration loaded from environment variables."""

    app_name: str = Field(default="AEGIS 360 API", alias="AEGIS_APP_NAME")
    app_version: str = "1.0.0"
    environment: str = Field(default="development", alias="AEGIS_ENV")
    serve_static: bool = Field(default=False, alias="AEGIS_SERVE_STATIC")
    static_dir: Path = Field(default=Path("apps/web/dist"), alias="AEGIS_STATIC_DIR")
    cors_origins_raw: str = Field(
        default="http://127.0.0.1:5173,http://localhost:5173",
        alias="AEGIS_CORS_ORIGINS",
    )
    auth_secret: str = Field(
        default=_DEV_SECRET_PLACEHOLDER,
        alias="AEGIS_AUTH_SECRET",
    )
    token_ttl_minutes: int = Field(default=240, ge=5, le=1440, alias="AEGIS_TOKEN_TTL_MINUTES")
    db_path: Path = Field(default=Path("data/aegis360.db"), alias="AEGIS_DB_PATH")
    upload_dir: Path = Field(default=Path("uploads"), alias="AEGIS_UPLOAD_DIR")
    output_dir: Path = Field(default=Path("outputs"), alias="AEGIS_OUTPUT_DIR")
    max_upload_bytes: int = Field(
        default=50 * 1024 * 1024,
        ge=1024,
        le=500 * 1024 * 1024,
        alias="AEGIS_MAX_UPLOAD_BYTES",
    )
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    gemini_vision_model: str = Field(default="gemini-4-hydrogen", alias="AEGIS_GEMINI_MODEL")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @model_validator(mode="after")
    def validate_production_secret(self) -> "Settings":
        """Reject placeholder signing secrets when running in production."""
        if self.environment.lower() == "production" and (
            self.auth_secret == _DEV_SECRET_PLACEHOLDER or len(self.auth_secret) < 32
        ):
            raise ValueError(
                "AEGIS_AUTH_SECRET must be at least 32 characters and non-default in production."
            )
        return self

    @property
    def cors_origins(self) -> list[str]:
        """Parse comma-separated allowed origins without permitting wildcards."""
        origins = [item.strip() for item in self.cors_origins_raw.split(",") if item.strip()]
        return [origin for origin in origins if origin != "*"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
