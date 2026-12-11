import os

import pytest

from app.core.config import ConfigurationError, resolve_database_url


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


def test_secret_file_takes_precedence_over_environment_value(monkeypatch, tmp_path):
    secret_file = tmp_path / "jwt-secret"
    secret_file.write_text("file-secret-value\n", encoding="utf-8")
    monkeypatch.setenv("JWT_SECRET_KEY_FILE", str(secret_file))
    monkeypatch.setenv("JWT_SECRET_KEY", "environment-secret")

    from app.core.config import read_secret

    assert read_secret("JWT_SECRET_KEY", "JWT_SECRET_KEY_FILE") == "file-secret-value"


def test_missing_secret_file_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DB_PASSWORD_FILE", str(tmp_path / "missing-secret"))

    from app.core.config import read_secret

    with pytest.raises(ConfigurationError):
        read_secret("APP_DB_PASSWORD", "APP_DB_PASSWORD_FILE")
