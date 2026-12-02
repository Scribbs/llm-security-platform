from pydantic_settings import BaseSettings
from typing import List, Union
import os


def _parse_cors(v: Union[str, List[str]]) -> List[str]:
    if isinstance(v, str):
        v = v.strip()
        if v.startswith("["):
            import json
            try:
                return json.loads(v)
            except Exception:
                pass
        return [o.strip() for o in v.split(",") if o.strip()]
    return list(v) if v else []


class Settings(BaseSettings):
    # App
    SECRET_KEY: str = "change-me-in-production-use-openssl-rand-hex-32"
    RESULTS_DIR: str = "/results"
    JOB_TIMEOUT_SECONDS: int = 3600

    # CORS – accepts JSON list or comma-separated string
    CORS_ORIGINS: List[str] = ["http://localhost:3000", "http://localhost:8080", "http://127.0.0.1:3000"]

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://lsap:lsap_secure_pass@postgres:5432/lsap"

    # Redis
    REDIS_URL: str = "redis://redis:6379/0"

    # Keycloak
    KEYCLOAK_URL: str = "http://keycloak:8080"
    KEYCLOAK_REALM: str = "lsap"
    KEYCLOAK_CLIENT_ID: str = "lsap-frontend"
    KEYCLOAK_CLIENT_SECRET: str = ""

    # Optional pre-seeded keys
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""

    class Config:
        env_file = ".env"
        case_sensitive = True

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings):
        # Keep default source order
        return init_settings, env_settings, dotenv_settings, file_secret_settings


# Force-parse CORS after construction so comma-separated env values work
_settings = Settings()
if isinstance(_settings.CORS_ORIGINS, str):
    _settings.CORS_ORIGINS = _parse_cors(_settings.CORS_ORIGINS)
# Also honour BACKEND_CORS_ORIGINS if set
_env_cors = os.getenv("BACKEND_CORS_ORIGINS") or os.getenv("CORS_ORIGINS")
if _env_cors and isinstance(_env_cors, str) and "," in _env_cors:
    _settings.CORS_ORIGINS = _parse_cors(_env_cors)

settings = _settings
