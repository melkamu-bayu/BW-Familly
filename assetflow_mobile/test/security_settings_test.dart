import 'dart:convert';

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

  testWidgets('reopening the app after the idle limit signs out instead of restoring the session', (tester) async {
    final user = testUser(idleTimeoutMinutes: 5).toJson();
    FlutterSecureStorage.setMockInitialValues({
      'assetflow_access_token': 'a', 'assetflow_refresh_token': 'r',
      'assetflow_cached_user': jsonEncode(user),
      'assetflow_last_activity': DateTime.now().toUtc().subtract(const Duration(minutes: 6)).toIso8601String(),
    });
    final api = FakeApi()..on('POST /auth/logout', null)..on('GET /auth/me', user);
    ApiClient.instance.dio.httpClientAdapter = api;
    ApiClient.instance.signOutNotice = null;
    final notifier = AuthNotifier();
    addTearDown(notifier.dispose);
    for (var i = 0; i < 20 && notifier.state.status == AuthStatus.unknown; i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
    }
    expect(notifier.state.status, AuthStatus.unauthenticated);
    expect(ApiClient.instance.signOutNotice, 'You have been logged out due to inactivity. Please sign in again.');
    expect(api.calls('GET', '/auth/me'), isEmpty);
  });
}
