# Legacy business-unit cleanup (manual, opt-in)

Earlier seed versions created three mis-named units: `EX-454`,
`EX-3952A28405/0100`, `Land-Cruiser-Car`. A later seed hard-deleted them —
together with every revenue, expense and maintenance row attached — on every
container start, and never recomputed account balances. That automatic
deletion has been removed: seeding must never destroy financial data.

If any of those units still exist, handle them deliberately:

1. Take a backup first (Neon branch/snapshot, or `GET /api/v1/backup/export`).
2. Inspect what is attached:

   ```sql
   SELECT bu.name,
          (SELECT count(*) FROM revenue_transactions r WHERE r.business_unit_id = bu.id AND r.deleted_at IS NULL) AS revenue,
          (SELECT count(*) FROM expense_transactions e WHERE e.business_unit_id = bu.id AND e.deleted_at IS NULL) AS expenses
   FROM business_units bu
   WHERE bu.name IN ('EX-454', 'EX-3952A28405/0100', 'Land-Cruiser-Car') AND bu.deleted_at IS NULL;
   ```

3. Either re-point real transactions to the correct unit
   (`UPDATE ... SET business_unit_id = '<correct id>' WHERE business_unit_id = '<legacy id>'`)
   or soft-delete them (`UPDATE ... SET deleted_at = now() ...`).
4. Soft-delete the unit: `UPDATE business_units SET deleted_at = now() WHERE id = '<legacy id>';`
5. Recompute balances for every affected account (e.g. by calling
   `PATCH /api/v1/accounts/{id}` with the unchanged `opening_balance`, which
   triggers `recompute_account_balance`).
