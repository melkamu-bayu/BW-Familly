// Opens every screen of the app on small, standard and large phones, in
// portrait and landscape, at normal and large text, with the real Roboto
// font, and fails on any layout overflow or exception.
import 'package:assetflow_mobile/core/api_client.dart';
import 'package:assetflow_mobile/core/theme.dart';
import 'package:assetflow_mobile/router.dart';
import 'package:assetflow_mobile/state/auth_provider.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'support/fake_api.dart';
import 'support/realistic_api.dart';

const _routes = [
  '/dashboard', '/money', '/assets', '/reports', '/more',
  '/vehicles', '/properties', '/shop', '/project', '/accounts', '/notifications', '/audit',
  '/ventures', '/ventures/types', '/ventures/v1',
];

const _sizes = {
  'small 320x568': Size(320, 568),
  'standard 393x851': Size(393, 851),
  'large 480x1040': Size(480, 1040),
  'landscape 851x393': Size(851, 393),
};

void main() {
  setUpAll(() async {
    await loadRealFonts();
    sqfliteFfiInit();
    databaseFactory = databaseFactoryFfi;
  });

  for (final size in _sizes.entries) {
    for (final scale in const [1.0, 1.3]) {
      testWidgets('every screen lays out — ${size.key}, text ${scale}x', (tester) async {
        const dpr = 2.75;
        tester.view.physicalSize = size.value * dpr;
        tester.view.devicePixelRatio = dpr;
        final nav = size.value.width > size.value.height ? 0.0 : 48.0;
        tester.view.padding = FakeViewPadding(top: 24 * dpr, bottom: nav * dpr);
        tester.view.viewPadding = FakeViewPadding(top: 24 * dpr, bottom: nav * dpr);
        addTearDown(tester.view.reset);
        FlutterSecureStorage.setMockInitialValues({});
        ApiClient.instance.dio.httpClientAdapter = realisticApi();
        final c = ProviderContainer(overrides: [
          authProvider.overrideWith((ref) => AuthNotifier.withState(AuthState.authenticated(testUser(fullName: 'BW Family')))),
        ]);
        addTearDown(c.dispose);
        final router = c.read(routerProvider);
        await tester.pumpWidget(UncontrolledProviderScope(
          container: c,
          child: MaterialApp.router(
            theme: AppTheme.light(),
            routerConfig: router,
            builder: (context, child) => MediaQuery(
              data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)),
              child: child!,
            ),
          ),
        ));
        for (final route in _routes) {
          router.go(route);
          await settle(tester);
          final error = tester.takeException();
          expect(error, isNull, reason: '$route: $error');
          // scroll to the end so lazily built rows are laid out too
          final scrollables = find.byType(Scrollable).hitTestable();
          if (scrollables.evaluate().isNotEmpty) {
            await tester.drag(scrollables.first, const Offset(0, -3000));
            await settle(tester);
            final e2 = tester.takeException();
            expect(e2, isNull, reason: '$route (scrolled): $e2');
          }
        }
        // unmount, then let the sync-status database query (More tab) and
        // any in-flight requests finish their timers
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.pump(const Duration(seconds: 11));
      });
    }
  }
}
