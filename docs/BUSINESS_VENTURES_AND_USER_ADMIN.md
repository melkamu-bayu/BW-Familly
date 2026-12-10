# Business Ventures, Super Admin user management and audit trail

Release 2.3.0 (branch `feat/business-ventures-user-admin`, migration `0006`).

## Business Ventures

The former "Gold-Mining Project" category is now **Business Ventures**, a general category that holds any number of businesses.

| Concept | Table | Notes |
|---|---|---|
| Business type | `business_types` | Data, not code. Seeded: Gold Mining, Commercial Farming, Livestock Farming, Manufacturing, Software Development, Real Estate Development, Other Businesses. Super admin can add, rename, describe, sort and activate/deactivate. Names are unique (case-insensitive). Inactive types stay on existing businesses but cannot be chosen for new ones. |
| Business (venture) | `business_ventures` | Name, type, description, location, responsible person, start date, initial capital, current valuation, status (planning, active, suspended, closed), notes. Each business has a `business_units` row, so revenue and expenses are recorded against it like any vehicle or house. |
| Asset assignment | `venture_asset_assignments` | Points at the asset's existing `business_units` row (vehicles, machines, equipment, electronics, furniture, other assets, rental houses). Nothing is copied. A partial unique index allows only one open assignment per asset. Removing or transferring closes the row (`end_reason` = removed / transferred) and keeps it as history. |
| Supporting documents | `venture_documents` | Stored in the database (the container disk is not persistent). PDF, PNG, JPG, DOCX, XLSX up to 10 MB; the file signature must match the extension; file names are sanitised. Removal is a soft delete. |

### The existing Gold-Mining project

> **2.4.0:** the project ledger screens and `/projects/gold-mining` endpoints were retired. The Gold Mining business remains; its historical ledger entries are shown read-only in the business detail (`legacy_ledger`). The text below describes 2.3.0.

It is an operational project with its own ledger (`projects`, `project_transactions`). It is **not converted**: migration 0006 creates a "Gold Mining Project" business of type Gold Mining that **links** to the existing project (`project_id`, same `business_unit_id`). The `/projects/gold-mining/*` endpoints, the mobile project screen and the `/project` admin page work unchanged; the business detail links to the project ledger.

### Asset categories

Equipment, Electronics, Furniture and Other assets are registered through the existing Vehicles & Machines module (same `vehicles` table, new category codes), so there is still one asset module. Fleet analytics and utilisation stay limited to Vehicles and Machines.

### API (`/api/v1/ventures`)

| Method | Path | Permission |
|---|---|---|
| GET | `/ventures/types` | `ventures:read` |
| POST, PATCH | `/ventures/types`, `/ventures/types/{id}` | super admin (`ventures:manage`) |
| GET | `/ventures?search=&type_id=&status=` | `ventures:read` |
| POST | `/ventures` | super admin |
| GET, PATCH | `/ventures/{id}` | read / super admin |
| GET | `/ventures/assets/available?search=&category=` | `ventures:read` |
| POST | `/ventures/{id}/assets` `{asset_ids, note, transfer}` | super admin; `transfer=true` is required to move an asset that belongs to another business (409 otherwise) |
| DELETE | `/ventures/{id}/assets/{asset_id}?note=` | super admin |
| POST, GET, DELETE | `/ventures/{id}/documents[/{doc_id}]` | write: super admin, download: read |

`ventures:read` is granted to manager and accountant. Staff and viewer keep their existing access to the gold-mining project page.

## Super Admin user management

| Action | Endpoint | Guards (enforced in the API) |
|---|---|---|
| List / search / filter | `GET /users?search=&role=&status=` | status: active, inactive, suspended, deleted, all. Deleted accounts are hidden by default. |
| Details | `GET /users/{id}` | Active sessions, failed sign-ins, deletion info, last 20 audit entries. |
| Edit, change role, activate/deactivate | `PATCH /users/{id}` | Not yourself; only a super admin grants or removes super admin; never leaves zero active super admins; role change and deactivation revoke sessions. |
| Suspend / lift | `POST /users/{id}/suspend` `{reason}`, `/unsuspend` | Not yourself; not the last active super admin; sessions revoked; suspended accounts cannot sign in or refresh. |
| Sign out everywhere | `POST /users/{id}/revoke-sessions` | Refresh tokens revoked; access tokens expire within minutes and are rejected at once because each request re-checks the account. |
| Password reset | `POST /users/{id}/reset-password` (existing) | Sessions revoked; the password is never logged. |
| Delete | `DELETE /users/{id}` `{confirm_email, reason}` | Super admin only (also for roles holding `users:delete`); not yourself; not the last active super admin; the typed e-mail must match; missing confirmation is refused. |

Deletion is a **soft delete**: `deleted_at`, `deleted_by` and `active=false` are set and every session is revoked. The row stays, so transactions, asset records and audit entries keep the user's id and name, and the audit record of the deletion stores a snapshot (name, e-mail, role, phone, status). The e-mail cannot be reused for a new account, so nobody can take over the deleted identity. Every refused attempt is written to the audit trail with `result=denied`.

## Audit trail

New columns on `audit_logs`: `actor_name`, `actor_role`, `module`, `entity_name`, `request_id`, `ip_address`, `result`. Actor name and role are captured at write time, so they remain correct even after the actor is deleted. Existing rows are kept unchanged (new columns are empty for them).

New events: business type create/update/activate/deactivate; business create/update/type change/status change; document add/remove; asset assign/unassign/transfer; user create/update/role change/activate/deactivate/suspend/unsuspend/revoke sessions/password reset/delete; refused sensitive operations (including 403s on users, ventures, backup and audit).

**Append-only.** Triggers `trg_audit_logs_no_update` (UPDATE, DELETE) and `trg_audit_logs_no_truncate` raise an error, so nobody, super admin included, can change or erase the trail through the application or SQL from the application role. There is no API to edit or delete audit entries. Backup restore only inserts missing rows, which the triggers allow. Secrets (passwords, hashes, tokens) are never written to audit records.

Admin web: search (record, person, action, request id), module, entity, action, result and date filters, and a detail view with before/after values, request id and IP.

## Migration 0006

Additive and reversible, tested upgrade → downgrade → upgrade on a copy of the production schema:

1. Creates `business_types`, `business_ventures`, `venture_asset_assignments`, `venture_documents` and seeds the seven types.
2. Renames the PROJECT category's display name to "Business Ventures" (code unchanged) and inserts the four new asset categories.
3. Creates a Gold Mining business for each existing project (linked, not converted).
4. Adds nullable columns to `users` and `audit_logs`, two audit indexes, the append-only triggers, and `ventures:read` for manager and accountant.

No existing row is deleted or overwritten except the category display name. The upgrade is re-entrant (`IF NOT EXISTS` for the user and audit columns, indexes and triggers).

Downgrade is conservative and was tested on a production-like copy:
- it **refuses** while user-created businesses, asset assignments, documents or admin-created business types exist (nothing is dropped silently);
- it **keeps** the audit columns and the append-only triggers (audit history is never stripped or made editable again) and the user columns; suspended accounts are deactivated first because the older code does not know about suspension;
- otherwise it drops the venture tables, removes the new categories if unused and the `ventures` permission, and restores the "Projects" name.

Before running it in production: take a database backup (EthioDeploy snapshot or `pg_dump`) and keep it until the release is verified.
