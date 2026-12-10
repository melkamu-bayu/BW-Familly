"""Writes the sample import files in docs/import-samples/ (used in docs and E2E tests).

Business units 'Shops' / 'Gold Mining Project' and accounts 'Main Cash' / 'Main Bank Account'
are the ones created by the seed; replace them with your own names.
Run:  PYTHONPATH=src python scripts/make_import_samples.py
"""
import io
from pathlib import Path

from openpyxl import Workbook

from app.imports.specs import SPECS
from app.imports.templates import header_text

OUT = Path(__file__).resolve().parents[2] / "docs" / "import-samples"

SAMPLES = {
    "products": ("product", [
        dict(sku="CEM-DAN-50", name="Dangote cement 50 kg", category="Cement", unit="bag", purchase_price=1250, selling_price=1400, initial_stock=120, min_stock=40, location="Store A"),
        dict(sku="CEM-MUG-50", name="Mugher cement 50 kg", category="Cement", unit="bag", purchase_price=1180, selling_price=1330, initial_stock=80, min_stock=30, location="Store A"),
        dict(sku="REB-12MM", name="Rebar 12 mm (12 m)", category="Steel", unit="piece", purchase_price=980, selling_price=1100, initial_stock=60, min_stock=20, location="Yard"),
        dict(sku="REB-16MM", name="Rebar 16 mm (12 m)", category="Steel", unit="piece", purchase_price=1720, selling_price=1900, initial_stock=40, min_stock=15, location="Yard"),
        dict(sku="NAIL-4IN", name="Nails 4 inch", category="Hardware", unit="kg", purchase_price=210, selling_price=260, initial_stock=150, min_stock=25, location="Store B"),
        dict(sku="PAINT-WHT-4L", name="White paint 4 L", category="Paint", unit="box", purchase_price=1450, selling_price=1690, initial_stock=0, min_stock=5, location="Store B"),
    ]),
    "purchases": ("purchase", [
        dict(invoice_number="PO-2026-101", date="2026-10-02", supplier="Dangote Cement Ethiopia", supplier_phone="+251 11 000 0001", sku="CEM-DAN-50", product_name="Dangote cement 50 kg", quantity=200, unit_price=1240, payment_status="pending"),
        dict(invoice_number="PO-2026-101", date="2026-10-02", supplier="Dangote Cement Ethiopia", supplier_phone="+251 11 000 0001", sku="CEM-MUG-50", quantity=100, unit_price=1175, payment_status="pending"),
        dict(invoice_number="PO-2026-102", date="2026-10-09", supplier="Akaki Steel Traders", sku="REB-12MM", quantity=80, unit_price=975, payment_status="paid", account="Main Bank Account"),
        dict(invoice_number="PO-2026-102", date="2026-10-09", supplier="Akaki Steel Traders", sku="REB-16MM", quantity=40, unit_price=1710, payment_status="paid", account="Main Bank Account"),
        dict(invoice_number="PO-2026-103", date="2026-10-20", supplier="Merkato Hardware", sku="PAINT-WHT-4L", quantity=12, unit_price=1450, payment_status="paid", account="Main Cash"),
    ]),
    "sales": ("sale", [
        dict(invoice_number="INV-2026-0501", date="2026-10-12", customer="Abebe Construction", customer_phone="+251 91 100 0002", sku="CEM-DAN-50", product_name="Dangote cement 50 kg", quantity=60, unit_price=1400, discount=1000, payment_status="paid", payment_method="bank_transfer", account="Main Bank Account"),
        dict(invoice_number="INV-2026-0501", date="2026-10-12", customer="Abebe Construction", customer_phone="+251 91 100 0002", sku="REB-12MM", quantity=20, unit_price=1100, discount=0, payment_status="paid", payment_method="bank_transfer", account="Main Bank Account"),
        dict(invoice_number="INV-2026-0502", date="2026-10-15", customer="Walk-in customer", sku="NAIL-4IN", quantity=12.5, unit_price=260, payment_status="paid", payment_method="cash", account="Main Cash"),
        dict(invoice_number="INV-2026-0503", date="2026-10-28", customer="Tsehay Real Estate", sku="CEM-MUG-50", quantity=50, unit_price=1330, discount=500, payment_status="pending"),
        dict(invoice_number="INV-2026-0503", date="2026-10-28", customer="Tsehay Real Estate", sku="REB-16MM", quantity=10, unit_price=1900, payment_status="pending"),
        dict(invoice_number="INV-2026-0504", date="2026-11-03", customer="Walk-in customer", sku="PAINT-WHT-4L", quantity=2, unit_price=1690, payment_status="paid", payment_method="mobile_money", account="Main Cash"),
    ]),
    "revenue": ("revenue", [
        dict(txn_date="2026-09-30", reference="RCPT-0901", category="gold_sales", description="Gold sale to NBE, September lot", customer="National Bank of Ethiopia", business_unit="Gold Mining Project", account="Main Bank Account", amount=385000, payment_method="bank_transfer"),
        dict(txn_date="2026-10-05", reference="RCPT-1001", category="service_income", description="Delivery service", customer="Abebe Construction", business_unit="Shops", account="Main Cash", amount=3500, payment_method="cash"),
        dict(txn_date="2026-10-31", reference="RCPT-1002", category="gold_sales", description="Gold sale to NBE, October lot", customer="National Bank of Ethiopia", business_unit="Gold Mining Project", account="Main Bank Account", amount=412500.5, payment_method="bank_transfer"),
        dict(txn_date="2026-11-10", reference="RCPT-1101", category="other", description="Scrap metal sold", business_unit="Shops", account="Main Cash", amount=2750, payment_method="cash", notes="Old shelving"),
    ]),
    "expenses": ("expense", [
        dict(txn_date="2026-10-01", reference="PV-1001", category="rent", description="Shop rent October", supplier="Bole Properties", business_unit="Shops", account="Main Bank Account", amount=18000, payment_method="bank_transfer", invoice_number="BP-77"),
        dict(txn_date="2026-10-03", reference="PV-1002", category="fuel", description="Generator diesel 120 L", supplier="NOC Bole station", business_unit="Gold Mining Project", account="Main Cash", amount=21600, payment_method="cash"),
        dict(txn_date="2026-10-25", reference="PV-1003", category="salary", description="Site workers October", business_unit="Gold Mining Project", account="Main Bank Account", amount=96000, payment_method="bank_transfer"),
        dict(txn_date="2026-10-28", reference="PV-1004", category="utilities", description="Electricity", supplier="Ethiopian Electric Utility", business_unit="Shops", account="Main Cash", amount=2340.75, payment_method="mobile_money"),
        dict(txn_date="2026-11-02", reference="PV-1101", category="maintenance", description="Water pump repair", supplier="Kality Engineering", business_unit="Gold Mining Project", account="Main Cash", amount=7800, payment_method="cash", invoice_number="KE-5512"),
    ]),
    "revenue-with-errors": ("revenue", [
        dict(txn_date="2026-10-05", reference="ERR-1", category="service_income", business_unit="Shops", account="Main Cash", amount="12,5O0"),
        dict(txn_date="2030-01-01", reference="ERR-2", category="service_income", business_unit="Shops", account="Main Cash", amount=100),
        dict(txn_date="2026-10-05", reference="ERR-3", category="lottery", business_unit="Unknown unit", account="Main Cash", amount=100),
        dict(txn_date="2026-10-06", reference="ERR-4", category="other", business_unit="Shops", account="Main Cash", amount=250),
    ]),
}


def build(category: str, rows: list[dict]) -> bytes:
    spec = SPECS[category]
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append([header_text(c) for c in spec.columns])
    for r in rows:
        ws.append([r.get(c.key) for c in spec.columns])
    about = wb.create_sheet("About")
    about["A1"] = f"SAMPLE {spec.title} import file for BW Family Asset Manager (fictional data)."
    about["A2"] = "Business units 'Shops'/'Gold Mining Project' and accounts 'Main Cash'/'Main Bank Account' come from the default setup; replace them with your own."
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (cat, rows) in SAMPLES.items():
        (OUT / f"{name}.xlsx").write_bytes(build(cat, rows))
        print("wrote", OUT / f"{name}.xlsx")
