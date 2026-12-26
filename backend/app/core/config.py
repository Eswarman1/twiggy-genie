import pathlib
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
BACKEND_ENV_PATH = str(pathlib.Path(__file__).resolve().parents[2] / ".env")
class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_ENV_PATH, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )
    APP_NAME: str = "Twiggy Genie API"
    DATABASE_URL: str = "sqlite:///./twiggy_local.db"
    JWT_SECRET_KEY: str = "dev-secret-change-in-production-32-chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    ORDER_SIM_INTERVAL_SECONDS: int = 12
    @property
    def sqlalchemy_database_url(self) -> str:
        url = self.DATABASE_URL.strip()
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://") and "+psycopg" not in url:
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url
    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
@lru_cache
def get_settings() -> Settings:
    return Settings()