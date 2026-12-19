"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven settings.

    Values are intentionally explicit so the risk engine never relies on
    implicit assumptions. All thresholds are configurable.
    """

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Fog Mode API"
    app_version: str = "0.1.0"
    app_env: str = "development"
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://fogmode:fogmode@localhost:5432/fogmode"
    test_database_url: str = "postgresql+psycopg://fogmode:fogmode@localhost:5432/fogmode_test"

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    rate_limit_per_minute: int = 240
    auth_rate_limit_per_minute: int = 20

    # Authentication & JWT settings.
    auth_secret_key: str = ""
    auth_access_token_minutes: int = 15
    auth_refresh_token_days: int = 7
    auth_allow_demo_fallback: bool = True
    auth_cookie_secure: bool = False

    # AI travel companion (M6). Bedrock is used only when COMPANION_PROVIDER=bedrock or
    # when COMPANION_PROVIDER=auto and AWS credentials are visible. Otherwise the
    # deterministic assistant is used and labelled as non-generative.
    companion_provider: str = "auto"
    bedrock_region: str = "us-east-1"
    bedrock_model_id: str = "amazon.nova-lite-v1:0"
    companion_max_message_chars: int = 1200
    companion_max_history_turns: int = 6
    companion_bedrock_connect_timeout_seconds: float = 3.0
    companion_bedrock_read_timeout_seconds: float = 20.0

    train_data_provider: str = "mock"
    train_data_api_key: str | None = None
    train_data_api_base_url: str | None = None

    # RailRadar live provider configuration (optional; unused in mock mode).
    railradar_api_key: str | None = None
    railradar_base_url: str = "https://api.railradar.in"
    railradar_timeout_seconds: float = 10.0
    railradar_schedule_cache_ttl_seconds: int = 86400
    railradar_poll_interval_seconds: int = 900
    railradar_monthly_request_limit: int = 500
    railradar_minute_request_limit: int = 30
    railradar_emergency_reserve: int = 25
    railradar_fallback_to_mock: bool = False

    # Automatic background journey monitoring scheduler
    monitoring_scheduler_enabled: bool = True
    monitoring_cycle_interval_seconds: int = 300
    monitoring_far_interchange_hours: float = 6.0
    monitoring_far_poll_interval_seconds: int = 3600

    # AWS integration: internal HMAC endpoint and durable SNS outbox.
    internal_hmac_secret: str = ""
    internal_hmac_max_skew_seconds: int = 300
    internal_event_stale_seconds: int = 600
    sns_outbox_enabled: bool = False
    sns_outbox_max_attempts: int = 5
    sns_outbox_claim_lease_seconds: int = 60
    sns_outbox_batch_limit: int = 50

    # Risk engine thresholds (minutes / seconds). See docs/RISK_ENGINE.md.
    risk_caution_buffer_minutes: float = 20.0
    risk_high_risk_buffer_minutes: float = 5.0
    risk_safety_buffer_minutes: float = 8.0
    risk_boarding_cutoff_minutes: int = 10
    risk_fresh_data_seconds: int = 300
    risk_stale_data_seconds: int = 900
    risk_min_safe_confidence: float = 0.55

    # Demo identity. There is no production authentication in this build.
    demo_user_email: str = "demo@fogmode.local"
    demo_user_name: str = "Demo Passenger"

    demo_station_timezone: str = "Asia/Kolkata"
    default_transfer_minutes: int = 12
    default_minimum_transfer_minutes: int = 5

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_development(self) -> bool:
        return self.app_env.lower() in {"development", "test", "local"}

    def validate_runtime(self) -> None:
        env = self.app_env.lower()
        if env not in {"development", "test", "local", "staging", "production"}:
            raise RuntimeError(f"Unsupported APP_ENV={self.app_env!r}.")
        if env == "production":
            if len((self.auth_secret_key or "").strip()) < 32:
                raise RuntimeError(
                    "AUTH_SECRET_KEY must be at least 32 characters when APP_ENV=production."
                )
            if not self.auth_cookie_secure:
                raise RuntimeError("AUTH_COOKIE_SECURE must be true when APP_ENV=production.")
            if self.auth_allow_demo_fallback:
                raise RuntimeError(
                    "AUTH_ALLOW_DEMO_FALLBACK must be false when APP_ENV=production."
                )
            if "*" in self.cors_origin_list:
                raise RuntimeError("CORS_ORIGINS must not contain '*' in production.")
        if self.internal_hmac_secret.strip() and len(self.internal_hmac_secret.strip()) < 32:
            raise RuntimeError("INTERNAL_HMAC_SECRET must be at least 32 characters when set.")
        if self.sns_outbox_max_attempts < 1:
            raise RuntimeError("SNS_OUTBOX_MAX_ATTEMPTS must be at least 1.")
        if self.sns_outbox_claim_lease_seconds < 10:
            raise RuntimeError("SNS_OUTBOX_CLAIM_LEASE_SECONDS must be at least 10.")
        if self.sns_outbox_batch_limit < 1:
            raise RuntimeError("SNS_OUTBOX_BATCH_LIMIT must be at least 1.")

    @property
    def risk_thresholds(self) -> dict[str, float | int]:
        """Public, explainable view of the active risk thresholds."""
        return {
            "caution_buffer_minutes": self.risk_caution_buffer_minutes,
            "high_risk_buffer_minutes": self.risk_high_risk_buffer_minutes,
            "safety_buffer_minutes": self.risk_safety_buffer_minutes,
            "boarding_cutoff_minutes": self.risk_boarding_cutoff_minutes,
            "fresh_data_seconds": self.risk_fresh_data_seconds,
            "stale_data_seconds": self.risk_stale_data_seconds,
            "min_safe_confidence": self.risk_min_safe_confidence,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
