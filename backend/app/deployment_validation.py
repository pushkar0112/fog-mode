"""Deployment-time environment validation for Fog Mode staging.

Run this module before starting the API in a staging deployment:

    python -m app.deployment_validation

It exits with status 0 when the environment is acceptable and status 1 with a
list of problems otherwise. It never prints secret values.
"""

from __future__ import annotations

import sys

from app.core.config import settings


class DeploymentValidationError(RuntimeError):
    """Raised when the staging environment is not safe to start."""


def _errors() -> list[str]:
    problems: list[str] = []

    try:
        settings.validate_runtime()
    except RuntimeError as exc:
        problems.append(str(exc))

    env = settings.app_env.lower()
    if env != "staging":
        problems.append(
            f"APP_ENV must be 'staging' for this deployment (got {settings.app_env!r})."
        )

    if len((settings.auth_secret_key or "").strip()) < 32:
        problems.append("AUTH_SECRET_KEY must be at least 32 characters.")

    if not settings.auth_cookie_secure:
        problems.append("AUTH_COOKIE_SECURE must be true.")

    if settings.auth_allow_demo_fallback:
        problems.append("AUTH_ALLOW_DEMO_FALLBACK must be false.")

    origins = settings.cors_origin_list
    if not origins:
        problems.append("CORS_ORIGINS must contain the exact HTTPS staging origin.")
    for origin in origins:
        if "*" in origin:
            problems.append("CORS_ORIGINS must not contain '*'.")
        if not origin.lower().startswith("https://"):
            problems.append(f"CORS_ORIGINS must use HTTPS: {origin!r}.")
        if "localhost" in origin or "127.0.0.1" in origin:
            problems.append(f"CORS_ORIGINS must not use localhost: {origin!r}.")

    if settings.train_data_provider.lower() != "mock":
        problems.append("TRAIN_DATA_PROVIDER must be 'mock' for initial staging.")
    if (settings.railradar_api_key or "").strip():
        problems.append("RAILRADAR_API_KEY must be empty for initial staging.")

    if settings.monitoring_scheduler_enabled:
        problems.append(
            "MONITORING_SCHEDULER_ENABLED must be false when EventBridge is the scheduler."
        )

    if not settings.sns_outbox_enabled:
        problems.append("SNS_OUTBOX_ENABLED must be true for staging.")

    if len((settings.internal_hmac_secret or "").strip()) < 32:
        problems.append("INTERNAL_HMAC_SECRET must be at least 32 characters.")

    if "sslmode=require" not in (settings.database_url or ""):
        problems.append("DATABASE_URL must include sslmode=require for RDS.")

    if settings.rate_limit_per_minute < 1 or settings.auth_rate_limit_per_minute < 1:
        problems.append("Rate limits must be positive.")

    return problems


def validate_staging_environment() -> None:
    problems = _errors()
    if problems:
        raise DeploymentValidationError(
            "Staging environment validation failed:\n- " + "\n- ".join(problems)
        )


def main() -> int:
    try:
        validate_staging_environment()
    except DeploymentValidationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("Staging environment validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())