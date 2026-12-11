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

## Local setup

Create a virtual environment and install dependencies:

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
~~~

Set DATABASE_URL and a unique JWT_SECRET_KEY of at least 32 characters in .env. Apply migrations and seed the 30-bed inventory:

~~~powershell
.\.venv\Scripts\alembic.exe upgrade head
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

## Data integrity

- Bed updates use PostgreSQL SELECT ... FOR UPDATE row locking.
- Bed state and audit insertion are committed in one database transaction.
- A PostgreSQL trigger rejects UPDATE and DELETE on bed_state_transitions.
- The trigger is an application-level database safeguard; database owners/superusers remain privileged and must be tightly controlled.

## Docker

The Dockerfile runs as a non-root user, applies Alembic migrations, seeds beds idempotently, and starts Uvicorn. The Compose stack is maintained in oujai-infrastructure.

## Tests

~~~powershell
.\.venv\Scripts\python.exe -m pytest -v
~~~

All fixtures use isolated synthetic SQLite databases. PostgreSQL-specific locking and append-only trigger behavior must also be verified in the Docker/PostgreSQL integration environment.
