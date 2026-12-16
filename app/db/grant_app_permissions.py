import os

import psycopg
from psycopg import sql

from app.core.config import resolve_database_url


TABLE_PRIVILEGES = {
    # Approved schema: authentication and inventory are read-only until
    # lifecycle write services are implemented and separately granted.
    "department": ("SELECT",),
    "room": ("SELECT",),
    "bed": ("SELECT",),
    "role": ("SELECT",),
    "app_user": ("SELECT",),
    "users": ("SELECT", "INSERT"),
    "beds": ("SELECT", "INSERT"),
    "synthetic_episodes": ("SELECT",),
    "bed_state_transitions": ("SELECT", "INSERT"),
    "patient_transfers": ("SELECT",),
    "telemetry_events": ("SELECT",),
    "operational_alerts": ("SELECT",),
    "bed_demand_forecasts": ("SELECT",),
}


def main() -> None:
    admin_url = resolve_database_url("migration")
    app_user = os.getenv("APP_DB_USER")
    migration_owner = os.getenv("POSTGRES_USER")
    if admin_url is None or not app_user or not migration_owner:
        raise RuntimeError(
            "Migration credentials, APP_DB_USER, and POSTGRES_USER are required."
        )
    if app_user == migration_owner:
        raise RuntimeError("APP_DB_USER must differ from POSTGRES_USER.")

    dsn = admin_url.render_as_string(hide_password=False).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    app_role = sql.Identifier(app_user)
    owner_role = sql.Identifier(migration_owner)

    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(app_role)
        )
        connection.execute(
            sql.SQL("REVOKE CREATE ON SCHEMA public FROM {}").format(app_role)
        )
        connection.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {}").format(
                app_role
            )
        )
        connection.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {}").format(
                app_role
            )
        )
        connection.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON TABLE public.alembic_version FROM {}").format(
                app_role
            )
        )

        for table_name, privileges in TABLE_PRIVILEGES.items():
            privilege_list = sql.SQL(", ").join(sql.SQL(item) for item in privileges)
            connection.execute(
                sql.SQL("GRANT {} ON TABLE public.{} TO {}").format(
                    privilege_list, sql.Identifier(table_name), app_role
                )
            )

        connection.execute(
            sql.SQL(
                "GRANT USAGE, SELECT ON SEQUENCE public.bed_state_transitions_id_seq TO {}"
            ).format(app_role)
        )

        # The API may change only the two state fields; all other bed columns stay immutable.
        connection.execute(
            sql.SQL(
                "GRANT UPDATE (operational_state, active_episode_id, updated_at) "
                "ON TABLE public.beds TO {}"
            ).format(app_role)
        )

        # New migration-owned tables receive no implicit runtime privileges.
        connection.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                "REVOKE ALL ON TABLES FROM {}"
            ).format(owner_role, app_role)
        )
        connection.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                "REVOKE ALL ON SEQUENCES FROM {}"
            ).format(owner_role, app_role)
        )

    print(f"Explicit least-privilege database grants applied to: {app_user}")


if __name__ == "__main__":
    main()
