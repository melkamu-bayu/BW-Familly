// Visual review screenshots of the real app shell, rendered with the
// Roboto and Material Icons fonts against a fake API holding realistic
// data. Not part of the normal test run; generate with:
//   flutter test --update-goldens --dart-define=SCREENSHOTS=true test/screenshots
// (CI workflow "Mobile screenshots" does this and publishes the PNGs.)
import 'package:assetflow_mobile/core/api_client.dart';
import 'package:assetflow_mobile/core/theme.dart';
import 'package:assetflow_mobile/router.dart';
import 'package:assetflow_mobile/state/auth_provider.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import '../support/fake_api.dart';
import '../support/realistic_api.dart';

const _enabled = bool.fromEnvironment('SCREENSHOTS');
final _shot = GlobalKey();

Future<ProviderContainer> _pumpApp(WidgetTester tester, Size logical, {bool signedIn = true}) async {
  const dpr = 2.75;
  tester.view.physicalSize = logical * dpr;
  tester.view.devicePixelRatio = dpr;
  tester.view.padding = const FakeViewPadding(top: 24 * dpr, bottom: 48 * dpr);
  tester.view.viewPadding = const FakeViewPadding(top: 24 * dpr, bottom: 48 * dpr);
  addTearDown(tester.view.reset);
  FlutterSecureStorage.setMockInitialValues({});
  ApiClient.instance.dio.httpClientAdapter = realisticApi();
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
  // decode the logo before the first capture (image decoding is real async)
  await tester.runAsync(() => precacheImage(const AssetImage('assets/bw_logo.png'), tester.element(find.byKey(_shot))));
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
    await loadRealFonts();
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

      router.go('/more');
      await settle(tester);
      router.push('/intelligence');
      await _snap(tester, '${tag}_09_bi_overview');
      Future<void> biTab(String label, String shot) async {
        final chip = find.widgetWithText(ChoiceChip, label);
        // The tab row scrolls away with long content: drag back to the top first.
        for (var i = 0; i < 6 && chip.evaluate().isEmpty; i++) {
          await tester.dragFrom(const Offset(200, 300), const Offset(0, 1200));
          await settle(tester);
        }
        await tester.ensureVisible(chip);
        await settle(tester);
        await tester.tap(chip);
        await _snap(tester, shot);
      }
      await biTab('Forecasts', '${tag}_10_bi_forecasts');
      await biTab('Risks', '${tag}_11_bi_risks');
      await biTab('Market', '${tag}_12_bi_market');
      await biTab('Advisor', '${tag}_13_bi_advisor');
      await tester.enterText(find.byKey(const Key('bi-ask')), 'What are the biggest risks?');
      await tester.tap(find.byKey(const Key('bi-send')));
      await _snap(tester, '${tag}_14_bi_advisor_answer');
      await biTab('Growth plan', '${tag}_15_bi_plan');
      await biTab('What-if', '${tag}_16_bi_simulator');
    }, skip: !_enabled);

    testWidgets('screenshot login $tag', (tester) async {
      await _pumpApp(tester, size, signedIn: false);
      await _snap(tester, '${tag}_00_login');
    }, skip: !_enabled);
  }
}
