import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from sqlalchemy.engine import URL, make_url

load_dotenv(override=False)


class ConfigurationError(RuntimeError):
    """Raised when required application configuration is invalid."""


def read_secret(variable_name: str, file_variable_name: str) -> str | None:
    """Read a secret from a mounted file first, then from its environment variable."""
    secret_file = os.getenv(file_variable_name)
    if secret_file:
        try:
            value = Path(secret_file).read_text(encoding="utf-8").rstrip("\r\n")
        except OSError:
            raise ConfigurationError(
                f"Unable to read secret file configured by {file_variable_name}."
            ) from None
        if not value.strip():
            raise ConfigurationError(
                f"Secret file configured by {file_variable_name} is empty."
            )
        return value

    value = os.getenv(variable_name)
    return value if value else None


def _read_integer(variable_name: str, default: int) -> int:
    raw_value = os.getenv(variable_name)
    if raw_value is None:
        return default
    try:
        return int(raw_value)
    except ValueError:
        raise ConfigurationError(f"{variable_name} must be an integer.") from None


def resolve_database_url(
    purpose: Literal["runtime", "migration"] = "runtime",
) -> URL | None:
    """
    Resolve runtime and migration credentials independently.

    Runtime: DATABASE_URL, or APP_DB_USER + APP_DB_PASSWORD(_FILE).
    Migration: MIGRATION_DATABASE_URL, or POSTGRES_USER + POSTGRES_PASSWORD(_FILE).

    Runtime credentials are never used as a migration fallback.
    """
    if purpose not in {"runtime", "migration"}:
        raise ConfigurationError("Database purpose must be runtime or migration.")

    direct_variable = (
        "DATABASE_URL" if purpose == "runtime" else "MIGRATION_DATABASE_URL"
    )
    direct_url = os.getenv(direct_variable)
    if direct_url:
        try:
            return make_url(direct_url)
        except Exception:
            raise ConfigurationError(
                f"{direct_variable} is not a valid SQLAlchemy database URL."
            ) from None

    if purpose == "migration":
        username = os.getenv("POSTGRES_USER")
        password = read_secret("POSTGRES_PASSWORD", "POSTGRES_PASSWORD_FILE")
    else:
        username = os.getenv("APP_DB_USER")
        password = read_secret("APP_DB_PASSWORD", "APP_DB_PASSWORD_FILE")

    if not username or not password:
        return None

    host = os.getenv("POSTGRES_HOST", "localhost")
    database = os.getenv("POSTGRES_DB", "oujai_db")
    port = _read_integer("POSTGRES_PORT", 5432)
    if not host or not database or not 1 <= port <= 65535:
        raise ConfigurationError(
            "POSTGRES_HOST, POSTGRES_DB, or POSTGRES_PORT is invalid."
        )

    return URL.create(
        drivername="postgresql+psycopg",
        username=username,
        password=password,
        host=host,
        port=port,
        database=database,
    )


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: URL | None
    jwt_secret_key: str | None
    jwt_algorithm: str
    access_token_expire_minutes: int
    cors_allowed_origins: tuple[str, ...]
    db_statement_timeout_ms: int


def load_settings() -> Settings:
    origins = tuple(
        origin.strip()
        for origin in os.getenv(
            "CORS_ALLOWED_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    )
    return Settings(
        app_env=os.getenv("APP_ENV", "development").strip().lower(),
        database_url=resolve_database_url("runtime"),
        jwt_secret_key=read_secret("JWT_SECRET_KEY", "JWT_SECRET_KEY_FILE"),
        jwt_algorithm=os.getenv("JWT_ALGORITHM", "HS256").strip(),
        access_token_expire_minutes=_read_integer(
            "ACCESS_TOKEN_EXPIRE_MINUTES", 30
        ),
        cors_allowed_origins=origins,
        db_statement_timeout_ms=_read_integer("DB_STATEMENT_TIMEOUT_MS", 5000),
    )


def validate_runtime_settings(current: Settings) -> None:
    allowed_environments = {"development", "test", "staging", "production"}
    if current.app_env not in allowed_environments:
        raise ConfigurationError(
            f"APP_ENV must be one of: {', '.join(sorted(allowed_environments))}."
        )
    if current.database_url is None:
        raise ConfigurationError(
            "Database configuration is missing. Set DATABASE_URL or configure "
            "APP_DB_USER with APP_DB_PASSWORD or APP_DB_PASSWORD_FILE."
        )
    is_sqlite = current.database_url.drivername.startswith("sqlite")
    if current.app_env == "test":
        if not is_sqlite:
            raise ConfigurationError("The test environment must use SQLite.")
    elif not current.database_url.drivername.startswith("postgresql"):
        raise ConfigurationError("SQLite is only permitted when APP_ENV=test.")

    if current.app_env != "test":
        if not current.jwt_secret_key or len(current.jwt_secret_key) < 32:
            raise ConfigurationError(
                "JWT_SECRET_KEY must contain at least 32 characters outside tests."
            )
    if current.jwt_algorithm != "HS256":
        raise ConfigurationError("Only HS256 is supported for JWT signing.")
    if current.access_token_expire_minutes <= 0:
        raise ConfigurationError("ACCESS_TOKEN_EXPIRE_MINUTES must be positive.")
    if current.db_statement_timeout_ms <= 0:
        raise ConfigurationError("DB_STATEMENT_TIMEOUT_MS must be positive.")
    if current.app_env in {"staging", "production"} and "*" in current.cors_allowed_origins:
        raise ConfigurationError("Wildcard CORS origins are not allowed in production.")


settings = load_settings()
