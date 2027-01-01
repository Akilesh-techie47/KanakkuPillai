import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:kanakkupillai_mobile/main.dart';
import 'fresh_restore_ui_test.dart' show FakeRestore;
import 'widget_test.dart' show FakeShop;

Future<void> reach(WidgetTester tester, Finder target, Finder scroll) async {
  for (var i = 0; i < 16 && target.hitTestable().evaluate().isEmpty; i++) {
    await tester.drag(scroll, const Offset(0, -130));
    await tester.pumpAndSettle();
  }
  expect(target.hitTestable(), findsOneWidget);
}

void main() {
  testWidgets('sign in keeps clear sample-only, no live billing or GST restriction', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 640);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(KanakkuPillaiMobile(api: FakeRestore(configured: true)));
    await tester.pumpAndSettle();
    await reach(tester, find.text('Early access • use sample data only; not for live billing or GST invoices.'), find.byType(Scrollable).first);
    expect(find.text('Welcome back'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
  testWidgets('home states what can be tested and what remains unavailable', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 640);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(KanakkuPillaiMobile(api: FakeShop('ADMIN')));
    await tester.pumpAndSettle();
    final scroll = find.descendant(of: find.byKey(const ValueKey('Home')), matching: find.byType(Scrollable));
    await reach(tester, find.text('What you can try'), scroll);
    expect(find.textContaining('Encrypted backup verification and practice restoration do not restore your shop.'), findsOneWidget);
    expect(find.textContaining('Live restore, full accounting, printing and GST invoices are not available.'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
