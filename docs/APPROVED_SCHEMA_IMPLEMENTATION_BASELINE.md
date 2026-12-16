# Approved database schema — backend implementation baseline

**Status:** implementation baseline approved by the project team on 16 December 2026.

## Non-negotiable physical contract
- Implement the approved 13-table PostgreSQL schema from `OUJAI/oujai-data-science/IHODT_database_schema.sql`.
- Preserve integer identity primary keys and the exact title-cased status literals.
- Bed statuses are exactly `Available`, `Reserved`, `Occupied`, and `Unavailable`.
- `CLEANING` and `MAINTENANCE` are retired from active MVP-1 state handling. Do not silently map either value to another status.
- Canonical synthetic inventory is ER=10, ICU=8, GW=12 (30 total).

## Authorization
- `ADMIN` is hospital-wide.
- `ER_OPERATOR`, `ICU_OPERATOR`, and `GW_OPERATOR` are scoped to ER, ICU, and GW respectively.
- Scope is derived only from the authenticated database role. Unknown roles fail closed.
- Do not add an assigned-department column to the approved physical schema.

## Implementation sequence
1. Add a separate application contract for the approved schema (this change).
2. Implement ORM mappings and a forward-only Alembic migration; preserve historical revisions.
3. Implement deterministic synthetic department/room/bed/user seed data.
4. Replace legacy authentication and department policy with the approved integer-key user/role model.
5. Implement transactional reservations, assignments, transfers, bed status history, and audit logging.
6. Update API DTOs and coordinate public identifiers with Web and Mobile consumers.
7. Rebuild least-privilege grants, PostgreSQL integration tests, CI, Compose startup, and runbooks.
8. Validate clean install and an explicitly backed-up existing database before any cutover.

## Explicitly unresolved integration boundaries
- Public bed identifiers must be aligned with Web/Mobile. The physical schema has integer `bed_id`; legacy labels such as `ER-01` are not physical keys.
- Room/floor metadata must use a documented synthetic topology, not claims about a real hospital.
- Forecast persistence is not part of the approved 13 tables. Do not create a fourteenth table without a separately approved schema change.
- No destructive conversion or deletion of legacy data is authorized by this baseline.
