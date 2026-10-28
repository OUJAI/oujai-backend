# OUJAI — Backend Modular Monolith (`oujai-backend`)

## 1. Project Name and Summary
**`oujai-backend`** is the authoritative FastAPI modular monolith for **OUJAI — Hospital Digital Twin**. It manages the 30-bed hospital floor state (`ER`: 10, `ICU`: 8, `GW`: 12) in PostgreSQL 16, enforces 5-role JWT Role-Based Access Control (RBAC), consumes MQTT bed-pressure telemetry from Mosquitto, applies the Bed State Machine and operational alert rules, serves REST APIs, and broadcasts real-time updates over WebSockets.

## 2. Purpose and Responsibilities
- Provide authoritative relational persistence via SQLAlchemy 2.0 and Alembic migrations.
- Enforce the **Bed State Machine** so raw MQTT pressure-sensor events (`OCCUPIED_SIGNAL` / `EMPTY_SIGNAL`) never overwrite staff-controlled states (`RESERVED`, `CLEANING`, `MAINTENANCE`).
- Authenticate users via JWT and enforce RBAC across `Admin`, `Bed Manager`, `Nurse`, `Doctor`, and `Viewer` roles.
- Expose REST endpoints (`/api/v1/*`) and the real-time WebSocket hub (`/ws/v1/operations`).

## 3. Scope and Explicit Exclusions
- **In Scope:** FastAPI modular monolith, SQLAlchemy models, Alembic migrations, JWT RBAC, MQTT consumer worker, REST routers, WebSocket broadcaster, and `pytest` unit/integration tests.
- **Explicit Exclusions:** No microservices, no Redis, no Firebase Realtime Database, no Kubernetes manifests, and no real patient data.

## 4. Primary Owner and Supporting Contributors
- **Primary Owner:** Member 1 — IT Student (`<GITHUB_USERNAME_IT>`)
- **Supporting Contributors:**
  - Member 2 — DS-1 (`<GITHUB_USERNAME_DS1>`): MQTT payload integration & seed verification
  - Member 3 — DS-2 (`<GITHUB_USERNAME_DS2>`): Forecast model loader & `/api/v1/forecasts/demand` integration

## 5. Technology Stack and Prerequisites
- Python 3.11+
- FastAPI 0.110+, Uvicorn, Pydantic v2
- SQLAlchemy 2.0+, Alembic, `psycopg[binary]` (PostgreSQL 16)
- `python-jose[cryptography]`, `passlib[bcrypt]` (JWT & password hashing)
- `paho-mqtt` 2.0+ (Mosquitto telemetry consumer)
- `pytest`, `httpx` (Testing)

## 6. Installation and Setup Instructions
```bash
git clone https://github.com/oujai/oujai-backend.git
cd oujai-backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## 7. Required Environment Variables
See [`.env.example`](./.env.example):
- `DATABASE_URL`: PostgreSQL connection string (default local dev uses `postgresql+psycopg://oujai_user:oujai_dev_pass_change_me@localhost:5432/oujai_db`; tests support SQLite in-memory fallback).
- `JWT_SECRET_KEY`: Random 256-bit secret key for signing JWT tokens (never commit real secrets).
- `MQTT_BROKER_HOST` / `MQTT_BROKER_PORT`: Mosquitto broker address (`localhost` / `1883`).

## 8. Exact Commands to Run the Repository Locally
```bash
# Start the FastAPI development server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## 9. Expected Successful Startup Result
- Server logs `Application startup complete` on `http://0.0.0.0:8000`.
- `GET http://localhost:8000/api/v1/health` returns:
  ```json
  {"status": "healthy", "service": "oujai-backend", "total_beds": 30, "departments": {"ER": 10, "ICU": 8, "GW": 12}}
  ```
- Interactive OpenAPI docs are available at `http://localhost:8000/docs`.

## 10. Testing Commands and Expected Results
```bash
pytest -v
```
Expected result: All tests in `tests/test_bed_state_machine.py` and `tests/test_api_health_and_rbac.py` pass (`PASSED`), verifying the 30-bed inventory, RBAC role guards, and the rule that MQTT telemetry cannot overwrite `CLEANING`, `MAINTENANCE`, or `RESERVED` states.

## 11. Folder Structure
```text
oujai-backend/
├── .env.example                        # Template environment variables (safe placeholders)
├── .gitignore                          # Python & environment ignore rules
├── Dockerfile                          # Production/local container definition
├── README.md                           # Repository documentation
├── alembic/
│   └── README.md                       # Migration workflow instructions
├── app/
│   ├── __init__.py
│   ├── main.py                         # FastAPI application entrypoint & routes
│   ├── api/
│   │   └── __init__.py
│   ├── core/
│   │   ├── config.py                   # Environment settings via Pydantic
│   │   └── security.py                 # Five-role RBAC definitions & permission matrix
│   ├── models/
│   │   └── domain.py                   # Enumerations & domain structures for 30 beds
│   ├── schemas/
│   │   └── payloads.py                 # Pydantic v2 REST, MQTT & WebSocket schemas
│   └── services/
│       └── bed_state_machine.py        # Authoritative Bed State vs Sensor Signal logic
├── requirements.txt                    # Python dependencies
└── tests/
    ├── test_api_health_and_rbac.py     # API & RBAC verification tests
    └── test_bed_state_machine.py       # Sensor-vs-Operational state protection tests
```

## 12. APIs, MQTT Topics, WebSocket Events, and Schemas Owned
- **REST APIs:** `/api/v1/health`, `/api/v1/departments/summary`, `/api/v1/beds`, `/api/v1/beds/{bed_id}/state`, `/api/v1/alerts`, `/api/v1/analytics/kpis`, `/api/v1/forecasts/demand`
- **WebSocket Hub:** `/ws/v1/operations`
- **Consumed MQTT Topic:** `oujai/v1/beds/+/+/telemetry`

## 13. Dependencies on Other OUJAI Repositories
- [`oujai-docs`](https://github.com/oujai/oujai-docs): Implements canonical REST, WebSocket, and MQTT contracts.
- [`oujai-iot-simulator`](https://github.com/oujai/oujai-iot-simulator): Consumes synthetic MQTT telemetry messages.
- [`oujai-data-science`](https://github.com/oujai/oujai-data-science): Loads trained 24–72h bed-demand forecast artifacts and synthetic seed data.
- [`oujai-infrastructure`](https://github.com/oujai/oujai-infrastructure): Orchestrated alongside PostgreSQL 16 and Mosquitto.

## 14. How to Contribute
Branch from `main` (`feat/<id>-<slug>`), ensure `pytest -v` passes with zero warnings, and submit a PR reviewed by Member 1 (IT).

## 15. Troubleshooting
- **`ConnectionRefusedError` on MQTT startup:** If running standalone without Mosquitto, set `MQTT_ENABLED=false` in `.env` during unit testing.
- **`403 Forbidden` on `PATCH /api/v1/beds/{bed_id}/state`:** Verify the bearer role is `ADMIN`, `BED_MANAGER`, or `NURSE` (`DOCTOR` and `VIEWER` cannot directly mutate bed housekeeping states).

## 16. Security and Synthetic-Data Requirements
- Never log raw `Authorization` headers or JWT tokens.
- Reject any episode payload containing non-synthetic patient identifiers (all synthetic patient codes must match `^PAT-SYN-[0-9]{4,}$`).

## 17. Definition of Done
- [x] 30-bed floor initialized (`ER`: 10, `ICU`: 8, `GW`: 12).
- [x] Bed State Machine blocks automatic sensor overwrite of `RESERVED`, `CLEANING`, and `MAINTENANCE`.
- [x] 5 RBAC roles enforced and covered by automated `pytest` tests.

## 18. Related Repositories
- Central Contracts: [`oujai-docs`](https://github.com/oujai/oujai-docs)
- Infrastructure: [`oujai-infrastructure`](https://github.com/oujai/oujai-infrastructure)
