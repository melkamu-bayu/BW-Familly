import 'package:assetflow_mobile/core/config.dart';
import 'package:assetflow_mobile/features/assets/assets_screen.dart';
import 'package:assetflow_mobile/features/audit/audit_screen.dart';
import 'package:assetflow_mobile/features/dashboard/dashboard_screen.dart';
import 'package:assetflow_mobile/features/notifications/notifications_screen.dart';
import 'package:assetflow_mobile/features/reports/reports_screen.dart';
import 'package:assetflow_mobile/features/shop/shop_screen.dart';
import 'package:assetflow_mobile/features/transactions/transactions_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/fake_api.dart';

Map<String, dynamic> _period(num rev, num exp) => {'revenue': rev, 'expense': exp, 'net_profit': rev - exp};

void main() {
  late FakeApi api;
  setUp(() => api = FakeApi());

  testWidgets('dashboard shows live KPIs, trend and insights', (tester) async {
    api
      ..on('GET /dashboard/summary', {
        'today': _period(1000, 200),
        'this_month': _period(250000, 90000),
        'all_time': _period(900000, 400000),
        'cash_and_bank_balance': 1234567.5,
        'currency': 'ETB',
      })
      ..on('GET /dashboard/business-performance', [
        {'category': 'Vehicles', 'code': 'VEHICLES', 'revenue': 120000, 'expense': 30000, 'profit': 90000, 'percentage_contribution': 48},
      ])
      ..on('GET /analytics/trends', {'points': [
        {'period_label': '2026-W48', 'revenue': 50000, 'expense': 20000, 'profit': 30000},
        {'period_label': '2026-W49', 'revenue': 60000, 'expense': 25000, 'profit': 35000},
      ]})
      ..on('GET /analytics/insights', [
        {'text': 'Fuel spend is up 18% this month', 'category': 'vehicles', 'severity': 'warning'},
      ])
      ..on('GET /shop/products', []);
    await pumpScreen(tester, const DashboardScreen(), api);

    expect(find.text('ETB 1,234,567.50'), findsOneWidget);
    expect(find.text('ETB 250,000.00'), findsOneWidget);
    await tester.scrollUntilVisible(find.text('Fuel spend is up 18% this month'), 300, scrollable: find.byType(Scrollable).first);
    expect(find.text('Fuel spend is up 18% this month'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('home header shows the logo, full product name and unread badge', (tester) async {
    api
      ..on('GET /dashboard/summary', {'this_month': _period(1, 1), 'cash_and_bank_balance': 0})
      ..on('GET /notifications', [
        {'id': 'n1', 'type': 'low_stock', 'title': 'Low stock', 'is_read': false, 'created_at': '2026-12-07T09:00:00Z'},
        {'id': 'n2', 'type': 'rent_overdue', 'title': 'Rent overdue', 'is_read': false, 'created_at': '2026-12-07T09:00:00Z'},
      ]);
    await pumpScreen(tester, const DashboardScreen(), api, user: testUser(fullName: 'BW Family'));

    final heading = find.byWidgetPredicate((w) => w is Text && (w.data ?? '').replaceAll('\u00A0', ' ') == 'BW Familly Asset Manager');
    expect(heading, findsOneWidget);
    expect(AppConfig.appName, 'BW Familly Asset Manager');
    expect(find.text('Dashboard'), findsNothing);
    expect(find.byWidgetPredicate((w) => w is Semantics && w.properties.label == 'BW Familly logo'), findsOneWidget);
    expect(find.text('Welcome back, BW.'), findsOneWidget);
    expect(find.text('2'), findsOneWidget, reason: 'unread badge');
    // fixed header: the title lives in the app bar, on one line
    expect(find.descendant(of: find.byType(AppBar), matching: heading), findsOneWidget);
    final title = tester.widget<Text>(heading);
    expect(title.maxLines, 1);
    expect(find.ancestor(of: heading, matching: find.byType(FittedBox)), findsOneWidget);
    // logo, heading and bell share one row; heading sits right of the logo
    final logo = tester.getRect(find.byWidgetPredicate((w) => w is Semantics && w.properties.label == 'BW Familly logo'));
    final before = tester.getRect(heading);
    expect(before.left, greaterThan(logo.right));
    // the heading stays where it is while the page scrolls
    await tester.drag(find.byType(Scrollable).first, const Offset(0, -400));
    await settle(tester);
    expect(tester.getRect(heading), before);
    expect(tester.takeException(), isNull);
  });

  testWidgets('dashboard shows a retryable error when the server fails', (tester) async {
    api.on('GET /dashboard/summary', {'detail': 'Database unavailable'}, status: 503);
    await pumpScreen(tester, const DashboardScreen(), api);
    // requestWithRetry waits ~20 s for a waking server; let it run out.
    for (var i = 0; i < 25; i++) {
      await tester.pump(const Duration(seconds: 1));
    }
    expect(find.textContaining('Retry'), findsWidgets);
  });

  testWidgets('a waking server (Cloudflare 520) is retried and the page loads', (tester) async {
    var calls = 0;
    api
      ..onFn('GET /dashboard/summary', (_) {
        calls++;
        if (calls <= 2) {
          return fakeStatus(520, {'error': 'The origin web server returned an invalid or incomplete response to Cloudflare.'});
        }
        return {'this_month': _period(250000, 90000), 'cash_and_bank_balance': 1234567.5};
      });
    await pumpScreen(tester, const DashboardScreen(), api);
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(seconds: 1));
    }
    expect(calls, 3);
    expect(find.text('ETB 1,234,567.50'), findsOneWidget);
    expect(find.textContaining('Cloudflare'), findsNothing);
  });

  testWidgets('a server that stays down shows a plain message, never proxy text', (tester) async {
    api.on('GET /dashboard/summary', {'error': 'The origin web server returned an invalid or incomplete response to Cloudflare.'}, status: 520);
    await pumpScreen(tester, const DashboardScreen(), api);
    for (var i = 0; i < 25; i++) {
      await tester.pump(const Duration(seconds: 1));
    }
    expect(find.textContaining('Cloudflare'), findsNothing);
    expect(find.text('The server is starting up or busy. Please wait a moment and try again.'), findsOneWidget);
    expect(find.textContaining('Retry'), findsWidgets);
  });

  testWidgets('assets hub only shows modules the role may read', (tester) async {
    api.on('GET /vehicles', [
      {'id': 'v1', 'name': 'Isuzu FSR', 'category_code': 'VEHICLES', 'status': 'active'},
      {'id': 'm1', 'name': 'CAT 320', 'category_code': 'MACHINES', 'status': 'active'},
    ]);
    await pumpScreen(tester, const AssetsScreen(), api, user: testUser(role: 'driver', permissions: ['vehicles:read']));

    expect(find.text('Vehicles & machines'), findsOneWidget);
    expect(find.text('1 vehicles · 1 machines'), findsOneWidget);
    expect(find.text('Rental houses'), findsNothing);
    expect(find.text('Construction shop'), findsNothing);
    expect(api.calls('GET', '/shop/dashboard'), isEmpty, reason: 'no request for modules the user cannot see');
  });

  testWidgets('revenue list renders rows and hides record button for viewers', (tester) async {
    api
      ..on('GET /business-units', [
        {'id': 'u1', 'name': 'Truck 1', 'unit_type': 'vehicle', 'category_code': 'VEHICLES', 'category_name': 'Vehicles'},
      ])
      ..on('GET /revenue', [
        {'id': 't1', 'transaction_code': 'REV-0001', 'business_unit_id': 'u1', 'account_id': 'a1', 'category': 'transport_income', 'amount': 15000, 'currency': 'ETB', 'payment_status': 'received', 'txn_date': '2026-12-01'},
      ])
      ..on('GET /accounts', []);
    await pumpScreen(tester, const TransactionsScreen(), api, user: testUser(role: 'viewer', permissions: ['revenue:read', 'expense:read']));

    expect(find.text('+ETB 15,000.00'), findsOneWidget);
    expect(find.text('1 entry on this page · ETB 15,000.00'), findsOneWidget);
    expect(find.byType(FloatingActionButton), findsNothing);
  });

  testWidgets('sale form refuses to submit without an invoice number', (tester) async {
    api
      ..on('GET /shop/products', [
        {'id': 'p1', 'name': 'Cement 50kg', 'unit': 'bag', 'current_quantity': 5, 'min_stock_level': 10, 'selling_price': 1200, 'purchase_price': 950, 'stock_value': 4750},
      ])
      ..on('GET /shop/customers', [])
      ..on('GET /accounts', [
        {'id': 'a1', 'name': 'Cash box', 'account_type': 'cash', 'currency': 'ETB', 'status': 'active', 'current_balance': 100},
      ]);
    await pumpScreen(tester, const Scaffold(body: SingleChildScrollView(child: OrderForm(isSale: true))), api);

    await tester.tap(find.text('Record sale'));
    await settle(tester);
    expect(find.text('Invoice number is required'), findsOneWidget);
    expect(api.calls('POST', '/shop/sales'), isEmpty);
  });

  testWidgets('reports P&L shows consolidated figures for the period', (tester) async {
    final line = {'label': 'All businesses', 'revenue': 500000, 'expenses': 320000, 'profit': 180000};
    api.on('GET /reports/profit-loss', {
      'period_from': '2026-12-01',
      'period_to': '2026-12-08',
      'consolidated': line,
      'by_category': [
        {'label': 'Vehicles', 'revenue': 300000, 'expenses': 200000, 'profit': 100000},
      ],
    });
    await pumpScreen(tester, const ReportsScreen(), api);

    expect(find.text('ETB 180,000.00'), findsOneWidget);
    expect(find.text('Vehicles'), findsOneWidget);
    final q = api.calls('GET', '/reports/profit-loss').first.query;
    expect(q['date_from'], isNotNull);
    expect(q['date_to'], isNotNull);
  });

  testWidgets('reports are blocked for roles without reports:read', (tester) async {
    await pumpScreen(tester, const ReportsScreen(), api, user: testUser(role: 'driver', permissions: ['vehicles:read']));
    expect(find.text('No access'), findsOneWidget);
    expect(api.hits, isEmpty);
  });

  testWidgets('marking a notification read calls the API and refreshes', (tester) async {
    var read = false;
    api
      ..onFn('GET /notifications', (_) => [
            {'id': 'n1', 'type': 'rent_overdue', 'title': 'Rent overdue: Villa 2', 'body': 'ETB 20,000 outstanding', 'is_read': read, 'created_at': '2026-12-07T09:00:00Z'},
          ])
      ..onFn('PATCH /notifications/n1/read', (_) {
        read = true;
        return {'id': 'n1', 'is_read': true};
      });
    await pumpScreen(tester, const NotificationsScreen(), api);

    expect(find.text('Rent overdue: Villa 2'), findsOneWidget);
    await tester.tap(find.byTooltip('Mark as read'));
    await settle(tester);
    expect(api.calls('PATCH', '/notifications/n1/read'), hasLength(1));
    expect(find.byTooltip('Mark as read'), findsNothing);
  });

  testWidgets('audit trail requires audit:read', (tester) async {
    await pumpScreen(tester, const AuditScreen(), api, user: testUser(role: 'accountant', permissions: ['revenue:read']));
    expect(find.text('No access'), findsOneWidget);
    expect(api.hits, isEmpty);
  });

  testWidgets('audit trail lists entries with paging info', (tester) async {
    api.on('GET /audit-logs', {
      'items': [
        {'id': 'x1', 'entity_type': 'vehicle', 'entity_id': 'v1', 'action': 'update', 'user_email': 'owner@example.com', 'created_at': '2026-12-07T10:00:00Z', 'previous_value': {'status': 'active'}, 'new_value': {'status': 'maintenance'}},
      ],
      'total': 1,
    });
    await pumpScreen(tester, const AuditScreen(), api);
    expect(find.text('Vehicle · Update'), findsOneWidget);
    expect(find.textContaining('1 entry'), findsOneWidget);
  });
}
