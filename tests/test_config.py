import pytest
from sqlalchemy.engine import make_url

from app.core.config import (
    ConfigurationError,
    Settings,
    read_secret,
    resolve_database_url,
    validate_runtime_settings,
)


def test_runtime_database_url_is_not_used_for_migrations(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.delenv("POSTGRES_USER", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.delenv("POSTGRES_PASSWORD_FILE", raising=False)

    runtime_url = resolve_database_url("runtime")
    migration_url = resolve_database_url("migration")

    assert runtime_url is not None
    assert runtime_url.drivername == "sqlite+pysqlite"
    assert migration_url is None


def test_migration_database_url_is_used_explicitly(monkeypatch):
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+psycopg://migration_user:migration_password@localhost:5432/oujai_db",
    )
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://runtime_user:runtime_password@localhost:5432/oujai_db",
    )

    url = resolve_database_url("migration")

    assert url is not None
    assert url.username == "migration_user"
    assert url.password == "migration_password"


def test_migration_url_can_be_built_from_owner_secret_file(monkeypatch, tmp_path):
    password_file = tmp_path / "owner-password"
    password_file.write_text("owner-secret-value\n", encoding="utf-8")
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.setenv("POSTGRES_USER", "oujai_owner")
    monkeypatch.setenv("POSTGRES_PASSWORD_FILE", str(password_file))
    monkeypatch.setenv("POSTGRES_HOST", "postgres")
    monkeypatch.setenv("POSTGRES_DB", "oujai_db")
    monkeypatch.setenv("POSTGRES_PORT", "5432")

    url = resolve_database_url("migration")

    assert url is not None
    assert url.username == "oujai_owner"
    assert url.password == "owner-secret-value"
    assert url.host == "postgres"
    assert url.database == "oujai_db"


def test_runtime_url_can_be_built_from_app_secret_file(monkeypatch, tmp_path):
    password_file = tmp_path / "app-password"
    password_file.write_text("app-secret-value\n", encoding="utf-8")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("APP_DB_USER", "oujai_app")
    monkeypatch.setenv("APP_DB_PASSWORD_FILE", str(password_file))
    monkeypatch.setenv("POSTGRES_HOST", "postgres")
    monkeypatch.setenv("POSTGRES_DB", "oujai_db")
    monkeypatch.setenv("POSTGRES_PORT", "5432")

    url = resolve_database_url("runtime")

    assert url is not None
    assert url.username == "oujai_app"
    assert url.password == "app-secret-value"
    assert url.host == "postgres"


def test_secret_file_takes_precedence_over_environment_value(monkeypatch, tmp_path):
    secret_file = tmp_path / "jwt-secret"
    secret_file.write_text("file-secret-value\n", encoding="utf-8")
    monkeypatch.setenv("JWT_SECRET_KEY_FILE", str(secret_file))
    monkeypatch.setenv("JWT_SECRET_KEY", "environment-secret")

    assert read_secret("JWT_SECRET_KEY", "JWT_SECRET_KEY_FILE") == "file-secret-value"


def test_missing_secret_file_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DB_PASSWORD_FILE", str(tmp_path / "missing-secret"))

    with pytest.raises(ConfigurationError):
        read_secret("APP_DB_PASSWORD", "APP_DB_PASSWORD_FILE")


def test_sqlite_is_rejected_outside_test_environment():
    settings = Settings(
        app_env="production",
        database_url=resolve_database_url("runtime"),
        jwt_secret_key="a-production-secret-that-is-at-least-32-characters",
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
        cors_allowed_origins=("https://frontend.example",),
        db_statement_timeout_ms=5000,
    )
    with pytest.raises(ConfigurationError, match="SQLite is only permitted"):
        validate_runtime_settings(settings)


def test_non_hs256_jwt_algorithm_is_rejected():
    settings = Settings(
        app_env="development",
        database_url=make_url("postgresql+psycopg://app:secret@localhost:5432/oujai_db"),
        jwt_secret_key="a-development-secret-that-is-at-least-32-characters",
        jwt_algorithm="HS512",
        access_token_expire_minutes=30,
        cors_allowed_origins=("http://localhost:5173",),
        db_statement_timeout_ms=5000,
    )
    with pytest.raises(ConfigurationError, match="Only HS256"):
        validate_runtime_settings(settings)
