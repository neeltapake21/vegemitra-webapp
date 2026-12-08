from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    FRESHKART_ENV: str = "development"
    VEGMITRA_ENV: str = "development"
    SECRET_KEY: str = "vegmitra-dev-secret-change-in-production-2026"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7

    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'vegmitra.db').as_posix()}"

    # Payment Gateway (Razorpay-ready; empty => honest Simulated UPI Demo mode)
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""

    # Location Services (Google Maps Platform: Maps JS + Routes API; empty => labelled dev fallback)
    GOOGLE_MAPS_API_KEY: str = ""
    VITE_GOOGLE_MAPS_API_KEY: str = ""

    # SMS / OTP Provider (twilio | msg91 | disabled -> labelled dev fallback)
    SMS_PROVIDER: str = "disabled"
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_FROM_NUMBER: str = ""
    MSG91_AUTH_KEY: str = ""
    MSG91_TEMPLATE_ID: str = ""

    # Refrigerated Storage & Food-Safety Rules
    STORAGE_TEMP_MIN_C: float = 1.0
    STORAGE_TEMP_MAX_C: float = 5.0
    MAX_STORAGE_DURATION_MINUTES: int = 240

    DEFAULT_SERVICE_RADIUS_KM: float = 12.0
    ASSIGNMENT_EXPIRY_SECONDS: int = 1800
    HANDOVER_OTP_EXPIRY_MINUTES: int = 5
    OTP_EXPIRY_MINUTES: int = 5
    OTP_RESEND_COOLDOWN_SECONDS: int = 30
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Google Gemini API (Backend ONLY — NEVER expose via public endpoints or VITE_*!)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    GEMINI_AGENT_MODE: str = "true"
    AI_OPERATING_MODE: str = "agentic_mode"  # ai_disabled | ai_assisted | agentic_mode | admin_approval_required
    GEMINI_REQUEST_TIMEOUT_SECONDS: int = 25

    # Autonomous Cart Abandonment & Recovery Agent
    CART_RECOVERY_AGENT_ENABLED: bool = True
    CART_ABANDONMENT_MINUTES: int = 30
    CART_FIRST_REMINDER_MINUTES: int = 60
    CART_SECOND_REMINDER_HOURS: int = 24

    @property
    def env_name(self) -> str:
        if self.VEGMITRA_ENV.lower() != "development":
            return self.VEGMITRA_ENV
        return self.FRESHKART_ENV

    @property
    def is_demo_mode(self) -> bool:
        return self.env_name.lower() != "production"

    @property
    def is_razorpay_configured(self) -> bool:
        return bool(self.RAZORPAY_KEY_ID.strip() and self.RAZORPAY_KEY_SECRET.strip())

    @property
    def is_maps_configured(self) -> bool:
        return bool(self.GOOGLE_MAPS_API_KEY.strip())

    @property
    def is_sms_configured(self) -> bool:
        p = self.SMS_PROVIDER.strip().lower()
        if p == "twilio":
            return bool(self.TWILIO_ACCOUNT_SID.strip() and self.TWILIO_AUTH_TOKEN.strip() and self.TWILIO_FROM_NUMBER.strip())
        if p == "msg91":
            return bool(self.MSG91_AUTH_KEY.strip() and self.MSG91_TEMPLATE_ID.strip())
        return False

    @property
    def is_gemini_configured(self) -> bool:
        key = self.GEMINI_API_KEY.strip()
        return bool(key and not key.lower().startswith("your_"))

    @property
    def is_gemini_enabled(self) -> bool:
        return str(self.GEMINI_AGENT_MODE).strip().lower() in {"1", "true", "yes", "on", "agentic_mode", "ai_assisted", "admin_approval_required"}

    @property
    def default_operating_mode(self) -> str:
        raw_mode = str(self.GEMINI_AGENT_MODE).strip().lower()
        if raw_mode in {"false", "0", "no", "off", "ai_disabled"}:
            return "ai_disabled"
        if raw_mode in {"ai_assisted", "agentic_mode", "admin_approval_required"}:
            return raw_mode
        op = self.AI_OPERATING_MODE.strip().lower()
        if op in {"ai_disabled", "ai_assisted", "agentic_mode", "admin_approval_required"}:
            return op
        return "agentic_mode"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
