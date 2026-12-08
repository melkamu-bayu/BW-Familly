"""Read-only data availability profile for the business-intelligence work.

Prints aggregates only: record counts, date coverage and monthly revenue /
expense totals per business category. No customer, tenant, supplier or user
names, no transaction descriptions, no credentials. The session is forced
READ ONLY at the database level. Usage: DATABASE_URL=... python scripts/data_profile.py
"""
import os
import sys
from collections import defaultdict

from sqlalchemy import create_engine, text

url = os.environ["DATABASE_URL"].replace("postgres://", "postgresql+psycopg2://", 1)
if url.startswith("postgresql://"):
    url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
engine = create_engine(url, connect_args={"options": "-c default_transaction_read_only=on"})


def q(conn, sql, **kw):
    return conn.execute(text(sql), kw).all()


with engine.connect() as c:
    print("== Record counts")
    for t in ["business_categories", "business_units", "vehicles", "properties", "tenants", "projects", "accounts",
              "revenue_transactions", "expense_transactions", "account_transfers", "rental_transactions",
              "maintenance_records", "project_transactions", "products", "suppliers", "customers", "purchases",
              "sales", "sale_items", "inventory_transactions", "users", "roles", "audit_logs", "notifications"]:
        try:
            n = q(c, f"SELECT count(*) FROM {t}")[0][0]
        except Exception as e:  # noqa: BLE001
            c.rollback()
            n = f"n/a ({type(e).__name__})"
        print(f"  {t:24s} {n}")

    print("\n== Business units by category / type / status")
    for row in q(c, """SELECT bc.code, bu.unit_type, bu.status, count(*), sum(CASE WHEN bu.deleted_at IS NULL THEN 1 ELSE 0 END)
                       FROM business_units bu JOIN business_categories bc ON bc.id = bu.category_id
                       GROUP BY 1,2,3 ORDER BY 1,2,3"""):
        print(f"  {row[0]:14s} {row[1]:10s} {row[2]:12s} total={row[3]} live={row[4]}")

    for tbl, label in (("revenue_transactions", "Revenue"), ("expense_transactions", "Expense")):
        r = q(c, f"SELECT min(txn_date), max(txn_date), count(*), coalesce(sum(amount),0), count(DISTINCT date_trunc('month', txn_date)) FROM {tbl} WHERE deleted_at IS NULL")[0]
        print(f"\n== {label}: first={r[0]} last={r[1]} rows={r[2]} total={float(r[3]):,.2f} months_with_data={r[4]}")
        print("   by category code and month:")
        data = defaultdict(dict)
        months = set()
        for code, month, n, amt in q(c, f"""SELECT bc.code, to_char(date_trunc('month', t.txn_date), 'YYYY-MM'), count(*), sum(t.amount)
                                           FROM {tbl} t JOIN business_units bu ON bu.id = t.business_unit_id
                                           JOIN business_categories bc ON bc.id = bu.category_id
                                           WHERE t.deleted_at IS NULL GROUP BY 1,2 ORDER BY 2,1"""):
            data[code][month] = (n, float(amt))
            months.add(month)
        for code in sorted(data):
            cells = ", ".join(f"{m}: {data[code][m][1]:,.0f} ({data[code][m][0]})" for m in sorted(data[code]))
            print(f"   {code:14s} {cells}")
        print("   categories (ledger 'category' field):")
        for cat, n, amt in q(c, f"SELECT category, count(*), sum(amount) FROM {tbl} WHERE deleted_at IS NULL GROUP BY 1 ORDER BY 3 DESC"):
            print(f"     {cat:28s} rows={n:5d} total={float(amt):,.2f}")
        print("   created_at vs txn_date (backdating check):")
        r2 = q(c, f"SELECT min(created_at), max(created_at), sum(CASE WHEN txn_date > created_at::date THEN 1 ELSE 0 END) FROM {tbl} WHERE deleted_at IS NULL")[0]
        print(f"     created {r2[0]} .. {r2[1]}; future-dated rows={r2[2]}")

    print("\n== Accounts (type, status, balance)")
    for t, s, n, bal in q(c, "SELECT account_type, status, count(*), sum(current_balance) FROM accounts GROUP BY 1,2"):
        print(f"  {t:14s} {s:10s} n={n} balance={float(bal or 0):,.2f}")

    print("\n== Shop")
    for label, sql in (
        ("sales", "SELECT min(sale_date), max(sale_date), count(*), coalesce(sum(total_amount),0) FROM sales"),
        ("purchases", "SELECT min(purchase_date), max(purchase_date), count(*), coalesce(sum(total_cost),0) FROM purchases"),
        ("products (low stock)", "SELECT count(*), sum(CASE WHEN current_quantity <= min_stock_level THEN 1 ELSE 0 END), 0, coalesce(sum(current_quantity*coalesce(purchase_price,0)),0) FROM products WHERE deleted_at IS NULL"),
        ("receivables", "SELECT count(*), 0, 0, coalesce(sum(outstanding_balance),0) FROM customers WHERE outstanding_balance > 0"),
        ("payables", "SELECT count(*), 0, 0, coalesce(sum(outstanding_payable),0) FROM suppliers WHERE outstanding_payable > 0"),
    ):
        try:
            print(f"  {label:22s} {tuple(q(c, sql)[0])}")
        except Exception as e:  # noqa: BLE001
            c.rollback()
            print(f"  {label:22s} n/a ({type(e).__name__}: {str(e)[:80]})")

    print("\n== Rentals / vehicles / projects")
    for label, sql in (
        ("rent rows (min,max,n,due,paid)", "SELECT min(period_month), max(period_month), count(*), coalesce(sum(amount_due),0), coalesce(sum(amount_paid),0) FROM rental_transactions"),
        ("properties monthly_rent (n, zero, sum)", "SELECT count(*), sum(CASE WHEN monthly_rent = 0 THEN 1 ELSE 0 END), sum(monthly_rent) FROM properties"),
        ("vehicles (n, with mileage, with purchase price, value)", "SELECT count(*), sum(CASE WHEN coalesce(mileage,0) > 0 THEN 1 ELSE 0 END), sum(CASE WHEN purchase_price IS NOT NULL THEN 1 ELSE 0 END), coalesce(sum(current_value),0) FROM vehicles"),
        ("maintenance (min,max,n,cost)", "SELECT min(performed_at), max(performed_at), count(*), coalesce(sum(cost),0) FROM maintenance_records"),
        ("project txns (min,max,n,amount)", "SELECT min(txn_date), max(txn_date), count(*), coalesce(sum(amount),0) FROM project_transactions"),
    ):
        try:
            print(f"  {label:40s} {tuple(q(c, sql)[0])}")
        except Exception as e:  # noqa: BLE001
            c.rollback()
            print(f"  {label:40s} n/a ({type(e).__name__}: {str(e)[:80]})")
print("\nDone (read-only).")
