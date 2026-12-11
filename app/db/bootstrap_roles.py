import os

import psycopg
from psycopg import sql

from app.core.config import read_secret, resolve_database_url


def main() -> None:
    admin_url = resolve_database_url("migration")
    app_user = os.getenv("APP_DB_USER")
    app_password = read_secret("APP_DB_PASSWORD", "APP_DB_PASSWORD_FILE")
    migration_owner = os.getenv("POSTGRES_USER")

    if admin_url is None or not app_user or not app_password or not migration_owner:
        raise RuntimeError(
            "Migration credentials, POSTGRES_USER, APP_DB_USER, and "
            "APP_DB_PASSWORD or APP_DB_PASSWORD_FILE are required."
        )
    if app_user == migration_owner:
        raise RuntimeError("APP_DB_USER must differ from POSTGRES_USER.")

    dsn = admin_url.render_as_string(hide_password=False).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    with psycopg.connect(dsn, autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (app_user,)
        ).fetchone()
        statement = (
            sql.SQL(
                "ALTER ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB "
                "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
            )
            if exists
            else sql.SQL(
                "CREATE ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB "
                "NOCREATEROLE NOREPLICATION"
            )
        )
        connection.execute(
            statement.format(sql.Identifier(app_user), sql.Literal(app_password))
        )

    print(f"Database runtime role is ready: {app_user}")


if __name__ == "__main__":
    main()
