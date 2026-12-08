// Navigation through the real router: list rows open their detail pages
// and back returns to the list.
import 'package:assetflow_mobile/core/api_client.dart';
import 'package:assetflow_mobile/core/theme.dart';
import 'package:assetflow_mobile/router.dart';
import 'package:assetflow_mobile/state/auth_provider.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/fake_api.dart';
import 'support/realistic_api.dart';

Future<(ProviderContainer, FakeApi)> _app(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1080, 2340);
  tester.view.devicePixelRatio = 2.75;
  addTearDown(tester.view.reset);
  FlutterSecureStorage.setMockInitialValues({});
  final api = realisticApi()
    ..on('GET /vehicles/v1/profitability', {'vehicle_id': 'v1', 'revenue': 402000, 'expenses': 151000, 'profit': 251000, 'mileage': 18000})
    ..on('GET /vehicles/v1/maintenance', [])
    ..on('GET /properties/h1/dashboard', {'collected': 45000, 'outstanding': 0, 'expenses': 2000, 'net_profit': 43000})
    ..on('GET /properties/h1/rent-history', [])
    ..on('GET /properties/h1/tenants', []);
  ApiClient.instance.dio.httpClientAdapter = api;
  final c = ProviderContainer(overrides: [
    authProvider.overrideWith((ref) => AuthNotifier.withState(AuthState.authenticated(testUser()))),
  ]);
  addTearDown(c.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(container: c, child: MaterialApp.router(theme: AppTheme.light(), routerConfig: c.read(routerProvider))));
  await settle(tester);
  return (c, api);
}

void main() {
  testWidgets('vehicle row opens its detail page; back returns', (tester) async {
    final (c, _) = await _app(tester);
    c.read(routerProvider).push('/vehicles');
    await settle(tester);
    expect(find.text('Isuzu FSR AA-3-B4521'), findsOneWidget);
    await tester.tap(find.text('Isuzu FSR AA-3-B4521'));
    await settle(tester);
    expect(find.byTooltip('Edit'), findsOneWidget, reason: 'detail page shown');
    await tester.pageBack();
    await settle(tester);
    expect(find.text('Isuzu FSR AA-3-B4521'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('editing a vehicle sends the typed plate and shows it', (tester) async {
    final (c, api) = await _app(tester);
    var plate = 'AA-3-B4521';
    api
      ..onFn('GET /vehicles', (_) => [
            {'id': 'v1', 'name': 'Isuzu FSR AA-3-B4521', 'category_code': 'VEHICLES', 'status': 'active', 'plate_number': plate},
          ])
      ..onFn('PATCH /vehicles/v1', (h) {
        plate = (h.body as Map)['plate_number'] as String;
        return {'id': 'v1', 'name': 'Isuzu FSR AA-3-B4521', 'plate_number': plate};
      });
    c.read(routerProvider).push('/vehicles');
    await settle(tester);
    await tester.tap(find.text('Isuzu FSR AA-3-B4521'));
    await settle(tester);
    await tester.tap(find.byTooltip('Edit'));
    await settle(tester);
    await tester.enterText(find.widgetWithText(TextFormField, 'Plate number'), 'AA-3-C9999');
    await tester.ensureVisible(find.widgetWithText(FilledButton, 'Save'));
    await tester.tap(find.widgetWithText(FilledButton, 'Save'));
    await settle(tester);
    expect(api.calls('PATCH', '/vehicles/v1').single.body, containsPair('plate_number', 'AA-3-C9999'));
    expect(find.text('AA-3-C9999'), findsOneWidget, reason: 'detail page shows the new plate');
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('rental house row opens its detail page', (tester) async {
    final (c, _) = await _app(tester);
    c.read(routerProvider).push('/properties');
    await settle(tester);
    await tester.tap(find.text('Bole Villa 2'));
    await settle(tester);
    expect(find.text('Record rent'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
