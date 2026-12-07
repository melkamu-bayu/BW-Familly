import 'package:assetflow_mobile/core/format.dart';
import 'package:assetflow_mobile/data/entities.dart';
import 'package:assetflow_mobile/data/providers.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('Account parses decimal strings and status', () {
    final a = Account.fromJson({'id': 'a', 'name': 'CBE', 'account_type': 'bank', 'current_balance': '1500.25', 'status': 'inactive'});
    expect(a.balance, 1500.25);
    expect(a.active, isFalse);
  });

  test('Vehicle flags machines and documents due within 30 days', () {
    final soon = Fmt.isoDate(DateTime.now().add(const Duration(days: 10)));
    final later = Fmt.isoDate(DateTime.now().add(const Duration(days: 200)));
    final m = Vehicle.fromJson({'id': 'm', 'name': 'Loader', 'category_code': 'MACHINES', 'insurance_expiry': later});
    final v = Vehicle.fromJson({'id': 'v', 'name': 'Truck', 'registration_expiry': soon});
    expect(m.isMachine, isTrue);
    expect(m.documentsDueSoon, isFalse);
    expect(v.isMachine, isFalse);
    expect(v.documentsDueSoon, isTrue);
  });

  test('Product low-stock and shop orders map both directions', () {
    final p = Product.fromJson({'id': 'p', 'name': 'Rebar', 'current_quantity': 4, 'min_stock_level': 4, 'stock_value': 10});
    expect(p.lowStock, isTrue);
    final sale = ShopOrder.sale({'id': 's', 'invoice_number': 'S-1', 'customer_id': 'c', 'total_amount': 900, 'discount': 100, 'payment_status': 'paid', 'sale_date': '2026-12-01'});
    final purchase = ShopOrder.purchase({'id': 'q', 'invoice_number': 'P-1', 'supplier_id': 's', 'total_cost': 500, 'payment_status': 'pending', 'purchase_date': '2026-12-02'});
    expect(sale.total, 900);
    expect(sale.discount, 100);
    expect(purchase.total, 500);
    expect(purchase.partyId, 's');
  });

  test('Rent balance and party outstanding', () {
    final r = RentalTxn.fromJson({'id': 'r', 'period_month': '2026-12-01', 'amount_due': 20000, 'amount_paid': 15000, 'status': 'partial'});
    expect(r.balance, 5000);
    expect(Party.fromJson({'id': 's', 'name': 'Supplier', 'outstanding_payable': 300}).outstanding, 300);
    expect(Party.fromJson({'id': 'c', 'name': 'Customer', 'outstanding_balance': 120}).outstanding, 120);
  });

  test('Summary tolerates missing periods', () {
    final s = Summary.fromJson({'this_month': {'revenue': 10, 'expense': 4, 'net_profit': 6}, 'cash_and_bank_balance': 50});
    expect(s.month.profit, 6);
    expect(s.today.revenue, 0);
    expect(s.currency, 'ETB');
  });

  test('TxnQuery picks the endpoint and resets filters', () {
    const q = TxnQuery(kind: 'expense', unitId: 'u', category: 'fuel', page: 3);
    expect(q.path, '/expenses');
    final cleared = q.copyWith(page: 1, clearUnit: true, clearCategory: true);
    expect(cleared.unitId, isNull);
    expect(cleared.category, isNull);
    expect(cleared.page, 1);
    expect(cleared, const TxnQuery(kind: 'expense'));
  });

  test('Fmt formats money and humanizes codes', () {
    expect(Fmt.money(1234.5), 'ETB 1,234.50');
    expect(Fmt.humanize('gold_sale'), 'Gold Sale');
    expect(Fmt.percent(12.345), '12.3%');
  });
}
