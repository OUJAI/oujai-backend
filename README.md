# OUJAI Backend

FastAPI modular monolith for the OUJAI Integrated Hospital Operations Digital Twin.

## MVP-1 boundaries

- One hospital branch with a canonical 30-bed inventory: ER 10, ICU 8, General Ward 12.
- Synthetic data only. No real patient PII/PHI, diagnoses, clinical notes, or hospital exports.
- Authenticated REST/JSON with polling or explicit refresh.
- PostgreSQL 16 is the source of truth for operational bed state.
- Physical IoT, MQTT, Mosquitto, and simulator ingestion are retired from the active MVP-1 runtime. Historical implementation files remain for traceability.
- Forecasts and dashboards are synthetic operational demonstrations, not clinically validated decision support.

## Runtime

- Python 3.11+
- FastAPI / Uvicorn
- SQLAlchemy 2.x / Alembic
- PostgreSQL 16 via psycopg
- Signed JWT bearer tokens

## Configuration and credentials

The backend separates runtime credentials from database-owner credentials:

- `DATABASE_URL`: restricted runtime account used by FastAPI.
- `MIGRATION_DATABASE_URL`: owner account used only by Alembic and database bootstrap scripts.
- `APP_DB_USER` and `APP_DB_PASSWORD` (or `APP_DB_PASSWORD_FILE`): credentials for creating/updating the runtime role.
- `POSTGRES_USER` and `POSTGRES_PASSWORD` (or `POSTGRES_PASSWORD_FILE`): owner/bootstrap credentials.
- `JWT_SECRET_KEY` (or `JWT_SECRET_KEY_FILE`): at least 32 characters outside tests.
- `CORS_ALLOWED_ORIGINS`: comma-separated exact frontend origins.
- `DB_STATEMENT_TIMEOUT_MS`: PostgreSQL statement timeout; defaults to 5000 ms.

A runtime `DATABASE_URL` is never accepted as a migration credential. Do not give the owner password or migration URL to the long-running API container. Prefer mounted secret files in deployments. The committed `.env.example` contains placeholders only; never commit a real `.env`.

## Local setup

Create a virtual environment and install dependencies:

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
~~~

Configure separate owner and runtime roles in `.env`. The migration URL must authenticate as the database owner; the runtime URL must authenticate as the restricted application role. Do not use the owner account as the API runtime identity, even in development. Apply migrations with the migration account, then create the runtime role and grant its explicit privileges:

~~~powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.db.bootstrap_roles
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.db.seed_approved
.\.venv\Scripts\python.exe -m app.db.grant_app_permissions
.\.venv\Scripts\python.exe -m app.db.seed
.\.venv\Scripts\uvicorn.exe app.main:app --reload
~~~

The API listens on http://127.0.0.1:8000. Health: GET /api/v1/health. OpenAPI: /docs.

## Create an application user

Create a hospital-wide administrator:

~~~powershell
.\.venv\Scripts\python.exe -m app.db.create_user --username admin --role ADMIN
~~~

Create a department-scoped user (the department is mandatory for every non-ADMIN role):

~~~powershell
.\.venv\Scripts\python.exe -m app.db.create_user --username er-nurse --role NURSE --department ER
.\.venv\Scripts\python.exe -m app.db.create_user --username icu-manager --role BED_MANAGER --department ICU
~~~

Supported stored role codes: ADMIN, BED_MANAGER, NURSE, DOCTOR, VIEWER. Supported departments: ER, ICU, GW. The command prompts for a password of at least 12 characters.

## Authentication, authorization, and APIs

- POST /api/v1/auth/token — exchange username/password for a short-lived JWT.
- GET /api/v1/beds — requires a valid bearer token with beds:read.
- PATCH /api/v1/beds/{bed_id}/state — requires a valid bearer token with beds:write.
- GET /api/v1/health — database-backed health and actual inventory counts.
- POST /api/v1/telemetry/ingest — retained as a deprecated route and returns HTTP 410; telemetry is not active in MVP-1.

The token contains the user subject and expiry. The backend reloads the user from PostgreSQL on each protected request and derives the current role from that database record. Client-supplied actor_role / actor_user_id fields are rejected.

### Department access policy

- ADMIN has hospital-wide access to all departments.
- BED_MANAGER, NURSE, DOCTOR, and VIEWER are restricted to their assigned department for bed inventory reads.
- Bed state changes are restricted to the assigned department and still require the role's beds:write permission.
- Non-ADMIN users with a missing or invalid department assignment are denied bed access (HTTP 403).
- A bed outside the caller's department is treated as not found (HTTP 404) to avoid disclosing another department's bed identifiers.
- Department scope is derived from the authenticated database user record; it is never accepted from request payloads or query parameters.

The role-to-permission mapping in app/core/security.py remains separate from department scope: department assignment does not grant an action that the user's role does not permit.

## Data integrity and database privileges

- Bed updates use PostgreSQL SELECT ... FOR UPDATE row locking.
- Bed state and audit insertion are committed in one database transaction.
- A PostgreSQL trigger rejects UPDATE and DELETE on bed_state_transitions.
- The runtime role has explicit per-table SELECT/INSERT/UPDATE grants only where required; it has no DELETE or TRUNCATE grants and cannot access alembic_version.
- Future migration-created tables receive no automatic runtime grants. Review and explicitly grant privileges for each new table.
- The trigger is an application-level database safeguard; database owners/superusers remain privileged and must be tightly controlled.


## Approved 13-table schema API (MVP-1 integration path)

The project-approved physical database is an independent 13-table design. It is being introduced additively alongside the legacy tables; the legacy routes remain available only for compatibility during the migration and are not the target contract for new Web/Mobile integration.

The approved-schema read API is mounted under `/api/v1/approved`:

- `POST /api/v1/approved/auth/token` — authenticate using the `app_user.email` and password.
- `GET /api/v1/approved/auth/me` — return the database-derived integer user ID, role, department scope, and permissions.
- `GET /api/v1/approved/beds` — return the caller's allowed bed inventory.

The bed response contract is:

- `bed_id`: integer physical primary key.
- `bed_code`: display code sourced from `bed.bed_number` (for example `ER-01`).
- `department_code`, `status`, `room_number`, and `floor`.

No `sensor_state`, `active_episode_id`, or map coordinates are returned because they are not part of the approved physical schema. The approved-schema API also exposes `GET /api/v1/approved/health` for database-backed approved-inventory health and `POST /api/v1/approved/beds/{bed_id}/transition` for the owner-approved lifecycle. The transition matrix, dependent Visit/Reservation/Assignment rules, and transactional history/audit behavior are documented in [APPROVED_BED_LIFECYCLE_POLICY.md](docs/APPROVED_BED_LIFECYCLE_POLICY.md).

### Approved-schema bootstrap

After `alembic upgrade head` and the restricted runtime database role setup, seed the approved department/room/bed directory and role catalogue using migration-owner credentials:

~~~powershell
.\\.venv\\Scripts\\python.exe -m app.db.seed_approved
.\\.venv\\Scripts\\python.exe -m app.db.grant_app_permissions
~~~

Create an approved-schema user interactively. The password is prompted twice and is not accepted as a command-line argument:

~~~powershell
.\\.venv\\Scripts\\python.exe -m app.db.create_approved_user --name "OUJAI Administrator" --email admin@example.test --role ADMIN
~~~

The approved role catalogue is `ADMIN`, `ER_OPERATOR`, `ICU_OPERATOR`, and `GW_OPERATOR`. ADMIN is hospital-wide; each operator role is scoped to its matching department. Scope is always derived from the authenticated user's database role. Unknown role names fail closed.

The approved runtime database role currently receives SELECT only on `department`, `room`, `bed`, `role`, and `app_user`. It receives no write privileges on approved tables at this read-only integration checkpoint. The approved `bed_status_history` and `audit_log` tables have database triggers rejecting UPDATE and DELETE; inserts remain available to the migration owner for controlled bootstrap/verification and will be granted to the application only with the lifecycle/audit implementation.

## Docker

The backend image runs as numeric UID/GID 10001 and starts only Uvicorn. Database bootstrap and migrations must run as a separate one-shot initialization task with owner credentials; the long-running API process must receive only runtime DB and JWT secrets. The Compose stack is maintained in oujai-infrastructure.

## Tests

~~~powershell
.\.venv\Scripts\python.exe -m pytest -v
~~~

All fixtures use isolated synthetic SQLite databases. PostgreSQL-specific locking, runtime-role grants, and append-only trigger behavior are verified in the PostgreSQL integration workflow.


## Approved bed lifecycle (MVP-1)

The owner-approved six-state transition policy, dependent Visit/Reservation/Assignment rules, controlled API contract, and runtime grant boundaries are documented in [docs/APPROVED_BED_LIFECYCLE_POLICY.md](docs/APPROVED_BED_LIFECYCLE_POLICY.md). The lifecycle endpoint is POST /api/v1/approved/beds/{bed_id}/transition; clients must not use the legacy generic bed-state PATCH for the approved schema.
