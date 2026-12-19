"""Configuration chargée depuis les variables d'environnement (.env non versionné)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _chemin(valeur: str) -> str:
    p = Path(valeur)
    return str(p if p.is_absolute() else ROOT / p)


class Settings:
    def __init__(self) -> None:
        self.secret_key: str = os.getenv("SECRET_KEY", "")
        if len(self.secret_key) < 32:
            raise RuntimeError(
                "SECRET_KEY absente ou trop courte (>= 32 caractères). "
                "Copiez .env.example en .env et définissez une valeur aléatoire."
            )
        self.database_path: str = _chemin(os.getenv("DATABASE_PATH", "data/academique.db"))
        self.jwt_algorithm: str = "HS256"
        self.jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))
        self.rate_limit_per_minute: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
        self.risk_rate_limit_per_minute: int = int(os.getenv("RISK_RATE_LIMIT_PER_MINUTE", "30"))
        self.login_max_failures: int = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
        self.max_upload_mb: float = float(os.getenv("MAX_UPLOAD_MB", "2"))
        self.min_group_size: int = int(os.getenv("MIN_GROUP_SIZE", "5"))
        self.model_dir: Path = Path(_chemin(os.getenv("MODEL_DIR", "backend/ai/artifacts")))
        self.log_file: str = _chemin(os.getenv("LOG_FILE", "data/api.log"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
