// Visual review screenshots of the real app shell, rendered with the
// Roboto and Material Icons fonts against a fake API holding realistic
// data. Not part of the normal test run; generate with:
//   flutter test --update-goldens --dart-define=SCREENSHOTS=true test/screenshots
// (CI workflow "Mobile screenshots" does this and publishes the PNGs.)
import 'dart:io';

import 'package:assetflow_mobile/core/api_client.dart';
import 'package:assetflow_mobile/core/theme.dart';
import 'package:assetflow_mobile/router.dart';
import 'package:assetflow_mobile/state/auth_provider.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import '../support/fake_api.dart';

const _enabled = bool.fromEnvironment('SCREENSHOTS');
final _shot = GlobalKey();

Future<void> _loadFonts() async {
  final root = Platform.environment['FLUTTER_ROOT'];
  final dir = Directory('$root/bin/cache/artifacts/material_fonts');
  final roboto = FontLoader('Roboto');
  for (final f in dir.listSync().whereType<File>().where((f) => f.path.contains('Roboto-'))) {
    roboto.addFont(Future.value(ByteData.view((await f.readAsBytes()).buffer)));
  }
  await roboto.load();
  final icons = FontLoader('MaterialIcons')
    ..addFont(Future.value(ByteData.view(File('${dir.path}/MaterialIcons-Regular.otf').readAsBytesSync().buffer)));
  await icons.load();
}

Map<String, dynamic> _p(num r, num e) => {'revenue': r, 'expense': e, 'net_profit': r - e};

FakeApi _realisticApi() {
  final api = FakeApi();
  final accounts = [
    {'id': 'a1', 'name': 'Main Cash', 'account_type': 'cash', 'currency': 'ETB', 'status': 'active', 'current_balance': 184250},
    {'id': 'a2', 'name': 'Commercial Bank of Ethiopia — Merkato branch', 'account_type': 'bank', 'currency': 'ETB', 'status': 'active', 'current_balance': 2436900.5},
    {'id': 'a3', 'name': 'telebirr business wallet', 'account_type': 'mobile_money', 'currency': 'ETB', 'status': 'active', 'current_balance': 38400},
  ];
  final units = [
    {'id': 'u1', 'name': 'Isuzu FSR AA-3-B4521', 'unit_type': 'vehicle', 'category_code': 'VEHICLES', 'category_name': 'Vehicles'},
    {'id': 'u2', 'name': 'EX-3952', 'unit_type': 'vehicle', 'category_code': 'MACHINES', 'category_name': 'Machines'},
    {'id': 'u3', 'name': 'Bole Villa 2', 'unit_type': 'property', 'category_code': 'PROPERTIES', 'category_name': 'Rental houses'},
    {'id': 'u4', 'name': 'Construction shop', 'unit_type': 'shop', 'category_code': 'SHOP', 'category_name': 'Shop'},
  ];
  api
    ..on('GET /dashboard/summary', {
      'today': _p(42500, 9800),
      'this_month': _p(1268400, 512750),
      'all_time': _p(18420000, 9310500),
      'cash_and_bank_balance': 2659550.5,
      'currency': 'ETB',
    })
    ..on('GET /dashboard/business-performance', [
      {'category': 'Vehicles', 'code': 'VEHICLES', 'revenue': 612000, 'expense': 238000, 'profit': 374000, 'percentage_contribution': 48},
      {'category': 'Machines', 'code': 'MACHINES', 'revenue': 356000, 'expense': 149500, 'profit': 206500, 'percentage_contribution': 28},
      {'category': 'Rental houses', 'code': 'PROPERTIES', 'revenue': 180000, 'expense': 41250, 'profit': 138750, 'percentage_contribution': 14},
      {'category': 'Shop', 'code': 'SHOP', 'revenue': 120400, 'expense': 84000, 'profit': 36400, 'percentage_contribution': 10},
    ])
    ..on('GET /analytics/trends', {
      'points': [
        for (var w = 38; w <= 49; w++)
          {'period_label': '2026-W$w', 'revenue': 230000 + (w % 5) * 41000 + w * 900, 'expense': 98000 + (w % 3) * 27000, 'profit': 0},
      ]
    })
    ..on('GET /analytics/insights', [
      {'text': 'Fuel spend on machines is up 18% compared with last month.', 'category': 'machines', 'severity': 'warning'},
      {'text': 'Bole Villa 2 rent for December is still outstanding.', 'category': 'properties', 'severity': 'info'},
    ])
    ..on('GET /shop/products', [
      {'id': 'p1', 'name': 'Dangote cement 50 kg', 'unit': 'bag', 'current_quantity': 6, 'min_stock_level': 40, 'selling_price': 1150, 'purchase_price': 960, 'stock_value': 5760},
      {'id': 'p2', 'name': 'Rebar 12 mm', 'unit': 'piece', 'current_quantity': 320, 'min_stock_level': 100, 'selling_price': 640, 'purchase_price': 540, 'stock_value': 172800},
    ])
    ..on('GET /notifications', [
      {'id': 'n1', 'type': 'rent_overdue', 'title': 'Rent overdue: Bole Villa 2', 'body': 'ETB 45,000 outstanding for December', 'is_read': false, 'created_at': '2026-12-07T09:00:00Z'},
      {'id': 'n2', 'type': 'low_stock', 'title': 'Low stock: Dangote cement 50 kg', 'body': '6 bags left (alert level 40)', 'is_read': false, 'created_at': '2026-12-07T08:00:00Z'},
    ])
    ..on('GET /accounts', accounts)
    ..on('GET /business-units', units)
    ..on('GET /expenses', [
      {'id': 't1', 'transaction_code': 'EXP-0412', 'business_unit_id': 'u2', 'account_id': 'a1', 'category': 'fuel', 'amount': 18500, 'currency': 'ETB', 'payment_status': 'paid', 'txn_date': '2026-12-07'},
      {'id': 't2', 'transaction_code': 'EXP-0411', 'business_unit_id': 'u1', 'account_id': 'a2', 'category': 'maintenance', 'amount': 42300, 'currency': 'ETB', 'payment_status': 'paid', 'txn_date': '2026-12-06'},
    ])
    ..on('GET /revenue', [
      {'id': 'r1', 'transaction_code': 'REV-0988', 'business_unit_id': 'u1', 'account_id': 'a2', 'category': 'transport_income', 'amount': 65000, 'currency': 'ETB', 'payment_status': 'received', 'txn_date': '2026-12-07'},
      {'id': 'r2', 'transaction_code': 'REV-0987', 'business_unit_id': 'u3', 'account_id': 'a2', 'category': 'rent_income', 'amount': 45000, 'currency': 'ETB', 'payment_status': 'received', 'txn_date': '2026-12-05'},
    ])
    ..on('GET /vehicles', [
      {'id': 'v1', 'name': 'Isuzu FSR AA-3-B4521', 'category_code': 'VEHICLES', 'status': 'active'},
      {'id': 'v2', 'name': 'EX-3952', 'category_code': 'MACHINES', 'status': 'active'},
    ])
    ..on('GET /properties', [
      {'id': 'h1', 'name': 'Bole Villa 2', 'status': 'occupied', 'monthly_rent': 45000},
    ])
    ..on('GET /shop/dashboard', {'revenue': 120400, 'cogs': 84000, 'gross_profit': 36400, 'expenses': 6000, 'net_profit': 30400, 'low_stock_count': 1})
    ..on('GET /projects/gold-mining/dashboard', {'name': 'Gold mining — Shakiso', 'status': 'active', 'total_investment': 3200000, 'total_expenses': 940000, 'total_revenue': 1350000, 'net_profit': 410000, 'roi': 12.8});
  return api;
}

Future<ProviderContainer> _pumpApp(WidgetTester tester, Size logical, {bool signedIn = true}) async {
  const dpr = 2.75;
  tester.view.physicalSize = logical * dpr;
  tester.view.devicePixelRatio = dpr;
  tester.view.padding = const FakeViewPadding(top: 24 * dpr, bottom: 48 * dpr);
  tester.view.viewPadding = const FakeViewPadding(top: 24 * dpr, bottom: 48 * dpr);
  addTearDown(tester.view.reset);
  FlutterSecureStorage.setMockInitialValues({});
  ApiClient.instance.dio.httpClientAdapter = _realisticApi();
  final container = ProviderContainer(overrides: [
    authProvider.overrideWith((ref) => AuthNotifier.withState(signedIn ? AuthState.authenticated(testUser(fullName: 'BW Family')) : const AuthState.unauthenticated())),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: RepaintBoundary(
      key: _shot,
      child: MaterialApp.router(debugShowCheckedModeBanner: false, theme: AppTheme.light(), routerConfig: container.read(routerProvider)),
    ),
  ));
  await settle(tester);
  return container;
}

Future<void> _snap(WidgetTester tester, String name) async {
  await settle(tester);
  await tester.pump(const Duration(milliseconds: 600));
  await expectLater(find.byKey(_shot), matchesGoldenFile('shots/$name.png'));
}

void main() {
  setUpAll(() async {
    if (!_enabled) return;
    await _loadFonts();
    sqfliteFfiInit();
    databaseFactory = databaseFactoryFfi;
  });

  for (final size in const [Size(393, 851), Size(320, 640)]) {
    final tag = '${size.width.toInt()}w';
    testWidgets('screenshots $tag', (tester) async {
      final c = await _pumpApp(tester, size);
      final router = c.read(routerProvider);
      await _snap(tester, '${tag}_01_home');

      router.go('/money');
      await _snap(tester, '${tag}_02_money');

      // Record expense form with the account menu and category sheet open.
      await tester.tap(find.text('Expenses').first);
      await settle(tester);
      await tester.tap(find.byType(FloatingActionButton));
      await _snap(tester, '${tag}_03_expense_form');
      await tester.tap(find.text('Paid from account'));
      await _snap(tester, '${tag}_04_account_menu');
      await tester.tap(find.text('Main Cash').last);
      await settle(tester);
      await tester.tap(find.text('Category'));
      await _snap(tester, '${tag}_05_category_sheet');
      await tester.tapAt(const Offset(10, 60));
      await settle(tester);
      await tester.tapAt(const Offset(10, 60));
      await settle(tester);

      router.go('/assets');
      await _snap(tester, '${tag}_06_assets');
      router.go('/more');
      await _snap(tester, '${tag}_07_more');
      router.push('/notifications');
      await _snap(tester, '${tag}_08_notifications');
    }, skip: !_enabled);

    testWidgets('screenshot login $tag', (tester) async {
      await _pumpApp(tester, size, signedIn: false);
      await _snap(tester, '${tag}_00_login');
    }, skip: !_enabled);
  }
}
