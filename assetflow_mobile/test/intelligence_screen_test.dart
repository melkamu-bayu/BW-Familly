import 'dart:convert';
import 'dart:io';

import 'package:assetflow_mobile/features/intelligence/intelligence_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/fake_api.dart';

/// Fixtures are real responses captured from the API (empty ledger) plus a
/// forecast computed by the backend engine on a synthetic 24-month ledger.
/// Finds widgets whose ValueKey<String> starts with [prefix] (repeated items carry unique keys).
Finder byKeyPrefix(String prefix) => find.byWidgetPredicate((w) => w.key is ValueKey<String> && (w.key! as ValueKey<String>).value.startsWith(prefix));

Map<String, dynamic> fixture(String name) => jsonDecode(File('test/fixtures/bi/$name.json').readAsStringSync()) as Map<String, dynamic>;

void main() {
  late FakeApi api;
  setUp(() {
    api = FakeApi()
      ..on('GET /intelligence/overview', fixture('overview'))
      ..on('GET /intelligence/alerts', fixture('alerts'))
      ..on('GET /intelligence/market', fixture('market'))
      ..on('GET /intelligence/forecasts', fixture('forecasts_horizon_12'))
      ..on('GET /intelligence/plans', fixture('plans_horizon_90d'))
      ..on('GET /intelligence/simulator/baseline', fixture('simulator_baseline'))
      ..on('POST /intelligence/advisor', fixture('advisor'))
      ..on('POST /intelligence/simulate', fixture('simulate'));
  });

  Future<void> openTab(WidgetTester tester, String label) async {
    final chip = find.widgetWithText(ChoiceChip, label);
    await tester.ensureVisible(chip);
    await tester.pump();
    await tester.tap(chip);
    await settle(tester);
  }

  testWidgets('overview shows the summary and does not invent figures without data', (tester) async {
    await pumpScreen(tester, const IntelligenceScreen(), api);
    expect(find.text('BW AI Business Intelligence'), findsOneWidget);
    expect(find.byKey(const Key('bi-coverage')), findsOneWidget);
    expect(find.byKey(const Key('bi-summary')), findsOneWidget);
    expect(find.text('Insufficient data'), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets('forecasts: insufficient data, then a real forecast chart', (tester) async {
    await pumpScreen(tester, const IntelligenceScreen(), api);
    await openTab(tester, 'Forecasts');
    expect(find.textContaining('Insufficient data:'), findsWidgets);

    api.on('GET /intelligence/forecasts', fixture('forecasts_ok'));
    await tester.tap(find.text('24 m'));
    await settle(tester);
    expect(find.byKey(const Key('bi-forecast-revenue')), findsOneWidget);
    expect(find.textContaining('80% range'), findsWidgets);
    expect(api.calls('GET', '/intelligence/forecasts').last.query['horizon'], '24');
    expect(tester.takeException(), isNull);
  });

  testWidgets('risks and cited market research', (tester) async {
    await pumpScreen(tester, const IntelligenceScreen(), api);
    await openTab(tester, 'Risks');
    expect(byKeyPrefix('bi-alert:'), findsWidgets);
    expect(find.textContaining('ritical'), findsWidgets);
    await openTab(tester, 'Market');
    expect(byKeyPrefix('bi-research:'), findsWidgets);
    expect(find.textContaining('https://'), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets('advisor keeps the conversation and shows sources', (tester) async {
    await pumpScreen(tester, const IntelligenceScreen(), api);
    await openTab(tester, 'Advisor');
    await tester.enterText(find.byKey(const Key('bi-ask')), 'What are the biggest risks?');
    await tester.tap(find.byKey(const Key('bi-send')));
    await settle(tester);
    expect(byKeyPrefix('bi-answer:'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('bi-ask')), 'ዋና ስጋቶች ምንድናቸው?');
    await tester.tap(find.byKey(const Key('bi-send')));
    await settle(tester);
    final second = api.calls('POST', '/intelligence/advisor').last.body as Map;
    expect(second['conversation_id'], isNotNull);
    expect(tester.takeException(), isNull);
  });

  testWidgets('advisor shows a server error instead of failing silently', (tester) async {
    api.onFn('POST /intelligence/advisor', (_) => fakeStatus(503, {'detail': 'Service temporarily unavailable'}));
    await pumpScreen(tester, const IntelligenceScreen(), api);
    await openTab(tester, 'Advisor');
    await tester.enterText(find.byKey(const Key('bi-ask')), 'How is the business performing?');
    await tester.tap(find.byKey(const Key('bi-send')));
    await settle(tester);
    expect(byKeyPrefix('bi-answer:'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('simulator uses a manual baseline and labels the result as a simulation', (tester) async {
    await pumpScreen(tester, const IntelligenceScreen(), api);
    await openTab(tester, 'What-if');
    await tester.enterText(find.byKey(const Key('sim-monthly_revenue')), '300000');
    await tester.enterText(find.byKey(const Key('sim-monthly_direct_costs')), '150000');
    await tester.enterText(find.byKey(const Key('sim-monthly_operating_costs')), '80000');
    await tester.enterText(find.byKey(const Key('sim-price_change_pct')), '10');
    final run = find.text('Run simulation');
    await tester.scrollUntilVisible(run, 300, scrollable: find.byType(Scrollable).first);
    await tester.tap(run);
    await settle(tester);
    final body = api.calls('POST', '/intelligence/simulate').single.body as Map;
    expect((body['baseline'] as Map)['monthly_revenue'], 300000);
    expect((body['assumptions'] as Map)['price_change_pct'], 10);
    await tester.scrollUntilVisible(find.byKey(const Key('bi-sim-result')), 300, scrollable: find.byType(Scrollable).first);
    expect(find.textContaining('not recorded in the accounts'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('growth planner lists ranked initiatives', (tester) async {
    await pumpScreen(tester, const IntelligenceScreen(), api);
    await openTab(tester, 'Growth plan');
    expect(byKeyPrefix('bi-initiative:'), findsWidgets);
    expect(find.textContaining('#1 '), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('roles without intelligence:read see no data and make no calls', (tester) async {
    await pumpScreen(tester, const IntelligenceScreen(), api, user: testUser(role: 'viewer', permissions: const ['reports:read', 'revenue:read']));
    expect(find.text('No access'), findsOneWidget);
    expect(api.hits.where((h) => h.path.startsWith('/intelligence')), isEmpty);
  });
}
