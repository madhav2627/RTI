"""Application configuration loaded from environment variables."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import List

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

logger = logging.getLogger(__name__)


class Config:
    """Central configuration for RTI (Requirement Traceability Intelligence)."""

    APP_NAME = "RTI"
    APP_SUBTITLE = "Requirement Traceability Intelligence"

    # Single source of truth for default Gemini model
    DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

    # Runtime
    DEBUG = os.getenv("FLASK_DEBUG", "false").lower() in ("1", "true", "yes")
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", "5000"))

    # Security
    _env_secret_key = (os.getenv("SECRET_KEY") or os.getenv("FLASK_SECRET_KEY") or "").strip()
    if _env_secret_key.lower().startswith("replace_with_"):
        _env_secret_key = ""
    SECRET_KEY_FROM_ENV = bool(_env_secret_key)
    SECRET_KEY = _env_secret_key or os.urandom(32).hex()

    # Owner cookie settings (per-browser privacy without login)
    OWNER_COOKIE_NAME = "rti_owner"
    OWNER_COOKIE_MAX_AGE = 180 * 24 * 60 * 60  # 180 days

    # CSRF
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600 * 12

    # Rate limiting (in-memory; override via env)
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://").strip() or "memory://"
    RATELIMIT_ANALYSE = os.getenv("RATELIMIT_ANALYSE", "8 per hour;2 per minute").strip() or "8 per hour;2 per minute"
    RATELIMIT_AI_GLOBAL = os.getenv("RATELIMIT_AI_GLOBAL", "60 per hour;200 per day").strip()
    RATELIMIT_SAMPLE = os.getenv("RATELIMIT_SAMPLE", "20 per hour").strip() or "20 per hour"
    RATELIMIT_DEFAULT_POST = os.getenv("RATELIMIT_DEFAULT_POST", "60 per minute").strip() or "60 per minute"

    # Gemini API configuration (never exposed to templates or client JS)
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    GEMINI_MODEL_FALLBACKS = os.getenv("GEMINI_MODEL_FALLBACKS", "").strip()
    GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "low").strip().lower()
    GEMINI_TIMEOUT_SECONDS = int(os.getenv("GEMINI_TIMEOUT_SECONDS", "25"))

    # Database configuration
    DATABASE_PATH = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or os.getenv(
        "DATABASE_PATH",
        str(BASE_DIR / "data" / "rti.db"),
    ).strip()

    # Input validation limits
    MIN_REQUEST_LENGTH = 15
    MAX_REQUEST_LENGTH = 15000
    MAX_PROJECT_NAME_LENGTH = 120
    MAX_FIELD_LENGTH = 2000
    MAX_CONTENT_LENGTH = 1 * 1024 * 1024  # 1 MB max HTTP payload

    # Static assets cache lifetime (1 year; templates append ?v= version hash)
    SEND_FILE_MAX_AGE_DEFAULT = 31536000

    @classmethod
    def get_gemini_api_key(cls) -> str:
        """Read the current Gemini API key from environment (supports test overrides)."""
        return (os.getenv("GEMINI_API_KEY") or "").strip()

    @classmethod
    def get_gemini_model(cls) -> str:
        """Read the current Gemini model name from environment."""
        return (os.getenv("GEMINI_MODEL") or cls.DEFAULT_GEMINI_MODEL).strip() or cls.DEFAULT_GEMINI_MODEL

    @classmethod
    def get_gemini_fallback_models(cls) -> List[str]:
        """Parse comma-separated GEMINI_MODEL_FALLBACKS into a deduplicated ordered list."""
        raw = os.getenv("GEMINI_MODEL_FALLBACKS", cls.GEMINI_MODEL_FALLBACKS) or ""
        primary = cls.get_gemini_model()
        seen = {primary}
        fallbacks: List[str] = []
        for entry in raw.split(","):
            model = entry.strip()
            if model and model not in seen:
                seen.add(model)
                fallbacks.append(model)
        return fallbacks

    @classmethod
    def is_gemini_configured(cls) -> bool:
        """Return True if a non-placeholder Gemini API key is configured."""
        key = cls.get_gemini_api_key()
        if not key:
            return False
        placeholders = {
            "your_gemini_api_key_here",
            "your-api-key-here",
            "replace_with_your_key",
            "changeme",
        }
        return key.lower() not in placeholders
