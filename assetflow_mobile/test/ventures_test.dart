import 'package:assetflow_mobile/features/assets/assets_screen.dart';
import 'package:assetflow_mobile/features/ventures/venture_detail_screen.dart';
import 'package:assetflow_mobile/features/ventures/ventures_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/fake_api.dart';
import 'support/realistic_api.dart';

FakeApi _api() => FakeApi()
  ..on('GET /ventures/types', ventureTypesFixture)
  ..on('GET /ventures', [ventureSummaryFixture])
  ..on('GET /ventures/v1', ventureDetailFixture)
  ..on('GET /ventures/assets/available', {'items': availableAssetsFixture, 'categories': []});

Future<void> _pumpLong(WidgetTester tester) async {
  for (var i = 0; i < 12; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

void main() {
  testWidgets('ventures list shows businesses, KPIs and add button for super admin', (tester) async {
    final api = _api();
    await pumpScreen(tester, const VenturesScreen(), api);
    expect(find.text('Business Ventures'), findsOneWidget);
    expect(find.text('Gold Mining Project'), findsOneWidget);
    expect(find.textContaining('Shakiso, Guji Zone'), findsOneWidget);
    expect(find.text('Add business'), findsOneWidget);
    expect(find.byTooltip('Business types'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('managers can read ventures but not change them', (tester) async {
    final api = _api();
    await pumpScreen(tester, const VenturesScreen(), api, user: testUser(role: 'manager', permissions: ['ventures:read']));
    expect(find.text('Gold Mining Project'), findsOneWidget);
    expect(find.text('Add business'), findsNothing);
  });

  testWidgets('search sends the query to the API', (tester) async {
    final api = _api();
    await pumpScreen(tester, const VenturesScreen(), api);
    await tester.enterText(find.byType(TextField).first, 'shakiso');
    await _pumpLong(tester);
    expect(api.hits.any((h) => h.path == '/ventures' && h.query['search'] == 'shakiso'), isTrue, reason: '${api.hits}');
  });

  testWidgets('add business form validates and posts the fields', (tester) async {
    final api = _api()..onFn('POST /ventures', (h) => {...ventureDetailFixture, 'id': 'v9'});
    await pumpScreen(tester, const VenturesScreen(), api);
    await tester.tap(find.text('Add business'));
    await _pumpLong(tester);
    expect(find.text('Business name'), findsOneWidget);
    await tester.ensureVisible(find.text('Save'));
    await tester.tap(find.text('Save'));
    await _pumpLong(tester);
    expect(find.text('Business name is required'), findsOneWidget);
    expect(api.calls('POST', '/ventures'), isEmpty);

    await tester.enterText(find.widgetWithText(TextFormField, 'Business name'), 'Jimma Coffee');
    await tester.enterText(find.widgetWithText(TextFormField, 'Location'), 'Jimma');
    await tester.enterText(find.widgetWithText(TextFormField, 'Initial capital (ETB)'), '12.345');
    await tester.ensureVisible(find.text('Save'));
    await tester.tap(find.text('Save'));
    await _pumpLong(tester);
    expect(find.text('Enter a positive amount (at most 2 decimals)'), findsOneWidget);

    await tester.enterText(find.widgetWithText(TextFormField, 'Initial capital (ETB)'), '500000');
    await tester.ensureVisible(find.text('Save'));
    await tester.tap(find.text('Save'));
    await _pumpLong(tester);
    final body = api.calls('POST', '/ventures').single.body as Map;
    expect(body['name'], 'Jimma Coffee');
    expect(body['business_type_id'], 't1', reason: 'first active type is preselected');
    expect(body['location'], 'Jimma');
    expect(body['initial_capital'], '500000');
    expect(body['status'], 'active');
  });

  testWidgets('detail shows overview, assets, history and documents', (tester) async {
    final api = _api();
    await pumpScreen(tester, const VentureDetailScreen(ventureId: 'v1'), api);
    expect(find.text('Gold Mining Project'), findsWidgets);
    expect(find.text('Abebe Kebede'), findsOneWidget);
    expect(find.text('Open gold-mining project ledger'), findsOneWidget);

    await tester.tap(find.text('Assets (2)'));
    await _pumpLong(tester);
    expect(find.text('CAT 320 Excavator'), findsOneWidget);
    expect(find.text('Honda 7kVA Generator'), findsOneWidget);
    expect(find.text('Assign assets'), findsOneWidget);

    await tester.tap(find.text('History'));
    await _pumpLong(tester);
    expect(find.text('Isuzu FSR'), findsOneWidget);
    expect(find.textContaining('Moved to the shop'), findsOneWidget);

    await tester.tap(find.text('Documents (1)'));
    await _pumpLong(tester);
    expect(find.text('mining-licence-2026.pdf'), findsOneWidget);
    expect(find.text('Upload document'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('assigning an asset that belongs elsewhere asks to confirm the transfer', (tester) async {
    final api = _api()..onFn('POST /ventures/v1/assets', (h) => {'assigned': ['Toyota Hilux'], 'transferred': ['Isuzu FSR'], 'already_assigned': []});
    await pumpScreen(tester, const VentureDetailScreen(ventureId: 'v1'), api);
    await tester.tap(find.text('Assets (2)'));
    await _pumpLong(tester);
    await tester.tap(find.text('Assign assets'));
    await _pumpLong(tester);
    // assets already in this business are not offered
    expect(find.byKey(const ValueKey('pick-a1')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('pick-a4')));
    await tester.tap(find.byKey(const ValueKey('pick-a3')));
    await _pumpLong(tester);
    await tester.ensureVisible(find.text('Assign 2'));
    await tester.tap(find.text('Assign 2'));
    await _pumpLong(tester);
    expect(find.text('Transfer between businesses?'), findsOneWidget);
    await tester.tap(find.text('Transfer'));
    await _pumpLong(tester);
    final body = api.calls('POST', '/ventures/v1/assets').single.body as Map;
    expect((body['asset_ids'] as List).toSet(), {'a4', 'a3'});
    expect(body['transfer'], isTrue);
    expect(find.text('1 assigned, 1 transferred'), findsOneWidget);
  });

  testWidgets('removing an asset asks first and calls the API', (tester) async {
    final api = _api()..on('DELETE /ventures/v1/assets/a2', {'removed': 'Honda 7kVA Generator', 'asset_kept': true});
    await pumpScreen(tester, const VentureDetailScreen(ventureId: 'v1'), api);
    await tester.tap(find.text('Assets (2)'));
    await _pumpLong(tester);
    await tester.tap(find.byTooltip('Remove Honda 7kVA Generator'));
    await _pumpLong(tester);
    expect(find.text('Remove Honda 7kVA Generator?'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Remove'));
    await _pumpLong(tester);
    expect(api.calls('DELETE', '/ventures/v1/assets/a2'), hasLength(1));
  });

  testWidgets('business types: list, inactive marker, add type', (tester) async {
    final api = _api()..onFn('POST /ventures/types', (h) => {'id': 't9', 'name': 'Coffee Export', 'active': true, 'sort_order': 100, 'venture_count': 0});
    await pumpScreen(tester, const VentureTypesScreen(), api);
    expect(find.text('Gold Mining'), findsOneWidget);
    expect(find.text('Software Development'), findsOneWidget);
    expect(find.text('Inactive'), findsOneWidget);
    await tester.tap(find.text('Add type'));
    await _pumpLong(tester);
    await tester.enterText(find.widgetWithText(TextFormField, 'Type name'), 'Coffee Export');
    await tester.tap(find.text('Save'));
    await _pumpLong(tester);
    expect((api.calls('POST', '/ventures/types').single.body as Map)['name'], 'Coffee Export');
  });

  testWidgets('assets hub shows Business ventures instead of the project for ventures readers', (tester) async {
    final api = _api()..on('GET /projects/gold-mining/dashboard', {'name': 'Gold', 'status': 'active', 'net_profit': 1});
    await pumpScreen(tester, const AssetsScreen(), api, user: testUser(role: 'manager', permissions: ['ventures:read', 'projects:read']));
    expect(find.text('Business ventures'), findsOneWidget);
    expect(find.text('Gold mining project'), findsNothing);
    expect(find.textContaining('1 businesses'), findsOneWidget);
  });

  testWidgets('roles without ventures access keep the gold-mining project card', (tester) async {
    final api = _api()..on('GET /projects/gold-mining/dashboard', {'name': 'Gold', 'status': 'active', 'net_profit': 1});
    await pumpScreen(tester, const AssetsScreen(), api, user: testUser(role: 'viewer', permissions: ['projects:read']));
    expect(find.text('Business ventures'), findsNothing);
    expect(find.text('Gold mining project'), findsOneWidget);
    expect(api.calls('GET', '/ventures'), isEmpty);
  });
}
