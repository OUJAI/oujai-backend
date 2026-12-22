import os

import psycopg
from psycopg import sql

from app.core.config import resolve_database_url


TABLE_PRIVILEGES = {
    # Approved schema: reads needed by authentication and lifecycle validation.
    "department": ("SELECT",),
    "room": ("SELECT",),
    "bed": ("SELECT",),
    "role": ("SELECT",),
    "app_user": ("SELECT",),
    "visit": ("SELECT",),
    "bed_reservation": ("SELECT",),
    "bed_assignment": ("SELECT",),
    "patient_transfer": ("SELECT",),
    # Legacy schema permissions remain isolated and unchanged.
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

        # Approved lifecycle: column-scoped writes only; no unrestricted table DML.
        column_grants = (
            # SQLAlchemy uses INSERT ... RETURNING for generated primary keys.
            # Grant SELECT on only those identity columns, never the audit rows.
            ("bed_status_history", "SELECT", ("history_id",)),
            ("audit_log", "SELECT", ("log_id",)),
            ("bed", "UPDATE", ("status",)),
            ("bed_reservation", "INSERT", ("visit_id", "bed_id", "reserved_at", "status")),
            ("bed_reservation", "UPDATE", ("status",)),
            ("bed_assignment", "INSERT", ("visit_id", "bed_id", "start_time", "end_time")),
            ("bed_assignment", "UPDATE", ("end_time",)),
            ("visit", "UPDATE", ("status", "discharge_time")),
            ("bed_status_history", "INSERT", ("bed_id", "old_status", "new_status", "changed_at")),
            ("audit_log", "INSERT", ("user_id", "action", "entity_type", "entity_id", "created_at")),
        )
        for table_name, privilege, columns in column_grants:
            column_list = sql.SQL(", ").join(sql.Identifier(column) for column in columns)
            connection.execute(
                sql.SQL("GRANT {} ({}) ON TABLE public.{} TO {}").format(
                    sql.SQL(privilege), column_list, sql.Identifier(table_name), app_role
                )
            )

        for sequence_name in (
            "bed_reservation_reservation_id_seq",
            "bed_assignment_assignment_id_seq",
            "bed_status_history_history_id_seq",
            "audit_log_log_id_seq",
        ):
            connection.execute(
                sql.SQL("GRANT USAGE, SELECT ON SEQUENCE public.{} TO {}").format(
                    sql.Identifier(sequence_name), app_role
                )
            )

        # Legacy API permissions retained; approved tables have no default DML grants.
        connection.execute(
            sql.SQL(
                "GRANT USAGE, SELECT ON SEQUENCE public.bed_state_transitions_id_seq TO {}"
            ).format(app_role)
        )
        connection.execute(
            sql.SQL(
                "GRANT UPDATE (operational_state, active_episode_id, updated_at) "
                "ON TABLE public.beds TO {}"
            ).format(app_role)
        )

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
