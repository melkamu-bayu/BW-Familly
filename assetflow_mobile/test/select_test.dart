import 'package:assetflow_mobile/core/theme.dart';
import 'package:assetflow_mobile/ui/select.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

/// Screen configurations the dropdowns must work on.
class _Screen {
  final String name;
  final Size logical;
  final double dpr, navBar;
  static const statusBar = 24.0;
  const _Screen(this.name, this.logical, this.dpr, {this.navBar = 48});
}

const _screens = [
  _Screen('small phone 320x568', Size(320, 568), 2.0),
  _Screen('standard phone 393x851', Size(393, 851), 2.75),
  _Screen('tablet 800x1280', Size(800, 1280), 2.0),
  _Screen('landscape phone 851x393', Size(851, 393), 2.75, navBar: 0),
];
const _textScales = [1.0, 1.3, 2.0];

const _longLabel = 'Commercial Bank of Ethiopia — Merkato branch operating account';
final _shortItems = [
  const SelectItem('cash', 'Cash box'),
  const SelectItem('cbe', _longLabel, detail: 'Balance ETB 1,234,567.89'),
  const SelectItem('tele', 'telebirr wallet'),
  const SelectItem('other', 'Other'),
];

Future<void> _setScreen(WidgetTester tester, _Screen s) async {
  tester.view.physicalSize = s.logical * s.dpr;
  tester.view.devicePixelRatio = s.dpr;
  tester.view.padding = FakeViewPadding(top: _Screen.statusBar * s.dpr, bottom: s.navBar * s.dpr);
  tester.view.viewPadding = FakeViewPadding(top: _Screen.statusBar * s.dpr, bottom: s.navBar * s.dpr);
  addTearDown(tester.view.reset);
}

/// A page with one select near the top and one near the bottom.
Widget _page(double textScale, {List<SelectItem<String>>? items, ValueChanged<String?>? onChanged, FormFieldValidator<String>? validator, Key? formKey}) {
  return MaterialApp(
    theme: AppTheme.light(),
    builder: (context, child) => MediaQuery(
      data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)),
      child: child!,
    ),
    home: Scaffold(
      body: SafeArea(
        child: Form(
          key: formKey,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Column(children: [
              const SizedBox(height: 12),
              AppSelect<String>(key: const Key('top'), label: 'Paid from account', items: items ?? _shortItems, onChanged: onChanged, validator: validator),
              const Spacer(),
              AppSelect<String>(key: const Key('bottom'), label: 'Payment', items: items ?? _shortItems),
              const SizedBox(height: 8),
            ]),
          ),
        ),
      ),
    ),
  );
}

/// The menu's visible panel (its scroll viewport), not the items, which
/// can extend beyond it when the menu scrolls.
Rect _menuRect(WidgetTester tester) =>
    tester.getRect(find.ancestor(of: find.byType(MenuItemButton).first, matching: find.byType(SingleChildScrollView)).first);

void _expectOnScreen(Rect r, _Screen s, String what) {
  expect(r.left, greaterThanOrEqualTo(-0.5), reason: '$what left edge off screen');
  expect(r.right, lessThanOrEqualTo(s.logical.width + 0.5), reason: '$what right edge off screen');
  expect(r.top, greaterThanOrEqualTo(-0.5), reason: '$what top off screen');
  expect(r.bottom, lessThanOrEqualTo(s.logical.height + 0.5), reason: '$what bottom off screen');
}

void main() {
  for (final s in _screens) {
    for (final scale in _textScales) {
      testWidgets('anchored menu geometry — ${s.name}, text ${scale}x', (tester) async {
        await _setScreen(tester, s);
        await tester.pumpWidget(_page(scale));

        for (final key in const ['top', 'bottom']) {
          final field = tester.getRect(find.byKey(Key(key)).first);
          final input = tester.getRect(find.descendant(of: find.byKey(Key(key)), matching: find.byType(InputDecorator)));
          await tester.tap(find.byKey(Key(key)));
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull, reason: 'layout error opening $key menu');

          if (find.byType(MenuItemButton).evaluate().isEmpty) {
            // Not enough room under the field: the sheet picker is used.
            expect(find.byType(BottomSheet), findsOneWidget, reason: '$key opened neither a menu nor a sheet');
            _expectOnScreen(tester.getRect(find.byType(BottomSheet)), s, '$key sheet');
            final navTop = s.logical.height - s.navBar;
            final list = tester.getRect(find.descendant(of: find.byType(BottomSheet), matching: find.byType(ListView)));
            expect(list.bottom, lessThanOrEqualTo(navTop + 0.5), reason: '$key sheet list under the nav bar');
            Navigator.of(tester.element(find.byType(BottomSheet))).pop();
            await tester.pumpAndSettle();
            continue;
          }
          final menu = _menuRect(tester);
          // horizontal: aligned with the field and exactly as wide
          expect((menu.left - input.left).abs(), lessThan(1.5), reason: '$key menu not aligned to field');
          expect((menu.width - input.width).abs(), lessThan(1.5), reason: '$key menu width ${menu.width} vs field ${input.width}');
          // vertical: directly below the field, never over it, never under the nav bar
          expect(menu.top, greaterThanOrEqualTo(input.bottom - 0.5), reason: '$key menu $menu overlaps field $input');
          expect(menu.top - input.bottom, lessThan(16), reason: '$key menu is detached from its field');
          expect(menu.bottom, lessThanOrEqualTo(s.logical.height - s.navBar + 0.5), reason: '$key menu under the nav bar');
          _expectOnScreen(menu, s, '$key menu');
          expect(field.width, greaterThan(0));

          await tester.tapAt(const Offset(2, 2)); // dismiss
          await tester.pumpAndSettle();
          expect(find.byType(MenuItemButton), findsNothing);
        }
      });
    }
  }

  testWidgets('short list opens as an anchored menu on a standard phone', (tester) async {
    await _setScreen(tester, _screens[1]);
    await tester.pumpWidget(_page(1.0));
    await tester.tap(find.byKey(const Key('top')));
    await tester.pumpAndSettle();
    expect(find.byType(MenuItemButton), findsNWidgets(_shortItems.length));
    expect(find.byType(BottomSheet), findsNothing);
  });

  testWidgets('choosing an item updates the field and calls onChanged', (tester) async {
    await _setScreen(tester, _screens[1]);
    String? got;
    await tester.pumpWidget(_page(1.0, onChanged: (v) => got = v));
    await tester.tap(find.byKey(const Key('top')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('telebirr wallet').last);
    await tester.pumpAndSettle();
    expect(got, 'tele');
    expect(find.descendant(of: find.byKey(const Key('top')), matching: find.text('telebirr wallet')), findsOneWidget);
    expect(find.byType(MenuItemButton), findsNothing, reason: 'menu closes after a choice');
  });

  testWidgets('long labels ellipsize in the field instead of overflowing', (tester) async {
    await _setScreen(tester, _screens[0]);
    await tester.pumpWidget(_page(2.0));
    await tester.tap(find.byKey(const Key('top')));
    await tester.pumpAndSettle();
    await tester.tap(find.text(_longLabel).last);
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    final text = tester.widget<Text>(find.descendant(of: find.byKey(const Key('top')), matching: find.text(_longLabel)));
    expect(text.overflow, TextOverflow.ellipsis);
    expect(text.maxLines, 1);
  });

  testWidgets('validation error is shown on the field', (tester) async {
    await _setScreen(tester, _screens[1]);
    final form = GlobalKey<FormState>();
    await tester.pumpWidget(_page(1.0, formKey: form, validator: (v) => v == null ? 'Choose an account' : null));
    expect(form.currentState!.validate(), isFalse);
    await tester.pump();
    expect(find.text('Choose an account'), findsOneWidget);
  });

  for (final s in _screens) {
    testWidgets('long list opens a searchable sheet clear of the nav bar — ${s.name}', (tester) async {
      await _setScreen(tester, s);
      final many = [for (var i = 1; i <= 40; i++) SelectItem('p$i', 'Product number $i', detail: '$i bags in stock')];
      String? got;
      await tester.pumpWidget(_page(1.3, items: many, onChanged: (v) => got = v));
      await tester.tap(find.byKey(const Key('top')));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.byType(MenuItemButton), findsNothing, reason: 'long lists use the sheet, not an anchored menu');
      final sheet = tester.getRect(find.byType(BottomSheet));
      expect(sheet.bottom, lessThanOrEqualTo(s.logical.height + 0.5));
      final list = tester.getRect(find.descendant(of: find.byType(BottomSheet), matching: find.byType(ListView)));
      expect(list.bottom, lessThanOrEqualTo(s.logical.height - s.navBar + 0.5), reason: 'sheet list ends above the nav bar');
      expect(tester.getRect(find.byType(ListTile).first).top, lessThan(list.bottom));

      await tester.enterText(find.widgetWithText(TextField, 'Search'), 'number 37');
      await tester.pumpAndSettle();
      expect(find.text('Product number 37'), findsOneWidget);
      expect(find.text('Product number 3'), findsNothing);
      await tester.tap(find.text('Product number 37'));
      await tester.pumpAndSettle();
      expect(got, 'p37');
    });
  }

  testWidgets('disabled select does not open', (tester) async {
    await _setScreen(tester, _screens[1]);
    await tester.pumpWidget(MaterialApp(
      theme: AppTheme.light(),
      home: Scaffold(body: AppSelect<String>(label: 'Account', items: _shortItems, enabled: false)),
    ));
    await tester.tap(find.byType(AppSelect<String>));
    await tester.pumpAndSettle();
    expect(find.byType(MenuItemButton), findsNothing);
  });
}
