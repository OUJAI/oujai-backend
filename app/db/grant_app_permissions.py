import os

import psycopg
from psycopg import sql


def main() -> None:
    admin_url = os.getenv("MIGRATION_DATABASE_URL")
    app_user = os.getenv("APP_DB_USER")
    migration_owner = os.getenv("POSTGRES_USER")
    if not admin_url or not app_user or not migration_owner:
        raise RuntimeError(
            "MIGRATION_DATABASE_URL, APP_DB_USER, and POSTGRES_USER are required."
        )

    dsn = admin_url.replace("postgresql+psycopg://", "postgresql://", 1)
    app_role = sql.Identifier(app_user)
    owner_role = sql.Identifier(migration_owner)

    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(app_role)
        )
        connection.execute(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE, DELETE "
                "ON ALL TABLES IN SCHEMA public TO {}"
            ).format(app_role)
        )
        connection.execute(
            sql.SQL(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}"
            ).format(app_role)
        )
        connection.execute(
            sql.SQL(
                "REVOKE UPDATE, DELETE, TRUNCATE "
                "ON TABLE public.bed_state_transitions FROM {}"
            ).format(app_role)
        )
        connection.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
            ).format(owner_role, app_role)
        )
        connection.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                "GRANT USAGE, SELECT ON SEQUENCES TO {}"
            ).format(owner_role, app_role)
        )

    print(f"Least-privilege database grants applied to: {app_user}")


if __name__ == "__main__":
    main()
