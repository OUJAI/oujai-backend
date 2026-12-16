# Approved Bed Lifecycle Policy — MVP-1

Status: **Owner-approved policy; backend implementation under review**

This document is the implementation contract for bed-state changes against the approved independent 13-table database schema. It does not alter the physical schema.

## 1. Approved transition matrix

| Current state | Allowed next states |
|---|---|
| Available | Reserved, Occupied, CLEANING, MAINTENANCE, Unavailable |
| Reserved | Occupied, Available |
| Occupied | CLEANING |
| CLEANING | Available, MAINTENANCE, Unavailable |
| MAINTENANCE | Available, Unavailable |
| Unavailable | Available, MAINTENANCE |

The literals CLEANING and MAINTENANCE are uppercase and must remain exact.

## 2. Dependent record rules

- **Available → Reserved:** requires an existing visit in Admitted status. Creates one bed_reservation in Reserved status. A visit cannot hold more than one active reservation through this service.
- **Available → Occupied:** requires an existing Admitted visit and no active reservation for that bed or visit. Creates a bed_assignment and changes the visit to In-Bed.
- **Reserved → Occupied:** requires the matching active reservation for the same bed and visit. Changes the reservation to Fulfilled, creates the active assignment, and changes the visit to In-Bed.
- **Reserved → Available:** requires the matching active reservation and an Admitted visit. Cancels the reservation (Cancelled) before releasing the bed.
- **Occupied → CLEANING:** requires the matching In-Bed visit and active bed assignment. Closes the assignment and changes the visit outcome to Discharged or Transferred. Discharged also sets discharge_time. Transferred is accepted only when a matching Completed patient_transfer record already exists for the visit and source bed.
- Other allowed transitions change only the bed state and append the two audit records.

Expired remains a valid reservation status in the approved schema, but this transition endpoint does not implement an automatic expiry scheduler. Expiry is not silently substituted for cancellation.

## 3. Atomicity and authorization

Every accepted transition performs the dependent record changes, updates bed.status, appends bed_status_history, and appends audit_log in one database transaction. Any validation or database failure rolls the transaction back.

The service locks the bed row and, when applicable, the visit row with SELECT ... FOR UPDATE. This serializes service-mediated changes to the same bed and visit on PostgreSQL. SQLite unit tests do not prove PostgreSQL concurrency behavior; the PostgreSQL integration workflow exercises the restricted runtime role and the full reserve → occupy → discharge/cleaning path.

Department access is derived from the authenticated database role:
- ADMIN: hospital-wide.
- ER_OPERATOR: ER only.
- ICU_OPERATOR: ICU only.
- GW_OPERATOR: GW only.

No client-supplied department or role is accepted.

## 4. API

### POST /api/v1/approved/beds/{bed_id}/transition

Request fields:
- target_status (required): one of the six approved bed states.
- visit_id (conditionally required): required for reservation, occupancy, reservation cancellation, and occupied-bed release.
- visit_outcome (conditionally required): Discharged or Transferred for Occupied → CLEANING.

Example — reserve a bed:

~~~json
{
  "target_status": "Reserved",
  "visit_id": 101
}
~~~

Example — release an occupied bed after discharge:

~~~json
{
  "target_status": "CLEANING",
  "visit_id": 101,
  "visit_outcome": "Discharged"
}
~~~

The route requires beds:write, uses the authenticated role's department scope, and does not expose a general-purpose PATCH operation.

## 5. Runtime database grants

The runtime role receives only the reads required for validation and column-scoped writes:
- bed.status update only.
- bed_reservation insert of lifecycle columns and status update only.
- bed_assignment insert of assignment columns (including nullable end_time) and end_time update only.
- visit.status and visit.discharge_time update only.
- bed_status_history append-only insert.
- audit_log append-only insert.

The runtime role has no table-wide UPDATE/INSERT on these approved tables. It receives SELECT only on the generated identity columns (history_id and log_id) so SQLAlchemy can use INSERT ... RETURNING; it cannot read history/audit row contents or UPDATE/DELETE those records. PostgreSQL triggers also reject owner-level UPDATE/DELETE on those records.

## 6. Explicit boundaries still requiring verification or separate implementation

- A dedicated patient-transfer command/endpoint is not part of this transition endpoint. A transfer must already be completed before the source bed can move to CLEANING with outcome Transferred.
- Reservation expiry scheduling is not implemented here.
- The approved schema's basic time checks do not independently enforce non-overlapping bed assignments. Service-level row locks protect service-mediated operations; a separately reviewed database integrity strategy is still required before claiming complete concurrency hardening.
- This implementation is on the backend feature PR and is not merged or deployed. Web and Mobile remain read-only until backend behavior and PostgreSQL integration checks are verified.
