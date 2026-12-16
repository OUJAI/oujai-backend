# Approved database schema — backend implementation baseline

**Status:** implementation baseline approved by the project team on 16 December 2026.  
**Bed lifecycle decision:** six states approved by the project owner on 16 December 2026; cross-client review and schema PR merge pending.

## Non-negotiable physical contract
- Implement the approved 13-table PostgreSQL schema from `OUJAI/oujai-data-science/IHODT_database_schema.sql`.
- Preserve integer identity primary keys and the exact status literals.
- Bed statuses are exactly `Available`, `Reserved`, `Occupied`, `Unavailable`, `CLEANING`, and `MAINTENANCE`.
- The six-value set applies to both `bed.status` and `bed_status_history.new_status`.
- Canonical synthetic inventory is ER=10, ICU=8, GW=12 (30 total).

## Authorization
- `ADMIN` is hospital-wide.
- `ER_OPERATOR`, `ICU_OPERATOR`, and `GW_OPERATOR` are scoped to ER, ICU, and GW respectively.
- Scope is derived only from the authenticated database role. Unknown roles fail closed.
- Do not add an assigned-department column to the approved physical schema.

## Migration and cutover strategy
- Historical Alembic revisions remain unchanged.
- Revision `a4d16c202612` creates the approved 13 tables additively alongside the legacy tables. It does not drop, rename, or copy legacy data.
- `app.db.seed_approved` creates ER=10, ICU=8, GW=12 (30 total), the four approved role names, and one explicitly synthetic room grouping per department. It is idempotent and never resets an existing bed status.
- Synthetic room convention: room numbers `SYN-ER-01`, `SYN-ICU-01`, `SYN-GW-01`; `floor=0` means unassigned in the synthetic topology; room type is `Synthetic Operations Unit`. These values are placeholders for operational grouping, not a representation of a real hospital layout.
- The approved schema migration is intentionally not automatically reversible; recovery requires a separately reviewed procedure or verified backup restore.
- Existing legacy records are not automatically transformed. A source-to-target mapping and reconciliation plan must be reviewed before any data migration.
- Runtime grants, new-schema seed data, and application cutover must be implemented and validated before the approved schema becomes the runtime source of truth.

## Implementation sequence
1. Maintain a separate application contract and ORM mappings for the approved schema.
2. Apply and test the additive Alembic migration on clean PostgreSQL and on a backed-up legacy database.
3. Implement deterministic synthetic department/room/bed/role seed data.
4. Replace legacy authentication and department policy with the approved integer-key user/role model.
5. Implement transactional reservations, assignments, transfers, bed status history, and audit logging.
6. Implement the approved API DTO contract (`bed_id: integer`, `bed_code: string`) and update Web/Mobile consumers; keep unavailable sensor and coordinate fields out of the API.
7. Rebuild least-privilege grants for the approved tables, PostgreSQL integration tests, CI, Compose startup, and runbooks.
8. Validate clean install, coexistence, data reconciliation, and an explicitly approved runtime cutover.

## Explicitly unresolved integration boundaries
- Public bed identifier contract is approved on 16 December 2026: `bed_id` is an integer matching the physical primary key; `bed_code` is the human-readable string sourced from `bed.bed_number` (for example `ER-01`). The API also exposes `department_code`, `status`, `room_number`, and `floor` as available in the approved schema. `sensor_state`, `active_episode_id`, and map coordinates are not part of this contract and must not be fabricated. Web/Mobile consumers must migrate from the legacy string `bed_id` to the integer `bed_id` plus `bed_code`.
- Room/floor metadata must use a documented synthetic topology, not claims about a real hospital.
- Forecast persistence is not part of the approved 13 tables. Do not create a fourteenth table without a separately approved schema change.
- Audit/history append-only enforcement and actor attribution must be implemented for the new schema before production cutover.
- No destructive conversion or deletion of legacy data is authorized by this baseline.

## Implemented runtime checkpoint — 16 December 2026

- Added a separate approved-schema authentication module using integer `app_user.user_id`, email login, PBKDF2-SHA256 (310,000 iterations), and JWT issuer/token-use claims. Legacy UUID tokens are not accepted by approved-schema endpoints.
- Added `POST /api/v1/approved/auth/token` and `GET /api/v1/approved/auth/me`.
- Added read-only `GET /api/v1/approved/beds`; department scope is derived from the authenticated role and the response maps physical `bed_id` plus display `bed_code`.
- Added a migration-owner-only interactive bootstrap command: `python -m app.db.create_approved_user`. Passwords are prompted interactively, confirmed, and never supplied as CLI arguments.
- Runtime database grants for the approved schema are currently read-only: SELECT on `department`, `room`, `bed`, `role`, and `app_user`; no approved-table write privileges are granted yet.
- Added PostgreSQL append-only triggers to reject UPDATE/DELETE on `bed_status_history` and `audit_log`. These are operational hardening and do not add or alter physical schema tables/columns.
- SQLite CI tests cover approved login, token separation, role-derived scope, and the bed DTO. PostgreSQL CI verifies the trigger behavior and read-only grants.

## Still required before deployment
- Approved bed lifecycle write routes and transactional updates to `bed`, `bed_status_history`, and `audit_log`.
- Define lifecycle transition rules and assignment/reservation/transfer concurrency constraints.
- Grant only the exact write columns/insert operations needed by those services.
- Web/Mobile contract migration and end-to-end integration.
- Clean-install Docker Compose verification and a reviewed legacy coexistence/cutover plan.
