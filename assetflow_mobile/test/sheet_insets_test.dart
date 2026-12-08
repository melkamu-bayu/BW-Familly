import 'package:assetflow_mobile/ui/kit.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

/// Regression: on edge-to-edge Android the form sheet's Save button was
/// drawn underneath the system navigation bar (3-button or gesture bar).
void main() {
  for (final navBar in [48.0, 24.0]) {
    testWidgets('form sheet keeps Save above a ${navBar}dp navigation bar', (tester) async {
      const dpr = 2.75;
      tester.view.physicalSize = const Size(1080, 2400);
      tester.view.devicePixelRatio = dpr;
      tester.view.padding = FakeViewPadding(top: 24 * dpr, bottom: navBar * dpr);
      tester.view.viewPadding = FakeViewPadding(top: 24 * dpr, bottom: navBar * dpr);
      addTearDown(tester.view.reset);

      await tester.pumpWidget(MaterialApp(
        home: Builder(
          builder: (context) => Scaffold(
            body: Center(
              child: TextButton(
                onPressed: () => showFormSheet<void>(
                  context,
                  title: 'Record expense',
                  child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    for (final l in ['Amount', 'Invoice', 'Description']) FieldGap(TextFormField(decoration: InputDecoration(labelText: l))),
                    SubmitButton(label: 'Save', busy: false, onPressed: () {}),
                  ]),
                ),
                child: const Text('open'),
              ),
            ),
          ),
        ),
      ));
      await tester.tap(find.text('open'));
      await tester.pumpAndSettle();

      const screenHeight = 2400 / dpr;
      final save = tester.getRect(find.widgetWithText(FilledButton, 'Save'));
      expect(save.bottom, lessThanOrEqualTo(screenHeight - navBar),
          reason: 'Save bottom ${save.bottom} overlaps the navigation bar starting at ${screenHeight - navBar}');
    });
  }
}
