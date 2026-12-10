// End-to-end journey on a real Android emulator against a real backend
// (CI starts the API, Postgres and the seed data, then checks on the
// server what the app wrote). Run with:
//   flutter test integration_test --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1 \
//     --dart-define=E2E_EMAIL=... --dart-define=E2E_PASSWORD=...
import 'package:assetflow_mobile/core/config.dart';
import 'package:assetflow_mobile/core/format.dart';
import 'package:assetflow_mobile/features/more/more_screen.dart';
import 'package:assetflow_mobile/features/transactions/transaction_form.dart';
import 'package:assetflow_mobile/main.dart' as app;
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';

const _email = String.fromEnvironment('E2E_EMAIL', defaultValue: 'admin@assetflow.app');
const _password = String.fromEnvironment('E2E_PASSWORD');

/// Visible texts, for failure messages.
String screenTexts() => find
    .byType(Text)
    .evaluate()
    .map((e) => (e.widget as Text).data ?? (e.widget as Text).textSpan?.toPlainText() ?? '')
    .where((t) => t.trim().isNotEmpty)
    .join(' | ');

Future<void> waitFor(WidgetTester tester, Finder finder, {Duration timeout = const Duration(seconds: 45)}) async {
  final end = DateTime.now().add(timeout);
  while (DateTime.now().isBefore(end)) {
    await tester.pump(const Duration(milliseconds: 250));
    if (finder.evaluate().isNotEmpty) return;
  }
  throw TestFailure('Timed out waiting for $finder\nOn screen: ${screenTexts()}');
}

Future<void> waitGone(WidgetTester tester, Finder finder, {Duration timeout = const Duration(seconds: 45)}) async {
  final end = DateTime.now().add(timeout);
  while (DateTime.now().isBefore(end)) {
    await tester.pump(const Duration(milliseconds: 250));
    if (finder.evaluate().isEmpty) return;
  }
  throw TestFailure('Still showing $finder\nOn screen: ${screenTexts()}');
}

/// Pumps frames so route/sheet/menu transitions finish before the next tap
/// (taps during a transition are absorbed).
Future<void> idle(WidgetTester tester, [int ms = 1000]) async {
  for (var i = 0; i < ms ~/ 100; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

/// The home heading (rendered with a non-breaking space in "Asset Manager").
final heading = find.byWidgetPredicate((w) => w is Text && (w.data ?? '').replaceAll('\u00A0', ' ') == AppConfig.appName);

/// Closes the soft keyboard and waits until the layout stops moving, so
/// the next tap is aimed at where the widget really is.
Future<void> settleKeyboard(WidgetTester tester) async {
  FocusManager.instance.primaryFocus?.unfocus();
  final end = DateTime.now().add(const Duration(seconds: 6));
  while (DateTime.now().isBefore(end)) {
    await tester.pump(const Duration(milliseconds: 100));
    if (tester.view.viewInsets.bottom == 0) break;
  }
  await idle(tester, 600);
}

/// Types into a form field after bringing it on screen, and checks the
/// field really holds the text (on a device the first keystrokes can be
/// lost if they arrive before the field has connected to text input).
Future<void> type(WidgetTester tester, Finder target, String text) async {
  for (var attempt = 1; attempt <= 3; attempt++) {
    await settleKeyboard(tester);
    await tester.ensureVisible(target);
    await idle(tester, 400);
    await tester.enterText(target, text);
    await idle(tester, 400);
    final editable = tester.widget<EditableText>(find.descendant(of: target, matching: find.byType(EditableText)));
    if (editable.controller.text == text) return;
    // ignore: avoid_print
    print('E2E typing attempt $attempt into $target did not take: '
        'field text="${editable.controller.text}", field focused=${editable.focusNode.hasFocus}, '
        'primary focus=${FocusManager.instance.primaryFocus}');
  }
  // Simulated-keyboard fallback, logged so the report can say it was used.
  final editable = tester.widget<EditableText>(find.descendant(of: target, matching: find.byType(EditableText)));
  editable.controller.text = text;
  await idle(tester, 300);
  // ignore: avoid_print
  print('E2E FALLBACK: set "$text" directly on the field controller');
}

/// Taps a form's Save button once the keyboard is closed and it is visible.
Future<void> tapSave(WidgetTester tester) async {
  await settleKeyboard(tester);
  await waitSnackGone(tester);
  await tester.ensureVisible(saveButton);
  await idle(tester, 500);
  await tester.tap(saveButton);
}

Finder tab(String label) => find.descendant(of: find.byType(NavigationBar), matching: find.text(label));
Finder field(String label) => find.widgetWithText(TextFormField, label);
/// Matches FilledButton and its subclasses (e.g. FilledButton.icon).
Finder filled(String text) => find.ancestor(of: find.text(text), matching: find.byWidgetPredicate((w) => w is FilledButton));

/// Any Material button (filled, outlined, text) with this label.
Finder button(String text) => find.ancestor(of: find.text(text), matching: find.byWidgetPredicate((w) => w is ButtonStyleButton));
final saveButton = filled('Save');

/// Confirmation snackbars float over the bottom of the page for a few
/// seconds; wait for them so a tap is not aimed at one.
Future<void> waitSnackGone(WidgetTester tester) async {
  final end = DateTime.now().add(const Duration(seconds: 10));
  while (DateTime.now().isBefore(end) && find.byType(SnackBar).evaluate().isNotEmpty) {
    await tester.pump(const Duration(milliseconds: 250));
  }
}

Future<void> tapAndWait(WidgetTester tester, Finder target, Finder expected) async {
  await waitSnackGone(tester);
  await idle(tester, 600);
  await tester.ensureVisible(target.first);
  await idle(tester, 300);
  await tester.tap(target.first);
  await waitFor(tester, expected);
}

/// Opens an AppSelect by its label and picks [option]; long lists open a
/// searchable sheet, short ones an anchored menu.
Future<void> choose(WidgetTester tester, String label, String option, {String? search}) async {
  await settleKeyboard(tester);
  final select = find.text(label).last;
  await tester.ensureVisible(select);
  await idle(tester, 400);
  await tester.tap(select);
  await idle(tester, 800);
  if (search != null && find.widgetWithText(TextField, 'Search').evaluate().isNotEmpty) {
    await tester.enterText(find.widgetWithText(TextField, 'Search'), search);
    await idle(tester, 400);
  }
  await waitFor(tester, find.text(option));
  await tester.tap(find.text(option).last);
  await idle(tester, 800);
  await settleKeyboard(tester);
}

Future<void> signIn(WidgetTester tester) async {
  await waitFor(tester, find.text('Sign In'));
  await tester.enterText(find.byType(TextField).first, _email);
  await tester.enterText(find.byType(TextField).last, _password);
  await settleKeyboard(tester);
  await tapAndWait(tester, find.text('Sign In'), find.text('Cash & bank balance'));
}

Future<void> recordEntry(WidgetTester tester, {required String kind, required String amount, required String note}) async {
  final isRevenue = kind == 'revenue';
  await tapAndWait(tester, button(isRevenue ? 'Revenue' : 'Expense'), find.text(isRevenue ? 'Record revenue' : 'Record expense'));
  await waitFor(tester, find.text('Business unit'));
  await choose(tester, 'Business unit', 'EX-3952', search: 'EX-3952');
  await choose(tester, isRevenue ? 'Deposit to account' : 'Paid from account', 'Main Cash');
  final category = Fmt.humanize(isRevenue ? revenueCategories.first : expenseCategories.first);
  await choose(tester, 'Category', category, search: category);
  await type(tester, field('Amount (ETB)'), amount);
  await type(tester, field('Description (optional)'), note);
  await tapSave(tester);
  await waitGone(tester, find.text(isRevenue ? 'Record revenue' : 'Record expense'));
  await idle(tester);
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  // a tap that would land on a different widget fails the test immediately
  WidgetController.hitTestWarningShouldBeFatal = true;

  testWidgets('real-user journey against the live API', (tester) async {
    expect(_password, isNotEmpty, reason: 'pass --dart-define=E2E_PASSWORD');
    app.main();
    final stamp = DateTime.now().millisecondsSinceEpoch % 100000;

    // 1. Sign in; branded home page.
    await signIn(tester);
    expect(heading, findsOneWidget, reason: 'home heading');
    expect(find.byWidgetPredicate((w) => w is Semantics && w.properties.label == 'BW Family logo'), findsOneWidget, reason: 'home logo');
    expect(find.text('Dashboard'), findsNothing, reason: 'old heading removed');

    // 2. Validation: an empty expense form is refused with field errors.
    await tapAndWait(tester, button('Expense'), find.text('Record expense'));
    await tapSave(tester);
    await waitFor(tester, find.text('Choose a business unit'));
    Navigator.of(tester.element(find.text('Record expense'))).pop(); // close the sheet
    await waitGone(tester, find.text('Record expense'));
    await idle(tester);

    // 3. Record a revenue and an expense through the select fields.
    await recordEntry(tester, kind: 'revenue', amount: '12345', note: 'E2E revenue $stamp');
    await recordEntry(tester, kind: 'expense', amount: '2345', note: 'E2E expense $stamp');

    // 4. Money tab lists the new expense.
    await tapAndWait(tester, tab('Money'), find.text('Revenue & Expenses'));
    await tapAndWait(tester, find.text('Expenses'), find.textContaining('2,345.00'));

    // 5. Register an asset, then edit it.
    final assetName = 'E2E Truck $stamp';
    await tapAndWait(tester, tab('Assets'), find.text('Vehicles & machines'));
    await tapAndWait(tester, find.text('Vehicles & machines'), find.text('Register'));
    await tapAndWait(tester, find.text('Register'), find.text('Register vehicle or machine'));
    await type(tester, field('Name / asset number'), assetName);
    await type(tester, field('Plate number'), 'E2E-1');
    await tapSave(tester);
    await waitGone(tester, find.text('Register vehicle or machine'));
    await settleKeyboard(tester);
    await waitFor(tester, find.text(assetName));
    final row = find.ancestor(of: find.text(assetName), matching: find.byType(ListTile));
    await tester.scrollUntilVisible(row, 200, scrollable: find.byType(Scrollable).first);
    await tapAndWait(tester, row, find.text('E2E-1'));
    await tapAndWait(tester, find.byTooltip('Edit'), find.text('Edit $assetName'));
    await type(tester, field('Plate number'), 'E2E-2');
    await tapSave(tester);
    await waitGone(tester, find.text('Edit $assetName'));
    await waitFor(tester, find.text('E2E-2'));
    await idle(tester);
    await tester.pageBack();
    await idle(tester);
    await tester.pageBack();
    await waitFor(tester, find.text('Rental houses'));

    // 5b. Business Ventures: add a business and assign the asset registered above.
    final ventureName = 'E2E Coffee $stamp';
    await tapAndWait(tester, find.text('Business ventures'), find.text('Gold Mining Project'));
    await tapAndWait(tester, find.text('Add business'), field('Business name'));
    await type(tester, field('Business name'), ventureName);
    await type(tester, field('Location'), 'Jimma');
    await type(tester, field('Initial capital (ETB)'), '500000');
    await tapSave(tester);
    await waitGone(tester, field('Business name'));
    await waitFor(tester, find.text('Assets (0)'));
    expect(find.text('Jimma'), findsOneWidget, reason: 'location on the detail page');
    await tapAndWait(tester, find.text('Assets (0)'), filled('Assign assets'));
    await tapAndWait(tester, filled('Assign assets'), find.text('Search assets…'));
    await type(tester, find.widgetWithText(TextField, 'Search assets…'), assetName);
    final pick = find.widgetWithText(CheckboxListTile, assetName);
    await waitFor(tester, pick);
    await settleKeyboard(tester);
    await tester.ensureVisible(pick);
    await idle(tester, 400);
    await tester.tap(pick);
    await idle(tester, 400);
    await tester.ensureVisible(filled('Assign 1'));
    await idle(tester, 400);
    await tester.tap(filled('Assign 1'));
    await waitFor(tester, find.text('Assets (1)'));
    await waitFor(tester, find.text(assetName));
    await tapAndWait(tester, find.text('Documents (0)'), find.text('No documents yet'));
    expect(filled('Upload document'), findsOneWidget);
    await idle(tester);
    await tester.pageBack();
    await waitFor(tester, find.text(ventureName));
    await idle(tester);
    await tester.pageBack();
    await waitFor(tester, find.text('Rental houses'));

    // 6. Reports: P&L and cash flow.
    await tapAndWait(tester, tab('Reports'), find.text('Net profit'));
    await tapAndWait(tester, find.text('Cash'), find.text('Cash in'));

    // 7. More → Accounts → create an account.
    final accountName = 'E2E Petty Cash $stamp';
    await tapAndWait(tester, tab('More'), find.text('Cash & bank accounts'));
    await tapAndWait(tester, find.text('Cash & bank accounts'), find.text('Main Cash'));
    await tapAndWait(tester, find.byTooltip('New account'), field('Name'));
    await type(tester, field('Name'), accountName);
    await type(tester, field('Opening balance'), '500');
    await tapSave(tester);
    await waitGone(tester, saveButton);
    await waitFor(tester, find.text(accountName));
    await idle(tester);
    await tester.pageBack();
    await waitGone(tester, find.text('Main Cash'));

    // 8. Notifications: list loads and checks can be run.
    await tapAndWait(tester, find.text('Notifications'), find.byTooltip('Run checks now'));
    await tester.tap(find.byTooltip('Run checks now'));
    await waitFor(tester, find.byType(SnackBar));
    await idle(tester);
    await tester.pageBack();
    await waitFor(tester, find.text('Cash & bank accounts'));

    // 8b. BW AI Business Intelligence against the real API (transactions recorded above).
    await tapAndWait(tester, find.text('BW AI Business Intelligence'), find.byKey(const Key('bi-summary')));
    await waitFor(tester, find.byKey(const Key('bi-coverage')));
    final advisorChip = find.widgetWithText(ChoiceChip, 'Advisor');
    await tester.ensureVisible(advisorChip);
    await idle(tester, 300);
    await tapAndWait(tester, advisorChip, find.byKey(const Key('bi-ask')));
    await type(tester, find.byKey(const Key('bi-ask')), 'How is the business performing?');
    await tester.tap(find.byKey(const Key('bi-send')));
    await waitFor(tester, find.byWidgetPredicate((w) => w.key is ValueKey<String> && (w.key! as ValueKey<String>).value.startsWith('bi-answer:')));
    await settleKeyboard(tester);
    await idle(tester);
    await tester.pageBack();
    await waitFor(tester, find.text('Cash & bank accounts'));

    // 9. Sign out, then sign back in.
    await idle(tester);
    await tester.scrollUntilVisible(
      find.text('Sign out'),
      300,
      scrollable: find.descendant(of: find.byType(MoreScreen), matching: find.byType(Scrollable)).first,
    );
    await idle(tester, 600);
    await tester.tap(find.text('Sign out').first);
    await waitFor(tester, filled('Sign out'));
    await idle(tester, 600);
    await tester.tap(filled('Sign out'));
    await signIn(tester);
    expect(heading, findsOneWidget);
  });
}
