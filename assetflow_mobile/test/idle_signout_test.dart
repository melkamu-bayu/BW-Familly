import 'package:assetflow_mobile/core/api_client.dart';
import 'package:assetflow_mobile/state/auth_provider.dart';
import 'package:assetflow_mobile/widgets/idle_lock_gate.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/fake_api.dart';

/// Pumps the gate around a simple screen as a signed-in user and returns the
/// container so the test can read the auth state.
Future<ProviderContainer> _pump(WidgetTester tester, FakeApi api, {int idleMinutes = 15}) async {
  FlutterSecureStorage.setMockInitialValues({});
  ApiClient.instance.dio.httpClientAdapter = api;
  ApiClient.instance.signOutNotice = null;
  final container = ProviderContainer(overrides: [
    authProvider.overrideWith((ref) => AuthNotifier.withState(AuthState.authenticated(testUser(idleTimeoutMinutes: idleMinutes)))),
  ]);
  addTearDown(container.dispose);
  await tester.pumpWidget(UncontrolledProviderScope(
    container: container,
    child: MaterialApp(
      builder: (context, child) => IdleLockGate(child: child ?? const SizedBox()),
      home: const Scaffold(body: Center(child: Text('Home screen'))),
    ),
  ));
  await tester.pump();
  return container;
}

FakeApi _api() => FakeApi()
  ..on('POST /auth/activity', {'idle_timeout_minutes': 15})
  ..on('POST /auth/logout', null);

void main() {
  testWidgets('warns one minute before the idle limit and signs out at the limit', (tester) async {
    final container = await _pump(tester, _api());
    await tester.pump(const Duration(minutes: 13, seconds: 59));
    expect(find.text('Are you still there?'), findsNothing);
    await tester.pump(const Duration(seconds: 2));
    expect(find.text('Are you still there?'), findsOneWidget);
    expect(find.textContaining('signed out in'), findsOneWidget);
    expect(container.read(authProvider).status, AuthStatus.authenticated);
    await tester.pump(const Duration(seconds: 61));
    await tester.pump(const Duration(milliseconds: 100));
    expect(container.read(authProvider).status, AuthStatus.unauthenticated);
    expect(ApiClient.instance.signOutNotice, 'You were signed out after 15 minutes of inactivity.');
    expect(find.text('Are you still there?'), findsNothing);
  });

  testWidgets('"Stay signed in" keeps the session and tells the server', (tester) async {
    final api = _api();
    final container = await _pump(tester, api);
    await tester.pump(const Duration(minutes: 14, seconds: 10));
    await tester.tap(find.text('Stay signed in'));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Are you still there?'), findsNothing);
    expect(api.calls('POST', '/auth/activity'), isNotEmpty);
    await tester.pump(const Duration(minutes: 10));
    expect(container.read(authProvider).status, AuthStatus.authenticated);
  });

  testWidgets('touches reset the idle clock', (tester) async {
    final container = await _pump(tester, _api());
    for (var i = 0; i < 3; i++) {
      await tester.pump(const Duration(minutes: 10));
      await tester.tap(find.text('Home screen'));
    }
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('Are you still there?'), findsNothing);
    expect(container.read(authProvider).status, AuthStatus.authenticated);
  });

  testWidgets('time in the background counts', (tester) async {
    final container = await _pump(tester, _api());
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    await tester.pump(const Duration(minutes: 16));
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump(const Duration(milliseconds: 100));
    expect(container.read(authProvider).status, AuthStatus.unauthenticated);
  });

  testWidgets('no automatic sign-out when the server disables it', (tester) async {
    final container = await _pump(tester, _api(), idleMinutes: 0);
    await tester.pump(const Duration(minutes: 30));
    expect(find.text('Are you still there?'), findsNothing);
    expect(container.read(authProvider).status, AuthStatus.authenticated);
  });
}
