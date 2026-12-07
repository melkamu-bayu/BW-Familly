// End-to-end journey on a real Android emulator against a real backend
// (CI starts the API, Postgres and the seed data). Run with:
//   flutter test integration_test --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1 \
//     --dart-define=E2E_EMAIL=... --dart-define=E2E_PASSWORD=...
import 'package:assetflow_mobile/features/more/more_screen.dart';
import 'package:assetflow_mobile/main.dart' as app;
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

const _email = String.fromEnvironment('E2E_EMAIL', defaultValue: 'admin@assetflow.app');
const _password = String.fromEnvironment('E2E_PASSWORD');

Future<void> waitFor(WidgetTester tester, Finder finder, {Duration timeout = const Duration(seconds: 45)}) async {
  final end = DateTime.now().add(timeout);
  while (DateTime.now().isBefore(end)) {
    await tester.pump(const Duration(milliseconds: 250));
    if (finder.evaluate().isNotEmpty) return;
  }
  throw TestFailure('Timed out waiting for $finder');
}

/// Pumps frames for [ms] so route and sheet transitions finish before the
/// next tap (taps during a transition are absorbed).
Future<void> idle(WidgetTester tester, [int ms = 1200]) async {
  for (var i = 0; i < ms ~/ 100; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> waitGone(WidgetTester tester, Finder finder, {Duration timeout = const Duration(seconds: 30)}) async {
  final end = DateTime.now().add(timeout);
  while (DateTime.now().isBefore(end)) {
    await tester.pump(const Duration(milliseconds: 250));
    if (finder.evaluate().isEmpty) return;
  }
  throw TestFailure('Still showing $finder');
}

Finder tab(String label) => find.descendant(of: find.byType(NavigationBar), matching: find.text(label));

Future<void> tapAndWait(WidgetTester tester, Finder target, Finder expected) async {
  await idle(tester, 600);
  await tester.tap(target.first);
  await waitFor(tester, expected);
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('sign in, browse every tab, create an account, sign out', (tester) async {
    expect(_password, isNotEmpty, reason: 'pass --dart-define=E2E_PASSWORD');
    app.main();
    final stamp = DateTime.now().millisecondsSinceEpoch % 100000;
    final accountName = 'E2E Petty Cash $stamp';

    // Sign in.
    await waitFor(tester, find.text('Sign In'));
    await tester.enterText(find.byType(TextField).first, _email);
    await tester.enterText(find.byType(TextField).last, _password);
    await tapAndWait(tester, find.text('Sign In'), find.text('Cash & bank balance'));

    // Dashboard numbers come from the live API.
    expect(find.textContaining('ETB'), findsWidgets);

    // Assets → Vehicles (seeded fleet).
    await tapAndWait(tester, tab('Assets'), find.text('Vehicles & machines'));
    await tapAndWait(tester, find.text('Vehicles & machines'), find.byType(ListTile));
    await idle(tester);
    await tester.pageBack();
    await waitFor(tester, find.text('Rental houses'));

    // Money and Reports tabs load.
    await tapAndWait(tester, tab('Money'), find.text('Revenue & Expenses'));
    await tapAndWait(tester, tab('Reports'), find.text('Net profit'));

    // More → Accounts → create a new account.
    await tapAndWait(tester, tab('More'), find.text('Cash & bank accounts'));
    await tapAndWait(tester, find.text('Cash & bank accounts'), find.text('Main Cash'));
    await tapAndWait(tester, find.byTooltip('New account'), find.widgetWithText(TextFormField, 'Name'));
    await tester.enterText(find.widgetWithText(TextFormField, 'Name'), accountName);
    await tester.enterText(find.widgetWithText(TextFormField, 'Opening balance'), '500');
    await tester.ensureVisible(find.widgetWithText(FilledButton, 'Save'));
    await idle(tester, 600);
    await tester.tap(find.widgetWithText(FilledButton, 'Save'));
    await waitGone(tester, find.widgetWithText(FilledButton, 'Save'));
    await waitFor(tester, find.text(accountName));

    // Back to More and sign out.
    await idle(tester);
    await tester.pageBack();
    await waitGone(tester, find.text('Main Cash'));
    await idle(tester);
    await tester.scrollUntilVisible(
      find.text('Sign out'),
      300,
      scrollable: find.descendant(of: find.byType(MoreScreen), matching: find.byType(Scrollable)).first,
    );
    await idle(tester, 600);
    await tester.tap(find.text('Sign out').first);
    await waitFor(tester, find.widgetWithText(FilledButton, 'Sign out'));
    await idle(tester, 600);
    await tester.tap(find.widgetWithText(FilledButton, 'Sign out'));
    await waitFor(tester, find.text('Sign In'));
  });
}
