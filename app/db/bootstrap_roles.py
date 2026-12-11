import os

import psycopg
from psycopg import sql


def main() -> None:
    admin_url = os.getenv("MIGRATION_DATABASE_URL")
    app_user = os.getenv("APP_DB_USER")
    app_password = os.getenv("APP_DB_PASSWORD")
    migration_owner = os.getenv("POSTGRES_USER")
    if not admin_url or not app_user or not app_password or not migration_owner:
        raise RuntimeError(
            "MIGRATION_DATABASE_URL, POSTGRES_USER, APP_DB_USER, and APP_DB_PASSWORD are required."
        )
    if app_user == migration_owner:
        raise RuntimeError("APP_DB_USER must differ from POSTGRES_USER.")

    dsn = admin_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(dsn, autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (app_user,)
        ).fetchone()
        statement = (
            sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION")
            if exists
            else sql.SQL("CREATE ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION")
        )
        connection.execute(
            statement.format(sql.Identifier(app_user), sql.Literal(app_password))
        )

    print(f"Database runtime role is ready: {app_user}")


if __name__ == "__main__":
    main()
