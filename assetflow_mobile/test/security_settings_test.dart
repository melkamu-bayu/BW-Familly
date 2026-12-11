import 'package:assetflow_mobile/core/api_client.dart';
import 'package:assetflow_mobile/features/security/security_settings_screen.dart';
import 'package:assetflow_mobile/state/auth_provider.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/fake_api.dart';

Map<String, dynamic> _settings(int minutes, {bool isDefault = false}) => {
      'idle_timeout_minutes': minutes, 'is_default': isDefault, 'default': 15, 'min': 1, 'max': 15,
      'options': [1, 2, 3, 5, 10, 15],
    };

void main() {
  testWidgets('shows the current timeout and saves a new one to the account', (tester) async {
    final api = FakeApi()
      ..on('GET /auth/me/security', _settings(15, isDefault: true))
      ..onFn('PUT /auth/me/security', (h) => _settings((h.body as Map)['idle_timeout_minutes'] as int));
    FlutterSecureStorage.setMockInitialValues({});
    ApiClient.instance.dio.httpClientAdapter = api;
    final container = ProviderContainer(overrides: [
      authProvider.overrideWith((ref) => AuthNotifier.withState(AuthState.authenticated(testUser(idleTimeoutMinutes: 15)))),
    ]);
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const MaterialApp(home: SecuritySettingsScreen())));
    await settle(tester);
    expect(find.text('Automatic Logout After Inactivity'), findsOneWidget);
    expect(find.textContaining('15 minutes'), findsWidgets);
    expect(find.textContaining('(default)'), findsWidgets);
    for (final m in [1, 2, 3, 5, 10, 15]) {
      expect(find.byKey(ValueKey('idle-$m')), findsOneWidget);
    }
    expect(find.byKey(const ValueKey('idle-20')), findsNothing, reason: 'nothing above 15 minutes is offered');
    await tester.tap(find.byKey(const ValueKey('idle-5')));
    await tester.pump();
    await tester.ensureVisible(find.text('Save'));
    await tester.tap(find.text('Save'));
    await settle(tester);
    expect((api.calls('PUT', '/auth/me/security').single.body as Map)['idle_timeout_minutes'], 5);
    expect(container.read(authProvider).user!.idleTimeoutMinutes, 5, reason: 'the running timer uses the new value at once');
    expect(find.text('Saved: you will be logged out after 5 minutes of inactivity'), findsOneWidget);
  });

  test('reopening the app after the idle limit does not restore the session', () {
    final now = DateTime.utc(2026, 12, 11, 8, 0);
    final five = testUser(idleTimeoutMinutes: 5).toJson();
    expect(AuthNotifier.isIdleSinceLastUse(five, now.subtract(const Duration(minutes: 6)), now), isTrue);
    expect(AuthNotifier.isIdleSinceLastUse(five, now.subtract(const Duration(minutes: 4)), now), isFalse);
    // no saved preference -> 15 minutes; a stored value above 15 is never honoured
    final none = testUser().toJson();
    expect(AuthNotifier.isIdleSinceLastUse(none, now.subtract(const Duration(minutes: 14)), now), isFalse);
    expect(AuthNotifier.isIdleSinceLastUse(none, now.subtract(const Duration(minutes: 16)), now), isTrue);
    final tooLong = {...five, 'idle_timeout_minutes': 60};
    expect(AuthNotifier.isIdleSinceLastUse(tooLong, now.subtract(const Duration(minutes: 16)), now), isTrue);
    // nothing saved yet: the server decides
    expect(AuthNotifier.isIdleSinceLastUse(five, null, now), isFalse);
  });

  testWidgets('an idle sign-out shows the inactivity message and ends the session', (tester) async {
    FlutterSecureStorage.setMockInitialValues({'assetflow_refresh_token': 'r'});
    final api = FakeApi()..on('POST /auth/logout', null);
    ApiClient.instance.dio.httpClientAdapter = api;
    ApiClient.instance.signOutNotice = null;
    final notifier = AuthNotifier.withState(AuthState.authenticated(testUser(idleTimeoutMinutes: 5)));
    addTearDown(notifier.dispose);
    // the HTTP client needs real time (the widget test clock is fake)
    await tester.runAsync(() => notifier.logout(idle: true));
    expect(notifier.state.status, AuthStatus.unauthenticated);
    expect(ApiClient.instance.signOutNotice, 'You have been logged out due to inactivity. Please sign in again.');
    final body = api.calls('POST', '/auth/logout').single.body as Map;
    expect(body['reason'], 'idle');
  });
}
